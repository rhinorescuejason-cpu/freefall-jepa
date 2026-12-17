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
    from freefall.brain.blackboard import SessionBlackboard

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
        blackboard=SessionBlackboard(path=None),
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
        'type "hello world"\ntype "hello world"\ntype "hello world"\nscroll 60 40 0 200\nscroll 60 40 0 200\nscroll 60 40 0 200\ndone "ok"\n'
    ]
    brain, sink, _ = _make_brain(turns, [f1])
    asyncio.run(brain.run("type hello"))
    assert sink.executed.count('type "hello world"') == 2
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
        for app in ("Chat Bot.app", "Google Chrome.app", "WeChat.app", "Slack.app", "Lark.app", "Claude.app", "Claude Code URL Handler.app", "Microsoft Edge.app"):
            (root / app).mkdir()
        assert _resolve_macos_app_name("ChatBot", (root,)) == "Chat Bot"
        assert _resolve_macos_app_name("chat-bot", (root,)) == "Chat Bot"
        assert _resolve_macos_app_name("Chatbt", (root,)) == "Chat Bot"
        assert _resolve_macos_app_name("googlechrome", (root,)) == "Google Chrome"
        assert _resolve_macos_app_name("谷歌浏览器", (root,)) == "Google Chrome"
        assert _resolve_macos_app_name("微信", (root,)) == "WeChat"
        assert _resolve_macos_app_name("飞书", (root,)) == "Lark"
        assert _resolve_macos_app_name("Edge", (root,)) == "Microsoft Edge"
        assert _resolve_macos_app_name("Claude", (root,)) == "Claude"
        assert _resolve_macos_app_name("NonExistentApp", (root,)) == "NonExistentApp"


