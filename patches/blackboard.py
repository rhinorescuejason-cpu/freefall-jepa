"""Dual-Channel JEPA Conversational Noise Gate & Persistent Session Blackboard (v0.4).

Extends the Goal-JEPA visual noise-filtering principle to the language/context channel:
1. ConversationalIntentGate (Tier 0 / Tier 0.5 text-only, zero screenshots):
   Filters noisy ambient conversation / casual chatter before any VLM frame is sent.
   - Pure chatter/noise -> ignored with 0 visual tokens & 0 mouse/keyboard actions.
   - Mixed chatter + embedded task -> strips noise, resolves pronouns ("those two repos",
     "刚才那俩数字") against the Session Blackboard, and emits a clean self-contained task.
   - Explicit memory reset ("清空记忆" / "clear memory") -> clears Blackboard locally at $0.
2. SessionBlackboard (compact O(1) cross-task working memory):
   Persists ONLY verified structured facts (notes, apps, URLs, compact summaries) across
   consecutive user turns within a sliding TTL — never raw screenshots or noisy chatter.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import time
from typing import Any, Sequence

from ..providers.base import Message, Provider


DEFAULT_BLACKBOARD_PATH = Path.home() / ".config" / "freefall" / "blackboard.json"
DEFAULT_BLACKBOARD_TTL_S = 1800.0  # 30 minutes sliding window

_CLEAR_MEMORY_RE = re.compile(
    r"^\s*(清空记忆|清空上下文|清除记忆|重置记忆|忘记前面|重新开始对话|clear\s+(memory|context|blackboard)|reset\s+(memory|context|blackboard)|forget\s+everything)\s*[。.!！?？]*\s*$",
    re.I,
)
_FOLLOWUP_REF_RE = re.compile(
    r"(刚才|刚刚|前面|上面|上次|继续|接着|那俩|那两个|那些|那个数|再把|\bprevious\b|\bearlier\b|\babove\b|\bthose\b|\bthat\s+(?:cost|number|repo|result|note)\b|\bresume\b|\bcontinue\b)",
    re.I,
)
_STRICT_CROSS_TURN_RE = re.compile(
    r"(刚才|刚刚|上次|之前|接着刚才|继续刚才|\bprevious\b|\bearlier\b|\bresume\b|\bcontinue\b)",
    re.I,
)
_TEACH_CUE_RE = re.compile(
    r"(记住|以后|下次|学一下|教给你|不要直接|千万别|\bremember\b|\bfrom now on\b|\bnext time\b|\bnever\s+(?:send|click|delete)\b)",
    re.I,
)
_CHATTER_CUE_RE = re.compile(
    r"(哎呀|哈哈|嘿嘿|顺便|对了|好累|好困|无聊|聊个天|吐槽|天气|吃什么|午饭|晚饭|\bby the way\b|\bbtw\b|\bhaha\b|\blol\b|\banyway\b)",
    re.I,
)
_EXPLICIT_URL_RE = re.compile(r"(https?://|github\.com/|[a-z0-9\-]+\.(?:com|ai|org|io)/)", re.I)
_STRUCTURED_TASK_RE = re.compile(
    r"(https?://|github\.com/|[a-z0-9\-]+\.(?:com|ai|org|io)/|(?:^|\s)[1-9][)\.、]\s*|第一步|第二步)",
    re.I,
)
_URL_RE = re.compile(r"^(?:https?://)?[a-z0-9][a-z0-9\-]*(?:\.[a-z0-9\-]+)*\.[a-z]{2,12}(?:/|\?|$)", re.I)

_INTENT_GATE_SYSTEM = """You are the Conversational JEPA Noise Gate for a macOS desktop agent.
Your job is to classify each user utterance into:
- `"noise"`: ambient chatter / small talk / no computer action requested
- `"teach"`: the user is teaching or correcting a reusable rule/experience for future tasks (e.g. "记住：在WPS里...", "下次在微信不要直接发送...", "Remember: in Notion press cmd+k...")
- `"task"`: an actionable desktop request to execute now

