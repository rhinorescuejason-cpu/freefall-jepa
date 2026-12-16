"""Regression tests for local Freefall reliability upgrades."""
from __future__ import annotations

import asyncio
from io import BytesIO

from PIL import Image

from freefall.act.events import HeldState
from freefall.act.executor import ExecResult
from freefall.brain.loop import Brain, BrainConfig, _frame_visual_delta, _resolve_macos_app_name
from freefall.clock import SessionClock
from freefall.commands import parse_line
from freefall.providers.openai_compatible import _requires_unit_temperature
from freefall.safety.gate import SafetyGate
from freefall.safety.killswitch import KillSwitch
from freefall.server.dispatch import stale
from freefall.types import Frame


def _jpeg(color: tuple[int, int, int], size=(120, 80)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


class _FakeRing:
    def __init__(self, frames: list[Frame]):
        self._frames = list(frames)
        self._idx = 0

    def latest(self, n: int = 1) -> list[Frame]:
        f = self._frames[min(self._idx, len(self._frames) - 1)]
        self._idx += 1
        return [f]

    def newest(self) -> Frame | None:
        return self._frames[min(self._idx, len(self._frames) - 1)]

    async def wait_first(self, timeout: float = 5) -> Frame | None:
        return self._frames[0]

    async def wait_change_after(self, t: float, timeout: float) -> Frame | None:
        return None


class _FakeSink:
    def __init__(self):
        self.held = HeldState()
        self.killswitch = KillSwitch()
        self.executed: list[str] = []

    async def execute(self, cmd, frame):
        self.executed.append(cmd.raw)
        return ExecResult(cmd, posted_t=0.1)

    def release_all(self):
        return []


class _ScriptProvider:
    name = "script-test"
    timing = None

    def __init__(self, turns: list[str]):
        self._turns = list(turns)
        self.seen_contexts: list[str] = []

    async def stream(self, messages, images=(), max_tokens=200):
        self.seen_contexts.append(messages[1].content)
        text = self._turns.pop(0) if self._turns else 'done "ok"\n'
        for line in text.splitlines(keepends=True):
            yield line


def _make_brain(turns: list[str], frames: list[Frame], *, dry_run: bool = False):
    provider = _ScriptProvider(turns)
    sink = _FakeSink()
    brain = Brain(
        provider=provider,
        decider=None,
        ring=_FakeRing(frames),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(max_turns=len(turns), dry_run=dry_run, verify_done=False, replan_check=False, app_response_timeout_s=0.01),
        printer=lambda _: None,
    )
    return brain, sink, provider


def test_tab_safety_rewrites_cmd_l_to_cmd_t_on_fresh_task():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((20, 20, 20)), width=120, height=80, t=1.0, seq=2)
    brain, sink, _ = _make_brain(['press cmd+l\ntype "https://github.com"\ndone "opened"\n'], [f1, f2])
    asyncio.run(brain.run("帮我在 Google 浏览器打开 GitHub"))
    assert sink.executed[0] == "press cmd+t"
    assert sink.executed[1] == 'type "https://github.com"'


def test_tab_safety_keeps_cmd_l_when_user_asks_for_current_page():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    brain, sink, _ = _make_brain(['press cmd+l\ndone "ok"\n'], [f1])
    asyncio.run(brain.run("在当前页复制网址"))
    assert sink.executed[0] == "press cmd+l"


def test_loop_breaker_blocks_third_duplicate_mutating_command_but_allows_scroll():
    f1 = Frame(jpeg=_jpeg((200, 200, 200)), width=120, height=80, t=0.0, seq=1)
    turns = [
        'type "github.com"\ntype "github.com"\ntype "github.com"\nscroll 60 40 0 200\nscroll 60 40 0 200\nscroll 60 40 0 200\ndone "ok"\n'
    ]
    brain, sink, _ = _make_brain(turns, [f1])
    asyncio.run(brain.run("open github"))
    assert sink.executed.count('type "github.com"') == 2
    assert sink.executed.count("scroll 60 40 0 200") == 3
    assert any("blocked: repeated 3x" in line for line in brain.confirmed)


def test_visual_watchdog_fires_on_unchanged_screen_after_mutation():
    same_jpg = _jpeg((180, 180, 180))
    f1 = Frame(jpeg=same_jpg, width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=same_jpg, width=120, height=80, t=1.0, seq=2)
    brain, _, provider = _make_brain(['click 50 40\n', 'done "done"\n'], [f1, f2], dry_run=False)
    asyncio.run(brain.run("click button"))
    assert len(provider.seen_contexts) == 2
    assert "Visual watchdog" in provider.seen_contexts[1]
    assert _frame_visual_delta(same_jpg, _jpeg((10, 10, 10))) > 0.5