def test_screen_barrier_blocks_blind_click_after_open_and_second_click():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((20, 20, 20)), width=120, height=80, t=1.0, seq=2)
    f3 = Frame(jpeg=_jpeg((100, 180, 100)), width=120, height=80, t=2.0, seq=3)
    turns = [
        'open "Chat Bot"\nwait 500\nclick 20 15\nclick 40 60\ntype "下午好"\npress return\ndone "blind"\n',
        'click 20 15\nclick 40 60\ntype "下午好"\npress return\n',
        'click 40 60\ntype "下午好"\npress return\ndone "verified"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2, f3], dry_run=False)
    res = asyncio.run(brain.run("打开 ChatBot 给同事发下午好"))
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
    res = asyncio.run(brain.run("帮我点进测试聊天窗口，打字告诉他下午好"))
    assert res.status == "done" and res.turns == 2
    assert 'type "下午好"' in sink.executed
    assert any("blocked: no type command ran yet" in line for line in brain.confirmed)


def test_passive_reading_task_not_blocked_by_premature_done():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    brain, _, _ = _make_brain(['done "已查看同事发给我的消息"\n'], [f1], dry_run=False)
    res = asyncio.run(brain.run("帮我看看同事发给我的消息"))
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
    # 4th oscillating scroll (after down -> up -> down, i.e. 2 reversals) is hard-blocked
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


def test_harness_bootstrap_whitelist_blocks_unsafe_actions():
    from freefall.brain.harness import sanitize_bootstrap_actions

    task = "First open github.com/rhinorescuejason-cpu/freefall-jepa in Chrome, then open Calculator"
    raw = [
        'open "Google Chrome"',
        "press cmd+t",
        'type "https://github.com/rhinorescuejason-cpu/freefall-jepa"',
        "press return",
        "click 50 50",  # unsafe -> must be stripped
        'open "Terminal"',  # non-browser -> must be stripped
        'type "https://evil.example.com"',  # host not in task -> must be stripped
        'done "hack"',  # unsafe -> must be stripped
    ]
    safe = sanitize_bootstrap_actions(raw, task=task)
    assert safe == [
        'open "Google Chrome"',
        "press cmd+t",
        'type "https://github.com/rhinorescuejason-cpu/freefall-jepa"',
        "press return",
    ]


def test_harness_jepa_gate_detects_surprise_and_zero_effect():
    from freefall.brain.harness import JepaVisualGate

    gray = _jpeg((180, 180, 180), size=(240, 160))
    dark = _jpeg((25, 25, 25), size=(240, 160))
    obs_zero = JepaVisualGate.analyze_transition(gray, gray, expected_scope="local")
    assert obs_zero.status == "zero_effect"
    obs_surprise = JepaVisualGate.analyze_transition(gray, dark, expected_scope="local")
    assert obs_surprise.status == "surprise"
    obs_global = JepaVisualGate.analyze_transition(gray, dark, expected_scope="global")
    assert obs_global.status == "expected"


def test_harness_end_to_end_backward_plan_bootstrap_and_tiered_escalation():
    from freefall.brain.harness import GoalHarness

    plan_json = """```json
    {
      "end_state": "Summary written in Notes",
      "bootstrap_actions": [
        "open \\"Google Chrome\\"",
        "press cmd+t",
        "type \\"https://github.com/rhinorescuejason-cpu/freefall-jepa\\"",
        "press return"
      ],
      "milestones": [
        {"id": 1, "app": "Google Chrome", "goal": "Read repo metrics", "risk": "Wait for page", "tier": "fast"},
        {"id": 2, "app": "Notes", "goal": "Write summary", "risk": "No duplicate lines", "tier": "primary"}
      ]
    }
    ```"""
    f1 = Frame(jpeg=_jpeg((240, 240, 240), size=(240, 160)), width=240, height=160, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((120, 150, 200), size=(240, 160)), width=240, height=160, t=1.0, seq=2)
    f3 = Frame(jpeg=_jpeg((60, 80, 110), size=(240, 160)), width=240, height=160, t=2.0, seq=3)

    primary = _ScriptProvider([plan_json, 'press cmd+n\ntype "Summary done"\ndone "ok"\n'])
    primary.name = "primary-model"
    fast = _ScriptProvider(['note "JEPA -87.5%"\nopen "Notes"\n'])
    fast.name = "fast-model"
    from freefall.brain.blackboard import SessionBlackboard
    sink = _FakeSink()
    brain = Brain(
        provider=primary,
        fast_provider=fast,
        decider=None,
        ring=_FakeRing([f1, f2, f3]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(max_turns=4, dry_run=False, verify_done=False, replan_check=False, app_response_timeout_s=0.01, harness=True),
        printer=lambda _: None,
        blackboard=SessionBlackboard(path=None),
    )
    brain.harness.experience.path = None
    res = asyncio.run(brain.run("First open github.com/rhinorescuejason-cpu/freefall-jepa in Chrome, then write summary in Notes"))
    assert res.status == "done" and res.turns == 2
    # Bootstrap ran Chrome + cmd+t + URL + return before Turn 1
    assert sink.executed[:4] == [
        'open "Google Chrome"',
        "press cmd+t",
        'type "https://github.com/rhinorescuejason-cpu/freefall-jepa"',
        "press return",
    ]
    # Turn 1 (M1 tier=fast) used fast provider (+ optional post-run experience distillation); Turn 2 escalated to primary!
    assert len(fast.seen_contexts) >= 1
    assert "GOAL-JEPA HARNESS" in fast.seen_contexts[0]
    assert "[▶ ACTIVE] M1" in fast.seen_contexts[0]
    # Primary saw Turn 0 compile + Turn 2 M2 active
    assert len(primary.seen_contexts) == 2
    assert "[▶ ACTIVE] M2" in primary.seen_contexts[1]


def test_bare_domain_url_regex_triggers_jepa_navigation_settle():
    from freefall.brain.loop import _BARE_URL_RE

    assert _BARE_URL_RE.match("shortscutai.com/calculators/gpt-6-3-astra-video-cost-calculator")
    assert _BARE_URL_RE.match("https://github.com/rhinorescuejason-cpu/freefall-jepa")
    assert not _BARE_URL_RE.match("95.00-52.30")
    assert not _BARE_URL_RE.match("10")


def test_premature_done_blocked_when_new_note_not_typed_after_opening_notes():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((180, 180, 180)), width=120, height=80, t=1.0, seq=2)
    f3 = Frame(jpeg=_jpeg((120, 120, 120)), width=120, height=80, t=2.0, seq=3)
    turns = [
        'open "Google Chrome"\ntype "https://example.com"\nopen "Notes"\n',
        'done "looks done from old note"\n',
        'press cmd+n\ntype "Fresh 4-line summary"\ndone "really created new note"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2, f3], dry_run=False)
    res = asyncio.run(brain.run("Open Notes, create a new note, and write a summary"))
    assert res.status == "done" and res.turns == 3
    assert 'type "Fresh 4-line summary"' in sink.executed
    assert any("blocked: no text typed in newly opened app yet" in c for c in brain.confirmed)


def test_redundant_open_of_already_front_app_does_not_trigger_screen_barrier():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((180, 180, 180)), width=120, height=80, t=1.0, seq=2)
    turns = [
        'open "Notes"\n',
        'open "Notes"\npress cmd+n\ntype "Clean summary"\ndone "ok"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2], dry_run=False)
    res = asyncio.run(brain.run("Open Notes and write a new note"))
    assert res.status == "done" and res.turns == 2
    assert 'type "Clean summary"' in sink.executed


def test_calculator_type_expands_to_escape_and_hardware_keycodes():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((180, 180, 180)), width=120, height=80, t=1.0, seq=2)
    turns = [
        'open "Calculator"\n',
        'type "95-52.3"\npress return\ndone "42.7"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2], dry_run=False)
    res = asyncio.run(brain.run("Open Calculator and compute 95-52.3"))
    assert res.status == "done"
    assert sink.executed == [
        'open "Calculator"',
        "press escape",
        "press c",
        "press 9",
        "press 5",
        "press -",
        "press 5",
        "press 2",
        "press .",
        "press 3",
        "press return",
        'done "42.7"',
    ]


def test_experience_playbook_learns_domain_settle_and_recipes():
    import tempfile
    from pathlib import Path
    from freefall.brain.experience import ExperiencePlaybook

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "exp.json"
        pb = ExperiencePlaybook(path=p)
        assert "escape+c" in pb.app_tip("Calculator")
        assert "cmd+n" in pb.app_tip("备忘录")
        pb.record_domain_settle("https://shortscutai.com/calculators/astra", 3.2)
        pb.record_success(
            task="Open github.com/a/b then shortscutai.com then Calculator then Notes",
            apps=["Google Chrome", "Calculator", "Notes"],
            steps=["Google Chrome: read repo", "Calculator: compute diff", "Notes: write card"],
            turns=6,
        )
        pb2 = ExperiencePlaybook(path=p)
        assert pb2.recommended_min_wait("https://shortscutai.com/tools") >= 2.0
        hint = pb2.match_recipe_hint("Check shortscutai.com and Calculator and Notes")
        assert "6 turns" in hint and "Calculator" in hint


def test_anti_skip_calculator_milestone_guard_blocks_skipping_to_notes():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((180, 180, 180)), width=120, height=80, t=1.0, seq=2)
    f3 = Frame(jpeg=_jpeg((120, 120, 120)), width=120, height=80, t=2.0, seq=3)
    f4 = Frame(jpeg=_jpeg((60, 60, 60)), width=120, height=80, t=3.0, seq=4)
    plan_json = '{"end_state":"note","milestones":[{"id":1,"app":"Calculator","goal":"compute","tier":"fast"},{"id":2,"app":"Notes","goal":"write","tier":"fast"}]}'
    turns = [
        plan_json,
        'open "Calculator"\n',
        'open "Notes"\n',  # tries to skip Calculator! Must be blocked!
        'type "95-52.3"\npress return\nopen "Notes"\n',
        'press cmd+n\ntype "42.7"\ndone "ok"\n',
    ]
    from freefall.brain.blackboard import SessionBlackboard
    provider = _ScriptProvider(turns)
    sink = _FakeSink()
    brain = Brain(
        provider=provider,
        decider=None,
        ring=_FakeRing([f1, f2, f3, f4]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(max_turns=5, dry_run=False, verify_done=False, replan_check=False, app_response_timeout_s=0.01, harness=True),
        printer=lambda _: None,
        blackboard=SessionBlackboard(path=None),
    )
    brain.harness.experience.path = None  # keep test isolated from disk
    res = asyncio.run(brain.run("First open Calculator to compute 95-52.3, then open Notes and write a new note"))
    assert res.status == "done"
    assert any("blocked: Calculator calculation not typed yet" in c for c in brain.confirmed)
    assert "press 9" in sink.executed and "press return" in sink.executed


def test_dup_type_guard_never_blocks_bare_domain_urls():
    from freefall.brain.memory import DesktopMemory

    mem = DesktopMemory()
    mem.record_action("open", {"text": "Google Chrome"}, turn=1, ok=True)
    mem.record_action("type", {"text": "shortscutai.com/calculators/gpt-6-3-astra-video-cost-calculator"}, turn=1, ok=True)
    mem.observe_turn_delta(0.25, had_mutation=True)
    assert not mem.has_verified_long_type("shortscutai.com/calculators/gpt-6-3-astra-video-cost-calculator")


def test_harness_compacts_20_milestones_and_enforces_max_usd_budget_cap():
    import json
    from freefall.brain.harness import GoalHarness, parse_plan_json

    ms = [{"id": i, "app": "Google Chrome", "goal": f"Step {i}", "tier": "fast"} for i in range(1, 16)]
    plan = parse_plan_json(json.dumps({"end_state": "All 15 steps done", "milestones": ms}))
    assert plan is not None and len(plan.milestones) == 15
    h = GoalHarness(experience=None)
    h.experience.path = None
    h.plan = plan
    plan.active_idx = 7
    for m in plan.milestones[:7]:
        m.done = True
    ctx = h.render_context()
    assert "M1..M7 (7 completed)" in ctx
    assert "[▶ ACTIVE] M8" in ctx
    assert "more milestones to end state" in ctx
    h.record_usage(used_fast=False, in_tok=400_000, out_tok=0)
    assert h.over_budget(0.50)


def test_long_horizon_notes_preserve_20_entries_without_eviction():
    from freefall.brain.prompt import build_context

    f = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    notes = [f"Repo{i} stars: {100 + i}" for i in range(1, 15)]
    ctx = build_context(
        task="Long marathon task", frame=f, turn=10, max_turns=100, held="none", confirmed=[], feedback=[], notes=notes
    )
    assert "Repo1 stars: 101" in ctx
    assert "Repo14 stars: 114" in ctx


def test_harness_observe_actions_does_not_double_advance_on_redundant_open_plus_cmd_t():
    import json
    from freefall.brain.harness import GoalHarness, parse_plan_json
    from freefall.brain.loop import same_app

    ms = [
        {"id": 1, "app": "Google Chrome", "goal": "Repo 1", "tier": "fast"},
        {"id": 2, "app": "Google Chrome", "goal": "Repo 2", "tier": "fast"},
        {"id": 3, "app": "Google Chrome", "goal": "Repo 3", "tier": "fast"},
        {"id": 4, "app": "Calculator", "goal": "Sum", "tier": "fast"},
    ]
    h = GoalHarness(experience=None)
    h.experience.path = None
    h.plan = parse_plan_json(json.dumps({"end_state": "done", "milestones": ms}))
    h.mark_bootstrap_done("https://github.com/zju3dv/SuperNav")
    # Retrying the SAME URL must NOT advance milestones!
    h.observe_actions(
        [("open", {"text": "Google Chrome"}), ("press", {"keys": ["cmd", "t"]}), ("type", {"text": "https://github.com/zju3dv/SuperNav"})],
        same_app_fn=same_app,
    )
    assert h.plan.active_idx == 0
    # Turn emits BOTH redundant open "Google Chrome" AND press cmd+t + NEW URL -> must advance ONLY 1 milestone (M1 -> M2)!
    h.observe_actions(
        [("open", {"text": "Google Chrome"}), ("press", {"keys": ["cmd", "t"]}), ("type", {"text": "https://github.com/zju3dv/SADL"})],
        same_app_fn=same_app,
    )
    assert h.plan.active_idx == 1
    assert h.plan.active().id == 2


def test_calculator_split_types_in_same_turn_clear_ac_only_once():
    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((180, 180, 180)), width=120, height=80, t=1.0, seq=2)
    turns = [
        'open "Calculator"\n',
        'type "316+312+"\ntype "104"\npress return\ndone "732"\n',
    ]
    brain, sink, _ = _make_brain(turns, [f1, f2], dry_run=False)
    res = asyncio.run(brain.run("Open Calculator and compute 316+312+104"))
    assert res.status == "done"
    assert sink.executed.count("press escape") == 1
    assert sink.executed.count("press c") == 1
    assert sink.executed == [
        'open "Calculator"',
        "press escape",
        "press c",
        "press 3",
        "press 1",
        "press 6",
        "press shift+equal",
        "press 3",
        "press 1",
        "press 2",
        "press shift+equal",
        "press 1",
        "press 0",
        "press 4",
        "press return",
        'done "732"',
    ]


def test_jepa_visual_settle_waits_past_small_skeleton_frame():
    from freefall.brain.harness import JepaVisualGate

    class _ProgressiveRing:
        def __init__(self, frames):
            self._frames = frames
            self._idx = 0

        def newest(self):
            f = self._frames[min(self._idx, len(self._frames) - 1)]
            self._idx += 1
            return f

    pre = _jpeg((250, 250, 250))
    # Simulate a tiny loading skeleton (below min_content_bytes) followed by a richer loaded frame
    skel = Frame(jpeg=_jpeg((235, 235, 235)), width=120, height=80, t=0.1, seq=1)
    loaded_bytes = _jpeg((90, 120, 160)) + (b"\x00" * 6000)
    loaded = Frame(jpeg=loaded_bytes, width=120, height=80, t=0.5, seq=2)
    ring = _ProgressiveRing([skel, skel, loaded, loaded, loaded])
    settled = asyncio.run(
        JepaVisualGate.wait_visual_settle(
            ring, pre, min_wait_s=0.05, max_wait_s=1.0, poll_s=0.02, min_content_bytes=5000
        )
    )
    assert settled < 0.8 and ring._idx >= 4


def test_v04_intent_gate_ignores_pure_chatter_with_zero_desktop_actions():
    from freefall.brain.blackboard import SessionBlackboard

    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    fast = _ScriptProvider(['{"kind":"noise","clean_task":"","stripped_noise":"lunch small talk"}'])
    primary = _ScriptProvider([])
    sink = _FakeSink()
    bb = SessionBlackboard(path=None)
    brain = Brain(
        provider=primary,
        fast_provider=fast,
        decider=None,
        ring=_FakeRing([f1]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=5, dry_run=False, verify_done=False, replan_check=False,
            harness=True, harness_intent_gate=True,
        ),
        printer=lambda _: None,
        blackboard=bb,
    )
    brain.harness.experience.path = None
    res = asyncio.run(brain.run("哎今天好热啊，中午吃面还是吃汉堡？哈哈算了随便吧"))
    assert res.status == "done"
    assert res.turns == 0
    assert res.commands == 0
    assert sink.executed == []
    assert len(primary.seen_contexts) == 0


def test_v04_intent_gate_strips_noise_and_resolves_blackboard_facts_across_turns():
    from freefall.brain.blackboard import SessionBlackboard

    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((180, 180, 180)), width=120, height=80, t=1.0, seq=2)
    bb = SessionBlackboard(path=None)
    bb.record_outcome(
        goal="Check SuperNav and SADL stars",
        summary="SuperNav=316, SADL=312",
        notes=["SuperNav stars: 316", "SADL stars: 312"],
        apps=["Google Chrome"],
        typed_entries=["https://github.com/zju3dv/SuperNav", "https://github.com/zju3dv/SADL"],
    )
    # Turn 0.5 fast IntentGate strips chatter & resolves "刚才那俩仓库" using Blackboard!
    fast = _ScriptProvider([
        '{"kind":"task","clean_task":"先打开苹果计算器计算 SuperNav(316) + SADL(312)，然后打开备忘录记录结果","stripped_noise":"别买奶茶了"}',
        'open "Calculator"\n',
        'type "316+312"\npress return\nnote "Sum: 628"\ndone "628"\n',
    ])
    primary = _ScriptProvider([
        '{"end_state":"Calculator shows 628","milestones":[{"id":1,"app":"Calculator","goal":"Compute 316+312","tier":"fast"}]}',
    ])
    sink = _FakeSink()
    brain = Brain(
        provider=primary,
        fast_provider=fast,
        decider=None,
        ring=_FakeRing([f1, f2]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=5, dry_run=False, verify_done=False, replan_check=False,
            app_response_timeout_s=0.01, harness=True, harness_intent_gate=True,
        ),
        printer=lambda _: None,
        blackboard=bb,
    )
    brain.harness.experience.path = None
    res = asyncio.run(brain.run("算了别买奶茶了，对了帮我用计算器把刚才那俩仓库的 Star 加一下然后记备忘录"))
    assert res.status == "done"
    assert "316" in brain.task and "312" in brain.task
    assert "奶茶" not in brain.task
    assert "press 3" in sink.executed and "press return" in sink.executed
    # Fast IntentGate saw the Blackboard facts, and the new note was persisted back onto the Blackboard!
    assert "SuperNav stars: 316" in fast.seen_contexts[0]
    assert "Sum: 628" in bb.facts