Reply with STRICT JSON ONLY (no markdown prose outside JSON):
{
  "kind": "noise" | "teach" | "task",
  "clean_task": "noise-stripped, self-contained executable task (empty string if kind is noise or teach)",
  "stripped_noise": "short summary of ignored chatter/noise (empty string if none)",
  "teach_app": "only when kind is teach: target app name (e.g. wpsoffice, wechat, dingtalk, google chrome, notion) or 'general' for cross-app habits",
  "teach_rule": "only when kind is teach: concise state-conditioned reusable rule (WHEN <state> -> DO <action>; ONCE <target state> -> proceed/stop)"
}

Rules:
1. NOISE FILTERING: Pure small talk, ambient conversation, thinking aloud, or acknowledgements ("好的/谢谢/哈哈/ok/cool") -> `"kind": "noise"`, `"clean_task": ""`.
2. ONLINE TEACHING (`kind: "teach"`): If the user is NOT asking you to run an action right now, and instead is teaching/correcting a habit or app rule for the future ("记住...", "以后...", "下次在...的时候要...", "学一下...", "Remember: ...", "From now on..."), output `"kind": "teach"` with `"teach_app"` and a crisp state-conditioned `"teach_rule"`.
3. MIXED CHATTER + TASK: If a real computer request is buried inside noisy chatter, output `"kind": "task"`, strip ALL irrelevant chatter, and keep ONLY the real executable goal in `"clean_task"`.
4. CONTEXT & PRONOUN RESOLUTION: If the user refers to earlier results ("刚才那俩", "前面查到的数", "those two repos"), substitute exact verified values/names/URLs from SESSION BLACKBOARD into `"clean_task"`.
5. STRICT PRESERVATION: NEVER drop, alter, or paraphrase away any explicit URL, repo name, number, app name, calculation requirement, or requested output language from the actionable part of a task.
"""


@dataclass
class IntentResult:
    kind: str  # "task" | "noise" | "clear" | "teach"
    clean_task: str
    stripped_noise: str = ""
    teach_app: str = ""
    teach_rule: str = ""
    in_tokens: int = 0
    out_tokens: int = 0


@dataclass
class SessionBlackboard:
    """Compact cross-task working memory storing verified facts only (zero raw chatter/screenshots)."""

    path: Path | None = DEFAULT_BLACKBOARD_PATH
    ttl_s: float = DEFAULT_BLACKBOARD_TTL_S
    facts: list[str] = field(default_factory=list)
    recent_apps: list[str] = field(default_factory=list)
    recent_urls: list[str] = field(default_factory=list)
    recent_tasks: list[dict[str, str]] = field(default_factory=list)
    updated_at: float = 0.0

    def __post_init__(self) -> None:
        if self.path is not None:
            self.load()

    @staticmethod
    def is_clear_command(text: str) -> bool:
        return bool(_CLEAR_MEMORY_RE.match((text or "").strip()))

    def load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(data, dict):
            return
        updated = float(data.get("updated_at") or 0.0)
        if updated > 0 and self.ttl_s > 0 and (time.time() - updated) > self.ttl_s:
            # Stale session from long ago — start clean automatically.
            self.facts.clear()
            self.recent_apps.clear()
            self.recent_urls.clear()
            self.recent_tasks.clear()
            self.updated_at = 0.0
            return
        self.updated_at = updated
        self.facts = [str(x)[:180] for x in (data.get("facts") or ())[-25:] if str(x).strip()]
        self.recent_apps = [str(x)[:60] for x in (data.get("recent_apps") or ())[-6:] if str(x).strip()]
        self.recent_urls = [str(x)[:200] for x in (data.get("recent_urls") or ())[-8:] if str(x).strip()]
        raw_tasks = data.get("recent_tasks") or ()
        self.recent_tasks = [
            {"goal": str(t.get("goal", ""))[:300], "summary": str(t.get("summary", ""))[:220]}
            for t in raw_tasks[-5:]
            if isinstance(t, dict)
        ]

    def save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "updated_at": round(self.updated_at or time.time(), 2),
                "facts": self.facts[-25:],
                "recent_apps": self.recent_apps[-6:],
                "recent_urls": self.recent_urls[-8:],
                "recent_tasks": self.recent_tasks[-5:],
            }
            self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def clear(self) -> None:
        self.facts.clear()
        self.recent_apps.clear()
        self.recent_urls.clear()
        self.recent_tasks.clear()
        self.updated_at = 0.0
        if self.path is not None:
            try:
                if self.path.exists():
                    self.path.unlink()
            except Exception:
                pass

    def record_outcome(
        self,
        *,
        goal: str,
        summary: str = "",
        notes: Sequence[str] = (),
        apps: Sequence[str] = (),
        typed_entries: Sequence[str] = (),
    ) -> None:
        """Persist verified facts from a completed task onto the shared blackboard."""
        if self.path is not None:
            self.load()
        for n in notes:
            clean = str(n).strip()
            if not clean or len(clean) > 220:
                continue
            if clean.startswith("instant:") or clean.startswith("Completed "):
                continue
            if clean in self.facts:
                self.facts.remove(clean)
            self.facts.append(clean)
        self.facts = self.facts[-25:]

        for app in apps:
            a = str(app).strip()
            if not a:
                continue
            if a in self.recent_apps:
                self.recent_apps.remove(a)
            self.recent_apps.append(a)
        self.recent_apps = self.recent_apps[-6:]

        for entry in typed_entries:
            u = str(entry).strip()
            if u and _URL_RE.match(u):
                if u in self.recent_urls:
                    self.recent_urls.remove(u)
                self.recent_urls.append(u)
        self.recent_urls = self.recent_urls[-8:]

        g = (goal or "").strip()[:300]
        s = (summary or "").strip()[:220]
        if g:
            self.recent_tasks.append({"goal": g, "summary": s})
            self.recent_tasks = self.recent_tasks[-5:]
        self.updated_at = time.time()
        self.save()

    def has_context(self) -> bool:
        if self.path is not None:
            self.load()
        return bool(self.facts or self.recent_tasks or self.recent_urls)

    @staticmethod
    def _extract_topic_tokens(text: str) -> set[str]:
        low = (text or "").lower()
        tokens = set(re.findall(r"[a-z0-9][a-z0-9._\-]{2,}", low))
        # Ignore generic browser/OS stop words so unrelated Chrome/Notes tasks don't bleed facts into each other.
        stop = {
            "http", "https", "www", "com", "org", "google", "chrome", "notes", "apple",
            "open", "click", "type", "press", "return", "calculator", "safari", "tab", "new",
        }
        return {t for t in tokens if t not in stop}

    def render(self, *, max_facts: int = 15, current_task: str = "") -> str:
        if self.path is not None:
            self.load()
        if not (self.facts or self.recent_tasks or self.recent_urls):
            return ""
        # Prevent cross-task hallucination (e.g. old GitHub star counts bleeding into a fresh YouTube task):
        # when `current_task` is provided and is NOT a follow-up reference, keep only facts that overlap its topic.
        facts_to_show = list(self.facts[-max_facts:])
        urls_to_show = list(self.recent_urls[-5:])
        show_last_task = True
        if current_task and (
            not _FOLLOWUP_REF_RE.search(current_task)
            or ConversationalIntentGate.is_self_contained_clean_task(current_task)
        ):
            task_toks = self._extract_topic_tokens(current_task)
            if task_toks:
                facts_to_show = [
                    f for f in facts_to_show
                    if (self._extract_topic_tokens(f) & task_toks)
                ]
                urls_to_show = [
                    u for u in urls_to_show
                    if (self._extract_topic_tokens(u) & task_toks)
                ]
                if self.recent_tasks:
                    last_goal = self.recent_tasks[-1].get("goal", "")
                    show_last_task = bool(self._extract_topic_tokens(last_goal) & task_toks)
        if not (facts_to_show or urls_to_show or (show_last_task and self.recent_tasks)):
            return ""
        lines = [
            "SESSION BLACKBOARD (verified facts from earlier turns in this session — reuse ONLY if directly relevant to current task; NEVER copy unrelated prior facts):"
        ]
        if facts_to_show:
            lines.append("- Verified facts: " + " | ".join(facts_to_show))
        if self.recent_apps:
            lines.append("- Recent apps: " + ", ".join(self.recent_apps[-5:]))
        if urls_to_show:
            lines.append("- Recent URLs: " + " | ".join(urls_to_show))
        if show_last_task and self.recent_tasks:
            last = self.recent_tasks[-1]
            if last.get("goal"):
                lines.append(f"- Last completed task: {last['goal']} -> {last.get('summary') or 'done'}")
        return "\n".join(lines)


def parse_intent_json(raw_text: str, *, fallback_task: str) -> IntentResult:
    """Parse strict JSON from ConversationalIntentGate; fail-open to raw task on malformed output."""
    if not raw_text:
        return IntentResult("task", fallback_task)
    start = raw_text.find("{")
    end = raw_text.rfind("}")
    if start < 0 or end <= start:
        return IntentResult("task", fallback_task)
    try:
        data: Any = json.loads(raw_text[start : end + 1])
    except Exception:
        return IntentResult("task", fallback_task)
    if not isinstance(data, dict):
        return IntentResult("task", fallback_task)
    kind = str(data.get("kind", "task")).strip().lower()
    stripped = str(data.get("stripped_noise", "")).strip()[:160]
    if kind == "noise":
        return IntentResult("noise", "", stripped_noise=stripped)
    if kind == "teach":
        t_app = str(data.get("teach_app", "")).strip()[:60] or "general"
        t_rule = str(data.get("teach_rule", "")).strip()[:180]
        if t_rule:
            return IntentResult("teach", "", stripped_noise=stripped, teach_app=t_app, teach_rule=t_rule)
    clean = str(data.get("clean_task", "")).strip()
    if not clean:
        clean = fallback_task
    return IntentResult("task", clean, stripped_noise=stripped)


class ConversationalIntentGate:
    """Tier 0 / Tier 0.5 text-only noise filter and cross-turn reference resolver."""

    @staticmethod
    def is_self_contained_clean_task(text: str) -> bool:
        """Fast-pass structured, self-contained tasks at $0 without LLM rewriting or chatter overhead."""
        raw = (text or "").strip()
        if len(raw) < 16:
            return False
        if SessionBlackboard.is_clear_command(raw):
            return False
        if _TEACH_CUE_RE.search(raw) or _CHATTER_CUE_RE.search(raw):
            return False
        # Multi-step prompts with explicit URLs often use intra-sentence connectors ("再把", "上面", "那些");
        # only send them to INTENT-GATE when an unmistakable cross-turn cue ("刚才/上次/previous") is present.
        if _EXPLICIT_URL_RE.search(raw):
            return not bool(_STRICT_CROSS_TURN_RE.search(raw))
        if _FOLLOWUP_REF_RE.search(raw):
            return False
        return bool(_STRUCTURED_TASK_RE.search(raw))

    @classmethod
    async def analyze(
        cls,
        utterance: str,
        provider: Provider,
        blackboard: SessionBlackboard,
        *,
        frontmost_app: str = "",
    ) -> IntentResult:
        raw = (utterance or "").strip()
        if not raw:
            return IntentResult("noise", "", stripped_noise="empty input")
        if SessionBlackboard.is_clear_command(raw):
            return IntentResult("clear", "", stripped_noise="explicit memory clear")
        if cls.is_self_contained_clean_task(raw):
            return IntentResult("task", raw)

        bb_text = blackboard.render(current_task=raw)
        user_parts = [f"Raw user utterance:\n{raw}"]
        if frontmost_app:
            user_parts.append(f"Current frontmost app: {frontmost_app}")
        if bb_text:
            user_parts.append(bb_text)
        user_parts.append("Classify and extract the clean task JSON now.")
        messages = [
            Message("system", _INTENT_GATE_SYSTEM),
            Message("user", "\n\n".join(user_parts)),
        ]
        chunks: list[str] = []
        try:
            async for chunk in provider.stream(messages, images=(), max_tokens=1200):
                chunks.append(chunk)
        except Exception:
            return IntentResult("task", raw)
        res = parse_intent_json("".join(chunks), fallback_task=raw)
        pt = getattr(provider, "timing", None)
        res.in_tokens = int(getattr(pt, "input_tokens", 0) or 0)
        res.out_tokens = int(getattr(pt, "output_tokens", 0) or 0)
        return res