def test_stale_ignores_tiny_jpeg_jitter_and_honors_custom_window():
    old = Frame(jpeg=_jpeg((100, 100, 100)), width=120, height=80, t=0.0, seq=1, meta={"display": 1})
    jitter = Frame(jpeg=_jpeg((103, 101, 100)), width=120, height=80, t=3.0, seq=2, meta={"display": 1})
    popup = Frame(jpeg=_jpeg((240, 20, 20)), width=120, height=80, t=3.0, seq=3, meta={"display": 1})
    cmd = parse_line("click 60 40")
    assert not stale(cmd, old, jitter, now=4.0, stale_s=1.5)
    assert not stale(cmd, old, popup, now=5.0, stale_s=8.0)
    assert stale(cmd, old, popup, now=9.0, stale_s=8.0)
    assert _requires_unit_temperature("kimi-k2.7-code-highspeed")


def test_macos_app_fuzzy_resolver():
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for app in ("Slack App.app", "Google Chrome.app", "WeChat.app", "DingTalk.app", "Lark.app", "Claude.app", "Claude Code URL Handler.app", "Microsoft Edge.app"):
            (root / app).mkdir()
        assert _resolve_macos_app_name("SlackApp", (root,)) == "Slack App"
        assert _resolve_macos_app_name("slack-app", (root,)) == "Slack App"
        assert _resolve_macos_app_name("SlckApp", (root,)) == "Slack App"
        assert _resolve_macos_app_name("googlechrome", (root,)) == "Google Chrome"
        assert _resolve_macos_app_name("谷歌浏览器", (root,)) == "Google Chrome"
        assert _resolve_macos_app_name("微信", (root,)) == "WeChat"
        assert _resolve_macos_app_name("钉钉", (root,)) == "DingTalk"
        assert _resolve_macos_app_name("飞书", (root,)) == "Lark"
        assert _resolve_macos_app_name("Edge", (root,)) == "Microsoft Edge"
        assert _resolve_macos_app_name("Claude", (root,)) == "Claude"
        assert _resolve_macos_app_name("NonExistentApp", (root,)) == "NonExistentApp"