def test_v04_clear_memory_command_resets_blackboard_at_zero_cost():
    from freefall.brain.blackboard import SessionBlackboard

    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    bb = SessionBlackboard(path=None)
    bb.record_outcome(goal="Old task", notes=["Old fact: 123"])
    assert bb.has_context()
    primary = _ScriptProvider([])
    fast = _ScriptProvider([])
    sink = _FakeSink()
    brain = Brain(
        provider=primary,
        fast_provider=fast,
        decider=None,
        ring=_FakeRing([f1]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=5, dry_run=False, verify_done=False, replan_check=False,
            harness=True, harness_intent_gate=True,
        ),
        printer=lambda _: None,
        blackboard=bb,
    )
    brain.harness.experience.path = None
    res = asyncio.run(brain.run("清空记忆"))
    assert res.status == "done" and res.turns == 0
    assert not bb.has_context()
    assert len(fast.seen_contexts) == 0 and len(primary.seen_contexts) == 0


def test_v04_session_blackboard_persists_on_disk_and_expires_after_ttl():
    import tempfile, time
    from pathlib import Path
    from freefall.brain.blackboard import SessionBlackboard

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "bb.json"
        bb1 = SessionBlackboard(path=p, ttl_s=60.0)
        bb1.record_outcome(
            goal="Check repo",
            summary="316 stars",
            notes=["SuperNav stars: 316"],
            apps=["Google Chrome"],
            typed_entries=["https://github.com/zju3dv/SuperNav"],
        )
        bb2 = SessionBlackboard(path=p, ttl_s=60.0)
        rendered = bb2.render()
        assert "SuperNav stars: 316" in rendered
        assert "github.com/zju3dv/SuperNav" in rendered
        # Simulate expiry beyond TTL
        raw = p.read_text(encoding="utf-8").replace(str(round(bb1.updated_at, 2)), str(round(time.time() - 999, 2)))
        p.write_text(raw, encoding="utf-8")
        bb3 = SessionBlackboard(path=p, ttl_s=60.0)
        assert not bb3.has_context()


def test_v05_replan_cancels_stale_plan_on_jepa_surprise_and_continues_remaining_gap():
    from freefall.brain.blackboard import SessionBlackboard

    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    # Huge sudden full-screen brightness shift simulates an unexpected modal popup after local click!
    f2 = Frame(jpeg=_jpeg((35, 35, 35)), width=120, height=80, t=1.0, seq=2)
    f3 = Frame(jpeg=_jpeg((220, 220, 220)), width=120, height=80, t=2.0, seq=3)

    init_plan = (
        '{"end_state":"Notes has summary","milestones":['
        '{"id":1,"app":"Google Chrome","goal":"Click button and read metric","tier":"fast"},'
        '{"id":2,"app":"Notes","goal":"Write summary note","tier":"fast"}]}'
    )
    replan_json = (
        '{"diagnosis":"Cookie modal popup blocking page","action_mode":"replan","obstacle_category":"popup_overlay",'
        '"recovery_lesson":"Press escape to dismiss modal overlay before resuming.",'
        '"end_state":"Notes has summary","milestones":['
        '{"id":1,"app":"Google Chrome","goal":"Press escape to close popup","tier":"fast"},'
        '{"id":2,"app":"Notes","goal":"Write summary note","tier":"fast"}]}'
    )
    primary = _ScriptProvider([init_plan, replan_json])
    fast = _ScriptProvider([
        'note "Metric: 42"\nclick 50 40 left\n',
        'press escape\nopen "Notes"\n',
        'press cmd+n\ntype "Metric: 42"\ndone "Recovered from popup and wrote note"\n',
    ])
    sink = _FakeSink()
    bb = SessionBlackboard(path=None)
    brain = Brain(
        provider=primary,
        fast_provider=fast,
        decider=None,
        ring=_FakeRing([f1, f2, f3]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=6, dry_run=False, verify_done=False, replan_check=False,
            app_response_timeout_s=0.01, harness=True, harness_replan=True,
        ),
        printer=lambda _: None,
        blackboard=bb,
    )
    brain.harness.experience.path = None
    res = asyncio.run(brain.run("第一步点击按钮读取指标，然后打开备忘录新建笔记写入汇总"))
    assert res.status == "done"
    assert brain.harness.replan_count == 1
    assert brain.harness.plan_stage == 2
    assert "popup_overlay" in brain.harness.experience.obstacle_lessons
    # Replanner saw the prior saved note so it preserved progress!
    assert "Metric: 42" in primary.seen_contexts[1]
    assert "Stage 2 RE-PLANNED" in fast.seen_contexts[1]
    assert "press escape" in sink.executed


def test_v05_replan_pauses_safely_on_captcha_and_saves_progress_to_blackboard():
    from freefall.brain.blackboard import SessionBlackboard

    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((30, 30, 30)), width=120, height=80, t=1.0, seq=2)

    init_plan = (
        '{"end_state":"All steps done","milestones":['
        '{"id":1,"app":"Google Chrome","goal":"Read Repo A","tier":"fast"},'
        '{"id":2,"app":"Notes","goal":"Write report","tier":"fast"}]}'
    )
    captcha_replan = (
        '{"diagnosis":"Cloudflare Turnstile CAPTCHA blocking access","action_mode":"ask_user",'
        '"obstacle_category":"captcha_auth_gate",'
        '"user_message":"已完成前序数据记录（RepoA=316），当前页面出现人机验证码，请手动通过后告诉我继续。",'
        '"milestones":[]}'
    )
    primary = _ScriptProvider([init_plan, captcha_replan])
    fast = _ScriptProvider(['note "RepoA stars: 316"\nclick 50 40 left\n'])
    sink = _FakeSink()
    bb = SessionBlackboard(path=None)
    brain = Brain(
        provider=primary,
        fast_provider=fast,
        decider=None,
        ring=_FakeRing([f1, f2]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=5, dry_run=False, verify_done=False, replan_check=False,
            app_response_timeout_s=0.01, harness=True, harness_replan=True,
        ),
        printer=lambda _: None,
        blackboard=bb,
    )
    brain.harness.experience.path = None
    res = asyncio.run(brain.run("第一步读取 RepoA，然后打开备忘录写报告"))
    assert res.status == "asked"
    assert "人机验证码" in res.summary
    assert brain.harness.replan_count == 1
    # Completed progress was saved onto SessionBlackboard before pausing!
    assert "RepoA stars: 316" in bb.facts
    assert any("Cloudflare Turnstile CAPTCHA" in f for f in bb.facts)


def test_v05_replan_respects_max_replan_cap_and_cooldown():
    import json
    from freefall.brain.harness import GoalHarness, parse_plan_json

    h = GoalHarness(experience=None)
    h.experience.path = None
    h.plan = parse_plan_json(json.dumps({
        "end_state": "done",
        "milestones": [{"id": 1, "app": "Chrome", "goal": "step 1", "tier": "fast"}],
    }))
    h._last_replan_turn = 3
    # Within 2-turn cooldown -> must NOT trigger
    assert h.should_replan(turn=4, stall_turns=3) is None
    # Past cooldown -> stall_turns=2 does NOT prematurely replan; stall_turns >= 3 DOES
    assert h.should_replan(turn=5, stall_turns=2) is None
    assert h.should_replan(turn=5, stall_turns=3) == "visual_stall_3"
    # At max_replans cap -> must NOT trigger
    h.replan_count = h.max_replans
    assert h.should_replan(turn=9, stall_turns=4) is None