def test_screen_barrier_blocks_blind_click_after_open_and_second_click():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((20, 20, 20)), width=120, height=80, t=1.0, seq=2)
    f3 = Frame(jpeg=_jpeg((100, 180, 100)), width=120, height=80, t=2.0, seq=3)
    turns = [
        'open "Slack"\nwait 500\nclick 20 15\nclick 40 60\ntype "下午好"\npress return\ndone "blind"\n',
        'click 20 15\nclick 40 60\ntype "下午好"\npress return\n',
        'click 40 60\ntype "下午好"\npress return\ndone "verified"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2, f3], dry_run=False)
    res = asyncio.run(brain.run("打开 SlackApp 给Alice发下午好"))
    assert res.status == "done" and res.turns == 3
    # Turn 1 stopped before blind click; Turn 2 stopped before 2nd click; Turn 3 typed & sent once.
    assert sink.executed.count('type "下午好"') == 1
    assert sink.executed.count("press return") == 1


def test_premature_done_blocked_until_type_runs():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((30, 30, 30)), width=120, height=80, t=1.0, seq=2)
    turns = [
        'click 20 30\ndone "已发送下午好"\n',
        'click 40 60\ntype "下午好"\npress return\ndone "这次真发了"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2], dry_run=False)
    res = asyncio.run(brain.run("帮我点进Team Chat窗口，打字告诉他下午好"))
    assert res.status == "done" and res.turns == 2
    assert 'type "下午好"' in sink.executed
    assert any("blocked: no type command ran yet" in line for line in brain.confirmed)


def test_passive_reading_task_not_blocked_by_premature_done():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    brain, _, _ = _make_brain(['done "已查看Alice发给我的消息"\n'], [f1], dry_run=False)
    res = asyncio.run(brain.run("帮我看看Alice发给我的消息"))
    assert res.status == "done" and res.turns == 1


def test_non_browser_open_blocks_blind_type_and_return_same_turn():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((40, 40, 40)), width=120, height=80, t=1.0, seq=2)
    turns = [
        'open "WeChat"\ntype "hello"\npress return\ndone "blind"\n',
        'click 50 50\ntype "hello"\npress return\ndone "verified"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2], dry_run=False)
    res = asyncio.run(brain.run("打开微信打字hello"))
    assert res.status == "done" and res.turns == 2
    assert sink.executed.count('type "hello"') == 1


def test_chinese_high_risk_words_trigger_local_decider():
    from freefall.decide.local import risk_level

    assert risk_level("帮我删除所有文件") == 4.0
    assert risk_level("确认付款下单") == 4.0
    assert risk_level("帮我发送邮件给客户") == 4.0
    assert risk_level("帮我打开浏览器搜索新闻") == 0.0


def test_structured_desktop_memory_tracks_milestones_and_dead_zones():
    same_jpg = _jpeg((180, 180, 180))
    changed_jpg = _jpeg((30, 140, 220))
    f1 = Frame(jpeg=same_jpg, width=200, height=100, t=0.0, seq=1)
    f2 = Frame(jpeg=same_jpg, width=200, height=100, t=1.0, seq=2)
    f3 = Frame(jpeg=changed_jpg, width=200, height=100, t=2.0, seq=3)
    turns = [
        'open "Google Chrome"\npress cmd+t\ntype "https://github.com"\npress return\n',
        'click 50 50\n',
        'click 120 40\ndone "ok"\n',
    ]
    brain, _, provider = _make_brain(turns, [f1, f2, f3], dry_run=False)
    res = asyncio.run(brain.run("打开 Chrome 访问 GitHub"))
    assert res.status == "done" and res.turns == 3
    # Turn 2 sees milestones from Turn 1
    assert "Structured Desktop Memory" in provider.seen_contexts[1]
    assert 'Opened "Google Chrome"' in provider.seen_contexts[1]
    assert "Navigated to https://github.com" in provider.seen_contexts[1]
    # Turn 3 sees (50,50) recorded as verified hit because f2->f3 changed visually
    assert "Verified effective clicks" in provider.seen_contexts[2]


def test_structured_desktop_memory_marks_dead_zone_on_zero_delta():
    same_jpg = _jpeg((180, 180, 180))
    f1 = Frame(jpeg=same_jpg, width=200, height=100, t=0.0, seq=1)
    f2 = Frame(jpeg=same_jpg, width=200, height=100, t=1.0, seq=2)
    turns = ['click 50 50\n', 'done "done"\n']
    brain, _, provider = _make_brain(turns, [f1, f2], dry_run=False)
    asyncio.run(brain.run("click target"))
    assert "Dead zones" in provider.seen_contexts[1]
    assert "(50,50)" in provider.seen_contexts[1]


def test_same_app_matches_localized_chinese_macos_names():
    from freefall.brain.loop import same_app

    assert same_app("Notes", "备忘录")
    assert same_app("备忘录", "Notes")
    assert same_app("System Settings", "系统设置")
    assert same_app("WeChat", "微信")
    assert not same_app("Notes", "Google Chrome")


def test_scroll_oscillation_watchdog_warns_to_zoom_or_find():
    from freefall.brain.memory import DesktopMemory

    mem = DesktopMemory()
    for dy in (400, -500, 400, -600):
        mem.record_action("scroll", {"dy": dy}, turn=1, ok=True)
    assert mem.is_scroll_oscillating()
    rendered = mem.render()
    assert "cmd+-" in rendered and "cmd+f" in rendered
    mem.record_action("click", {"x": 100, "y": 100}, turn=2, ok=True)
    assert not mem.is_scroll_oscillating()


def test_scroll_damper_halves_reverse_scroll_and_clamps_huge_jumps():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=200, height=120, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((200, 200, 200)), width=200, height=120, t=1.0, seq=2)
    f3 = Frame(jpeg=_jpeg((160, 160, 160)), width=200, height=120, t=2.0, seq=3)
    turns = [
        "scroll 100 60 0 800\n",
        "scroll 100 60 0 -600\n",
        'done "ok"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2, f3], dry_run=False)
    res = asyncio.run(brain.run("scroll page"))
    assert res.status == "done"
    assert sink.executed[0] == "scroll 100 60 0 360"
    assert sink.executed[1] == "scroll 100 60 0 -180"


def test_scroll_oscillation_hard_breaker_blocks_after_two_reversals():
    f = [Frame(jpeg=_jpeg((200 - i * 20, 200, 200)), width=200, height=120, t=float(i), seq=i + 1) for i in range(6)]
    turns = [
        "scroll 100 60 0 240\n",
        "scroll 100 60 0 -240\n",
        "scroll 100 60 0 240\n",
        "scroll 100 60 0 -240\n",
        'press cmd+f\ndone "found"\n',
    ]
    brain, sink, _ = _make_brain(turns, f, dry_run=False)
    res = asyncio.run(brain.run("find table"))
    assert res.status == "done"
    assert len([c for c in sink.executed if c.startswith("scroll ")]) == 3
    assert any("blocked: scroll oscillation" in line for line in brain.confirmed)
    assert "press cmd+f" in sink.executed


def test_apple_cn_calculator_and_notes_aliases_resolve():
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for app in ("Calculator.app", "Notes.app"):
            (root / app).mkdir()
        assert _resolve_macos_app_name("苹果计算器", (root,)) == "Calculator"
        assert _resolve_macos_app_name("苹果备忘录", (root,)) == "Notes"
        assert _resolve_macos_app_name("Apple Calculator", (root,)) == "Calculator"


def test_duplicate_verified_long_type_is_blocked_in_same_app():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=200, height=120, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((180, 180, 180)), width=200, height=120, t=1.0, seq=2)
    f3 = Frame(jpeg=_jpeg((120, 120, 120)), width=200, height=120, t=2.0, seq=3)
    line = "2) ShortsCutAI (8->10 eps): $76->$95/mo"
    turns = [
        'open "Notes"\n',
        f'type "{line}"\npress return\n',
        f'type "{line}"\ndone "ok"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2, f3], dry_run=False)
    res = asyncio.run(brain.run("write note"))
    assert res.status == "done"
    assert sink.executed.count(f'type "{line}"') == 1
    assert any("blocked: duplicate typed line" in c for c in brain.confirmed)