def test_v05_url_redirect_loop_breaker_blocks_3rd_attempt_and_triggers_replan():
    from freefall.brain.blackboard import SessionBlackboard

    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((220, 220, 220)), width=120, height=80, t=1.0, seq=2)
    f3 = Frame(jpeg=_jpeg((200, 200, 200)), width=120, height=80, t=2.0, seq=3)

    init_plan = (
        '{"end_state":"Notes has top videos","bootstrap_actions":['
        '"open \\"Google Chrome\\"","press cmd+t","type \\"https://www.youtube.com/feed/trending\\"","press return"],'
        '"milestones":[{"id":1,"app":"Google Chrome","goal":"Open trending and list top 3","tier":"fast"},'
        '{"id":2,"app":"Notes","goal":"Write summary","tier":"fast"}]}'
    )
    replan_json = (
        '{"diagnosis":"/feed/trending redirects to YouTube home","action_mode":"replan",'
        '"obstacle_category":"url_redirect_or_retired",'
        '"revised_task":"直接从当前 YouTube 首页挑选前 3 个普通热门视频记录标题，然后打开备忘录写总结",'
        '"recovery_lesson":"Use sidebar Explore/Trending or visible top videos when /feed/trending redirects.",'
        '"end_state":"Notes has top videos","milestones":['
        '{"id":1,"app":"Google Chrome","goal":"Read top 3 visible videos on current page","tier":"fast"},'
        '{"id":2,"app":"Notes","goal":"Write summary","tier":"fast"}]}'
    )
    primary = _ScriptProvider([init_plan, replan_json])
    fast = _ScriptProvider([
        # Attempt #2 (retry allowed once)
        'press cmd+t\ntype "https://www.youtube.com/feed/trending"\npress return\n',
        # Attempt #3 -> MUST be blocked by URL-LOOP-BREAKER, auto-close blank tab, & trigger Stage 2 replan!
        'press cmd+t\ntype "https://www.youtube.com/feed/trending"\npress return\n',
        # Stage 2 recovered -> pivots to reading visible videos & writing Notes
        'note "Top 1: Video A"\nopen "Notes"\n',
        'press cmd+n\ntype "Top 1: Video A"\ndone "Recovered from URL redirect loop"\n',
    ])
    sink = _FakeSink()
    bb = SessionBlackboard(path=None)
    brain = Brain(
        provider=primary,
        fast_provider=fast,
        decider=None,
        ring=_FakeRing([f1, f2, f3]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=6, dry_run=False, verify_done=False, replan_check=False,
            app_response_timeout_s=0.01, harness=True, harness_replan=True,
        ),
        printer=lambda _: None,
        blackboard=bb,
    )
    brain.harness.experience.path = None
    res = asyncio.run(brain.run("第一步打开 https://www.youtube.com/feed/trending 看热门视频，然后打开备忘录写总结"))
    assert res.status == "done"
    assert brain.harness.replan_count == 1
    assert brain.harness.plan_stage == 2
    assert any("blocked: URL redirect/retry loop" in c for c in brain.confirmed)
    assert "press cmd+w" in sink.executed  # auto-closed empty tab opened for blocked URL!
    assert "youtube.com/feed/trending (2x)" in primary.seen_contexts[1]
    # Line-1 Task was rewritten by Stage 2 replan so /feed/trending is GONE from executor's prompt!
    assert "/feed/trending" not in brain.task
    assert "直接从当前 YouTube 首页" in fast.seen_contexts[2].splitlines()[0]


def test_v05_exhausted_replan_spin_fuse_pauses_cleanly_instead_of_looping():
    from freefall.brain.blackboard import SessionBlackboard

    frames = [Frame(jpeg=_jpeg((200 + i * 5, 200, 200)), width=120, height=80, t=float(i), seq=i + 1) for i in range(10)]
    init_plan = (
        '{"end_state":"Done","milestones":[{"id":1,"app":"Google Chrome","goal":"Find retired button","tier":"fast"}]}'
    )
    # Simulate 8 turns of futile clicking without advancing milestone after replans are already exhausted!
    primary = _ScriptProvider([init_plan] + ['click 50 40 left\n' for _ in range(10)])
    fast = _ScriptProvider(['note "Saved partial fact: 99"\nclick 50 40 left\n'] + ['click 50 40 left\n' for _ in range(10)])
    sink = _FakeSink()
    bb = SessionBlackboard(path=None)
    brain = Brain(
        provider=primary,
        fast_provider=fast,
        decider=None,
        ring=_FakeRing(frames),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=15, dry_run=False, verify_done=False, replan_check=False,
            app_response_timeout_s=0.01, harness=True, harness_replan=True,
        ),
        printer=lambda _: None,
        blackboard=bb,
    )
    brain.harness.experience.path = None
    # Simulate that all 3 replans have already been consumed by patching max_replans=0
    brain.harness.max_replans = 0
    res = asyncio.run(brain.run("第一步寻找页面上的按钮，然后打开备忘录记下来"))
    assert res.status == "asked"
    assert res.turns <= 8
    assert "自动暂停" in res.summary
    assert "Saved partial fact: 99" in bb.facts


def test_v06_stale_click_error_does_not_mutate_or_poison_dead_zones():
    """Transient stale_target / not_idle click rejections never ran on macOS and must NOT poison dead_zones or stall_turns."""
    from freefall.brain.blackboard import SessionBlackboard

    class _StaleOnceSink(_FakeSink):
        def __init__(self):
            super().__init__()
            self._failed_once = False

        async def execute(self, cmd, frame):
            self.executed.append(cmd.raw)
            if cmd.verb == "click" and not self._failed_once:
                self._failed_once = True
                return ExecResult(cmd, posted_t=None, error="stale_target: frame aged out")
            return ExecResult(cmd, posted_t=0.1)

    same_frame = Frame(jpeg=_jpeg((220, 220, 220)), width=120, height=80, t=0.0, seq=1)
    next_frame = Frame(jpeg=_jpeg((220, 220, 220)), width=120, height=80, t=1.0, seq=2)
    done_frame = Frame(jpeg=_jpeg((120, 120, 120)), width=120, height=80, t=2.0, seq=3)
    plan = '{"end_state":"Clicked button","milestones":[{"id":1,"app":"Google Chrome","goal":"Click filter","tier":"primary"}]}'
    primary = _ScriptProvider([plan, "click 60 40 left\n", "click 60 40 left\n", 'done "ok"\n'])
    sink = _StaleOnceSink()
    logs: list[str] = []
    brain = Brain(
        provider=primary,
        decider=None,
        ring=_FakeRing([same_frame, next_frame, done_frame]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=5, dry_run=False, verify_done=False, replan_check=False,
            app_response_timeout_s=0.01, harness=True, harness_replan=True,
        ),
        printer=logs.append,
        blackboard=SessionBlackboard(path=None),
    )
    brain.harness.experience.path = None
    res = asyncio.run(brain.run("第一步点击筛选按钮，然后完成任务"))
    assert res.status == "done"
    assert brain.memory.dead_zones == []
    assert brain.memory.stall_turns == 0
    assert brain.harness.replan_count == 0
    assert not any("JEPA-GATE zero_effect" in line for line in logs)


def test_v06_three_tier_dynamic_routing_and_thinking_clone():
    """3-tier routing must allocate fast/primary/heavy + dynamic max_tokens and clone GeminiProvider thinking_level cleanly."""
    from freefall.brain.harness import GoalHarness, GoalPlan, Milestone
    from freefall.providers.gemini import GeminiProvider

    base_gem = GeminiProvider(
        model="gemini-3.5-flash",
        api_key="test-key",
        base_url="https://example.invalid",
        thinking={"thinkingLevel": "low"},
    )
    heavy_gem = base_gem.with_thinking_level("high")
    assert base_gem.thinking_level == "low"
    assert heavy_gem.thinking_level == "high"
    assert heavy_gem.thinking == {"thinkingLevel": "high"}
    assert heavy_gem.name == "gemini:gemini-3.5-flash[high]"

    h = GoalHarness()
    h.experience.path = None
    h.plan = GoalPlan(
        end_state="Done",
        milestones=[
            Milestone(id=1, app="Notes", goal="Write summary", tier="fast"),
            Milestone(id=2, app="Google Chrome", goal="Search YouTube", tier="primary"),
            Milestone(id=3, app="Google Chrome", goal="Pick top 3 non-Short videos & like", tier="heavy"),
        ],
    )
    fast_p = _ScriptProvider([])
    primary_p = _ScriptProvider([])
    heavy_p = _ScriptProvider([])

    # Milestone 1 (fast) with 0 stalls -> Tier 1 fast + tighter token cap
    p, tier, mtok = h.choose_route(primary_p, fast_p, heavy_p, stall_turns=0, base_max_tokens=2400)
    assert p is fast_p and tier == "fast" and mtok == 1400

    # Stall or guard escalation on fast milestone -> Tier 3 heavy + expanded thinking budget
    h.escalate_next_turn("loop_detected")
    p, tier, mtok = h.choose_route(primary_p, fast_p, heavy_p, stall_turns=0, base_max_tokens=2400)
    assert p is heavy_p and tier == "heavy" and mtok == 4096

    # After Tier 3 handles 1 turn, one-shot escalation clears and returns to Tier 1 on clean fast milestone
    h.record_usage(used_fast=False, used_heavy=True, in_tok=1200, out_tok=400)
    p, tier, mtok = h.choose_route(primary_p, fast_p, heavy_p, stall_turns=0, base_max_tokens=2400)
    assert p is fast_p and tier == "fast"
    assert "heavy=1t(1200in/400out)" in h.cost_summary_line()

    # Milestone 2 (primary) -> Tier 2 primary, then escalates to heavy after >=5 turns on same milestone
    h.plan.active_idx = 1
    h.turns_on_active_milestone = 0
    p, tier, mtok = h.choose_route(primary_p, fast_p, heavy_p, stall_turns=0, base_max_tokens=2400)
    assert p is primary_p and tier == "primary" and mtok == 2400
    h.turns_on_active_milestone = 5
    p, tier, mtok = h.choose_route(primary_p, fast_p, heavy_p, stall_turns=0, base_max_tokens=2400)
    assert p is heavy_p and tier == "heavy" and mtok == 4096

    # Milestone 3 (heavy) -> Tier 3 heavy directly on first turn
    h.plan.active_idx = 2
    h.turns_on_active_milestone = 0
    p, tier, mtok = h.choose_route(primary_p, fast_p, heavy_p, stall_turns=0, base_max_tokens=2400)
    assert p is heavy_p and tier == "heavy" and mtok == 4096


def test_v06_exhausted_replan_fuse_credits_large_page_transition():
    """After replans are exhausted, clicking into a new video page (large visual shift) must credit progress instead of tripping the spin fuse."""
    from freefall.brain.blackboard import SessionBlackboard

    f_list = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    f_video = Frame(jpeg=_jpeg((35, 35, 35)), width=120, height=80, t=1.0, seq=2)
    f_liked = Frame(jpeg=_jpeg((60, 60, 60)), width=120, height=80, t=2.0, seq=3)
    plan = '{"end_state":"Liked video","milestones":[{"id":1,"app":"Google Chrome","goal":"Open video and like","tier":"heavy"}]}'
    primary = _ScriptProvider([plan, "click 60 40 left\n", "wait 100\n", 'done "liked"\n'])
    sink = _FakeSink()
    brain = Brain(
        provider=primary,
        decider=None,
        ring=_FakeRing([f_list, f_video, f_liked]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=6, dry_run=False, verify_done=False, replan_check=False,
            app_response_timeout_s=0.01, harness=True, harness_replan=True,
        ),
        printer=lambda _: None,
        blackboard=SessionBlackboard(path=None),
    )
    brain.harness.experience.path = None
    # Simulate all replans exhausted and 5 turns already spent on this milestone before clicking into Video #1
    brain.harness.max_replans = 0
    orig_compile = brain.harness.compile

    async def _compile_and_age(*args, **kwargs):
        res = await orig_compile(*args, **kwargs)
        brain.harness.turns_on_active_milestone = 5
        return res

    brain.harness.compile = _compile_and_age
    res = asyncio.run(brain.run("第一步打开视频，然后点赞并完成"))
    assert res.status == "done"
    assert brain.harness.turns_on_active_milestone <= 4


def test_v06_blackboard_filters_unrelated_github_facts_on_fresh_youtube_task():
    """Unrelated prior GitHub facts must not bleed into fresh YouTube/Notes tasks, while follow-ups & topic matches still see them."""
    from freefall.brain.blackboard import SessionBlackboard

    bb = SessionBlackboard(path=None)
    bb.record_outcome(
        goal="Check SuperNav and SADL stars on GitHub",
        summary="SuperNav=316, SADL=312",
        notes=["SuperNav stars: 316", "SADL stars: 312"],
        apps=["Google Chrome"],
        typed_entries=["https://github.com/zju3dv/SuperNav"],
    )
    # Completely unrelated fresh YouTube task -> empty blackboard context (no hallucination bleed!)
    yt_ctx = bb.render(current_task="打开 Google Chrome 去 YouTube 搜索今日热门视频并给前三个点赞后用备忘录总结")
    assert yt_ctx == ""
    # Explicit follow-up reference -> keeps facts
    followup_ctx = bb.render(current_task="把刚才那俩仓库的 star 数加起来记备忘录")
    assert "SuperNav stars: 316" in followup_ctx
    # Direct topic overlap -> keeps matching fact
    topic_ctx = bb.render(current_task="帮我复查一下 SuperNav 仓库的数据")
    assert "SuperNav stars: 316" in topic_ctx


def test_v06_bootstrap_injects_anti_reopen_feedback_for_turn_1():
    """When Turn-0 bootstrap opens a URL in Chrome, Turn 1 must receive explicit feedback not to reopen it."""
    from freefall.brain.blackboard import SessionBlackboard

    f1 = Frame(jpeg=_jpeg((120, 140, 160)), width=120, height=80, t=0.0, seq=1)
    f2 = Frame(jpeg=_jpeg((80, 90, 100)), width=120, height=80, t=1.0, seq=2)
    plan = (
        '{"end_state":"Searched YouTube","bootstrap_actions":['
        '"open \\"Google Chrome\\"","press cmd+t","type \\"https://www.youtube.com\\"","press return"'
        '],"milestones":[{"id":1,"app":"Google Chrome","goal":"Search YouTube","tier":"primary"}]}'
    )
    primary = _ScriptProvider([plan, 'done "searched"\n'])
    sink = _FakeSink()
    brain = Brain(
        provider=primary,
        decider=None,
        ring=_FakeRing([f1, f2]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=3, dry_run=False, verify_done=False, replan_check=False,
            app_response_timeout_s=0.01, harness=True, harness_replan=True,
        ),
        printer=lambda _: None,
        blackboard=SessionBlackboard(path=None),
    )
    brain.harness.experience.path = None
    # Speed up settle for unit test
    from freefall.brain import harness as harness_mod

    orig_settle = harness_mod.JepaVisualGate.wait_visual_settle

    async def _fast_settle(*args, **kwargs):
        return 0.01

    harness_mod.JepaVisualGate.wait_visual_settle = classmethod(lambda cls, *a, **kw: _fast_settle())
    try:
        res = asyncio.run(brain.run("第一步打开 https://www.youtube.com ，然后搜索热门视频"))
    finally:
        harness_mod.JepaVisualGate.wait_visual_settle = orig_settle
    assert res.status == "done"
    assert len(primary.seen_contexts) >= 2
    assert "Bootstrap already opened https://www.youtube.com" in primary.seen_contexts[1]
    assert "Do NOT open Chrome" in primary.seen_contexts[1]


def test_v07_file_finder_intent_detection_vs_web_tasks():
    from freefall.brain.file_finder import has_followup_beyond_open, is_local_file_find_request, wants_picker_window

    assert is_local_file_find_request("找到桌面上关于欧洲expo报销的文件夹并且打开")
    assert is_local_file_find_request("帮我找下最近下载的发票PDF打开窗口让我点选")
    assert wants_picker_window("帮我找下最近下载的发票PDF打开窗口让我点选")
    assert not has_followup_beyond_open("找到桌面上关于欧洲expo报销的文件夹并且打开")
    assert has_followup_beyond_open("找到桌面上的报价表格然后把金额记进备忘录")
    # Must NEVER hijack web/browser tasks or app document-creation tasks!
    assert not is_local_file_find_request("帮我打开 Google Chrome 访问 https://github.com/trending")
    assert not is_local_file_find_request("上网找到 GitHub 本周 star 最快的项目")
    assert not is_local_file_find_request("打开 WPS 新建文档写一段文字")
    assert not is_local_file_find_request("帮我打开 wps，然后新建 word 文档写一篇介绍")


def test_v07_file_finder_fuzzy_scores_bilingual_and_builds_safe_symlink_picker():
    import tempfile
    from pathlib import Path
    from freefall.brain.file_finder import open_matches_in_finder, search_local_files

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        d1 = root / "2026欧洲EXPO展会报销"
        d2 = root / "欧洲出差报销汇总"
        d3 = root / "其他无关照片"
        d1.mkdir()
        d2.mkdir()
        d3.mkdir()
        f1 = d1 / "expo_hotel_invoice.pdf"
        f1.write_text("pdf", encoding="utf-8")
        f2 = root / "expo_2026_报销单.xlsx"
        f2.write_text("xlsx", encoding="utf-8")

        # 1. Clear folder match wins when asking for folder
        m_folder = search_local_files(
            "找到桌面上关于欧洲expo报销的文件夹并且打开", roots=[root], use_spotlight=False
        )
        assert m_folder and m_folder[0].path == d1 and m_folder[0].is_dir

        # 2. Ambiguous / explicit "let me pick" builds symlink picker window cleanly without touching real files
        picker_dir = root / "_picker_cache"
        mode, opened = open_matches_in_finder(m_folder, force_picker=True, picker_dir=picker_dir, execute=False)
        assert mode == "picker_window" and opened == picker_dir
        links = sorted(p.name for p in picker_dir.iterdir() if p.is_symlink())
        assert len(links) >= 2
        assert links[0].startswith("01_") and "2026欧洲EXPO展会报销" in links[0]
        assert (picker_dir / links[0]).resolve() == d1.resolve()

        # 3. Single file match returns reveal_file (open -R)
        m_xlsx = search_local_files("找一下expo报销单excel表格", roots=[root], use_spotlight=False)
        assert m_xlsx and m_xlsx[0].path == f2
        mode2, opened2 = open_matches_in_finder([m_xlsx[0]], force_picker=False, picker_dir=picker_dir, execute=False)
        assert mode2 == "reveal_file" and opened2 == f2


def test_v07_finder_experience_prior_and_heavy_routing_threshold():
    from freefall.brain.experience import ExperiencePlaybook
    from freefall.brain.harness import GoalHarness, parse_plan_json

    pb = ExperiencePlaybook(path=None)
    assert "Desktop" in pb.app_tip("访达")
    assert "double" in pb.app_tip("Finder")

    # Verify heavy does NOT trigger prematurely at turn 3 (waits until >=5 turns on active milestone)
    h = GoalHarness(experience=pb)
    h.plan = parse_plan_json('{"end_state":"ok","milestones":[{"id":1,"app":"Chrome","goal":"step","tier":"primary"}]}')
    h.turns_on_active_milestone = 3
    p_prim, p_fast, p_heavy = _ScriptProvider([]), _ScriptProvider([]), _ScriptProvider([])
    prov, tier, _ = h.choose_route(p_prim, p_fast, p_heavy, stall_turns=0)
    assert tier == "primary" and prov is p_prim
    h.turns_on_active_milestone = 5
    prov2, tier2, _ = h.choose_route(p_prim, p_fast, p_heavy, stall_turns=0)
    assert tier2 == "heavy" and prov2 is p_heavy


def test_v08_self_learning_distills_unfamiliar_app_path_and_recalls_on_run2():
    import tempfile
    from pathlib import Path
    from freefall.brain.blackboard import SessionBlackboard
    from freefall.brain.experience import ExperiencePlaybook

    with tempfile.TemporaryDirectory() as td:
        exp_path = Path(td) / "experience.json"
        f0 = Frame(jpeg=_jpeg((250, 250, 250)), width=120, height=80, t=0.0, seq=1)
        f1 = Frame(jpeg=_jpeg((220, 220, 220)), width=120, height=80, t=0.5, seq=2)
        f2 = Frame(jpeg=_jpeg((160, 160, 160)), width=120, height=80, t=1.0, seq=3)
        f3 = Frame(jpeg=_jpeg((90, 90, 90)), width=120, height=80, t=2.0, seq=4)

        # Run #1: Unfamiliar app `wpsoffice` -> clicks verified New Doc button, types private text, finishes!
        distill_reply = (
            '{"lessons":[{"app":"wpsoffice","tip":"In WPS Office, click New (+ 新建) near @(42,20), pick Blank Word Doc, then type directly."}]}'
        )
        primary1 = _ScriptProvider([
            'open "wpsoffice"\n',
            'click 42 20 left\n',
            'type "Private confidential paragraph about Q4 plan"\ndone "Created WPS doc"\n',
        ])
        fast1 = _ScriptProvider([distill_reply])
        sink1 = _FakeSink()
        brain1 = Brain(
            provider=primary1,
            fast_provider=fast1,
            decider=None,
            ring=_FakeRing([f0, f1, f2, f3]),
            executor=sink1,
            gate=SafetyGate(None, live=False),
            clock=SessionClock(),
            config=BrainConfig(
                max_turns=5, dry_run=False, verify_done=False, replan_check=False,
                app_response_timeout_s=0.01, harness=True,
            ),
            printer=lambda _: None,
            blackboard=SessionBlackboard(path=None),
        )
        brain1.harness.experience = ExperiencePlaybook(path=exp_path)
        res1 = asyncio.run(brain1.run("打开 WPS 新建文档写一段文字"))
        assert res1.status == "done"

        # Verify privacy: private typed text NEVER entered the distiller prompt or experience.json!
        assert "Private confidential" not in fast1.seen_contexts[0]
        raw_disk = exp_path.read_text(encoding="utf-8")
        assert "Private confidential" not in raw_disk
        assert "wpsoffice" in raw_disk and "New (+ 新建)" in raw_disk

        # Run #2: New Brain loads experience.json from disk and recalls learned WPS workflow on Turn 1!
        primary2 = _ScriptProvider(['open "wpsoffice"\n', 'click 42 20 left\ntype "Hello"\ndone "fast!"\n'])
        brain2 = Brain(
            provider=primary2,
            decider=None,
            ring=_FakeRing([f1, f2]),
            executor=_FakeSink(),
            gate=SafetyGate(None, live=False),
            clock=SessionClock(),
            config=BrainConfig(
                max_turns=4, dry_run=False, verify_done=False, replan_check=False,
                app_response_timeout_s=0.01, harness=True,
            ),
            printer=lambda _: None,
            blackboard=SessionBlackboard(path=None),
        )
        brain2.harness.experience = ExperiencePlaybook(path=exp_path)
        res2 = asyncio.run(brain2.run("打开 WPS 写一段新内容"))
        assert res2.status == "done"
        assert "New (+ 新建)" in primary2.seen_contexts[0]


def test_v08_stale_capture_guard_aborts_frozen_frame_at_zero_vlm_cost():
    from freefall.brain.blackboard import SessionBlackboard

    # Simulate a frozen 50-minute-old frame after macOS sleep/lock (frame.t = -3000s)
    frozen = Frame(jpeg=_jpeg((200, 200, 200)), width=120, height=80, t=-3000.0, seq=943)
    primary = _ScriptProvider(['open "wpsoffice"\n'])
    sink = _FakeSink()
    brain = Brain(
        provider=primary,
        decider=None,
        ring=_FakeRing([frozen]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(
            max_turns=5, dry_run=False, verify_done=False, replan_check=False,
            app_response_timeout_s=0.01, harness=True,
        ),
        printer=lambda _: None,
        blackboard=SessionBlackboard(path=None),
    )
    brain.harness.experience.path = None
    res = asyncio.run(brain.run("帮我打开 WPS 新建文档"))
    assert res.status == "asked"
    assert "画面已冻结" in res.summary
    # Zero VLM calls and zero desktop actions wasted on a frozen frame!
    assert len(primary.seen_contexts) == 0
    assert sink.executed == []


def test_v08_same_app_matches_wpsoffice_and_wps_office_space_variant():
    from freefall.brain.loop import same_app

    assert same_app("wpsoffice", "WPS Office")
    assert same_app("WPS Office", "wpsoffice")
    assert same_app("wps", "WPS Office")


def test_v09_natural_language_teach_persists_rule_at_zero_visual_cost_and_recalls():
    import tempfile
    from pathlib import Path
    from freefall.brain.blackboard import SessionBlackboard
    from freefall.brain.experience import DEFAULT_APP_PRIORS, ExperiencePlaybook

    # Source priors remain strictly OS-level (no hardcoded third-party apps like wpsoffice/notion)
    assert "wpsoffice" not in DEFAULT_APP_PRIORS
    assert "notion" not in DEFAULT_APP_PRIORS

    with tempfile.TemporaryDirectory() as td:
        exp_path = Path(td) / "experience.json"
        f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
        teach_json = (
            '{"kind":"teach","clean_task":"","stripped_noise":"","teach_app":"Notion",'
            '"teach_rule":"WHEN in Notion -> press cmd+k to jump directly to a page; ONCE page opens -> stop searching."}'
        )
        fast = _ScriptProvider([teach_json])
        primary = _ScriptProvider([])
        sink = _FakeSink()
        brain = Brain(
            provider=primary,
            fast_provider=fast,
            decider=None,
            ring=_FakeRing([f1]),
            executor=sink,
            gate=SafetyGate(None, live=False),
            clock=SessionClock(),
            config=BrainConfig(
                max_turns=5, dry_run=False, verify_done=False, replan_check=False,
                harness=True, harness_intent_gate=True,
            ),
            printer=lambda _: None,
            blackboard=SessionBlackboard(path=None),
        )
        brain.harness.experience = ExperiencePlaybook(path=exp_path)
        res = asyncio.run(brain.run("记住：以后在 Notion 里直接按 cmd+k 搜页面，不要慢慢翻侧边栏"))
        assert res.status == "done" and res.turns == 0 and res.commands == 0
        assert sink.executed == [] and len(primary.seen_contexts) == 0

        # Reload from disk and verify immediate recall for Notion AND general habits
        pb2 = ExperiencePlaybook(path=exp_path)
        assert "cmd+k" in pb2.app_tip("Notion")
        pb2.record_app_note("general", "WHEN sending external messages -> pause for user confirmation first.")
        tips = pb2.matching_app_tips_for_task("帮我打开 Notion 找项目文档")
        assert any("notion" in t and "cmd+k" in t for t in tips)
        assert any("general" in t and "confirmation" in t for t in tips)


def test_v091_stabilization_regressions():
    """Verify all v0.9.1 stability fixes:
    1) default heavy thinking disabled for fast 1.5-3s execution turns;
    2) bootstrap auto-inserts press cmd+t before URL;
    3) typing small text doesn't falsely bump stall_turns;
    4) clean structured multi-step URL prompts bypass INTENT-GATE ($0) without bleeding unrelated blackboard facts;
    5) notes survive task add/activate switches and distiller strips leaked prompt constraints.
    """
    from freefall.config import Config
    from freefall.brain.blackboard import ConversationalIntentGate, SessionBlackboard
    from freefall.brain.experience import ExperiencePlaybook
    from freefall.brain.harness import sanitize_bootstrap_actions
    from freefall.brain.memory import DesktopMemory

    assert Config().harness_heavy_thinking_level == ""

    safe = sanitize_bootstrap_actions(
        ['open "Google Chrome"', 'type "https://github.com/org/repoA"', "press return"],
        task="打开 https://github.com/org/repoA 看 stars",
    )
    assert safe == ['open "Google Chrome"', "press cmd+t", 'type "https://github.com/org/repoA"', "press return"]

    mem = DesktopMemory()
    mem.record_action("click", {"x": 421, "y": 286}, turn=1, ok=True)
    mem.record_action("type", {"text": "12"}, turn=1, ok=True)
    mem.observe_turn_delta(0.0005, had_mutation=True, had_type=True)
    assert mem.stall_turns == 0
    assert mem.dead_zones == []

    bb = SessionBlackboard(path=None)
    bb.record_outcome(goal="帮我找桌面报价单", summary="Opened Quotation.xlsx", notes=["Local match #1: /Users/demo/Quotation.xlsx"])
    clean_prompt = (
        "帮我完成以下任务：1) 打开 https://github.com/org/repoA 记录 stars；"
        "2) 打开 https://github.com/org/repoB 记录 stars；"
        "3) 再把上面两个仓库的 star 用计算器相加并写入中文备忘录。"
    )
    should_not_be_called = _ScriptProvider([])
    intent = asyncio.run(ConversationalIntentGate.analyze(clean_prompt, should_not_be_called, bb))
    assert intent.kind == "task" and intent.clean_task == clean_prompt
    assert intent.in_tokens == 0 and len(should_not_be_called.seen_contexts) == 0
    assert bb.render(current_task=clean_prompt) == ""

    pb = ExperiencePlaybook(path=None)
    assert pb.record_app_note("Google Chrome", "WHEN opening URLs -> press cmd+t (<=170 chars, NO personal data")
    assert pb.app_notes["google chrome"][-1] == "WHEN opening URLs -> press cmd+t"

    f1 = Frame(jpeg=_jpeg((240, 240, 240)), width=120, height=80, t=0.0, seq=1)
    primary = _ScriptProvider([
        'note "RepoA stars: 316"\ntask add "Check RepoB"\ntask activate 2',
        'note "RepoB stars: 340"\ndone "both checked"',
    ])
    sink = _FakeSink()
    brain = Brain(
        provider=primary,
        decider=None,
        ring=_FakeRing([f1, f1]),
        executor=sink,
        gate=SafetyGate(None, live=False),
        clock=SessionClock(),
        config=BrainConfig(max_turns=4, dry_run=False, verify_done=False, replan_check=False, harness=False),
        printer=lambda _: None,
        blackboard=SessionBlackboard(path=None),
    )
    res = asyncio.run(brain.run("check two repos"))
    assert res.status == "done"
    assert "RepoA stars: 316" in primary.seen_contexts[1]
    assert "RepoA stars: 316" in brain._current_run_notes()
    assert "RepoB stars: 340" in brain._current_run_notes()

