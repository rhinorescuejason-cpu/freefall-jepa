"""Goal-Conditioned Backward Planning + JEPA Visual Settle & Surprise Harness.

Decouples global path planning from frame-by-frame GUI execution:
1. Turn-0 Backward Goal Compiler (text-only, zero image tokens):
   Works backward from the user's terminal end-state to produce a minimal milestone
   DAG, per-step risk checkpoints, and strictly whitelisted safe bootstrap navigation.
2. JEPA Patch-Grid Visual Settle & Surprise Gate (~2ms/frame on CPU, $0):
   - Waits locally for web pages to paint & settle after URL navigation so the VLM
     never wastes a 3,000-token turn just emitting `wait 2000`.
   - Measures 8x12 patch-grid delta to flag unexpected full-screen jumps/popups
     (JEPA_SURPRISE) vs expected localized edits vs dead-zone zero-effect clicks.
3. Milestone State Machine + Optional Tiered Fast/Primary Escalation:
   Keeps the planner locked onto the optimal path and escalates from a cheap fast
   model to the primary reasoning model whenever a high-risk milestone or JEPA
   surprise occurs.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from io import BytesIO
import json
import re
from typing import Any, Sequence

from PIL import Image

from ..commands import Command, parse_line
from ..providers.base import Message, Provider
from .experience import ExperiencePlaybook


_MULTI_STEP_RE = re.compile(
    r"(第一步|第二步|第三步|然后|接着|最后|并且|再打开|再新开|接力|\bfirst\b|\bsecond\b|\bthird\b|\bthen\b|\bafter\b|\bfinally\b|->|→)",
    re.I,
)
_SAFE_BROWSER_RE = re.compile(r"^(google\s+chrome|chrome|safari|microsoft\s+edge|edge|firefox|arc|brave|谷歌浏览器|浏览器)$", re.I)
_SAFE_URL_RE = re.compile(r"^https?://[^\s\"'<>]{4,240}$", re.I)

_PLANNER_SYSTEM = """You are a Goal-Conditioned Backward Planner for a macOS desktop agent.
Given a user task, work BACKWARD from the terminal END STATE to output the single shortest optimal milestone plan (2 to 18 milestones depending on task breadth) and explicit risk checkpoints.

Reply with STRICT JSON ONLY (no markdown prose outside JSON):
{
  "end_state": "concise description of final verified state",
  "bootstrap_actions": ["optional safe initial Chrome URL commands ONLY"],
  "milestones": [
    {
      "id": 1,
      "app": "Google Chrome",
      "goal": "exact concrete objective for this step",
      "risk": "specific trap to avoid on this step",
      "tier": "fast"
    }
  ]
}

Rules:
- Keep milestones minimal and non-redundant (2-18 total; for large multi-site/multi-item tasks, create one milestone per distinct page/item/app so nothing is skipped).
- `bootstrap_actions`: ONLY include if Milestone 1 opens a known explicit URL in Chrome/browser. Allowed lines ONLY:
  open "Google Chrome", press cmd+t, type "https://...", press return. Never include clicks, deletes, or non-URL typing!
- CRITICAL ORDERING: If a task asks to read default values on a webpage/calculator BEFORE changing an input, explicitly write in that milestone's `goal` and `risk`: "READ & NOTE default values FIRST before clicking/editing any input; then replace the value using click -> cmd+a -> backspace -> type -> tab".
- Compute tier allocation (CRITICAL — match capability & thinking budget to step difficulty):
  * Use `"tier": "fast"` ONLY for deterministic, low-ambiguity routine steps: reading a visible number/star count from a direct known URL (e.g. GitHub repo, static page), editing 1 simple known form field, typing arithmetic into Calculator, or writing already-noted facts into Notes.
  * Use `"tier": "primary"` for standard interactive web UI steps: opening a site, typing a search query, clicking a clear filter button, or basic single-step navigation.
  * Use `"tier": "heavy"` for visually dense, ambiguous, or multi-constraint decision steps: picking top items from noisy feeds while skipping ads/Shorts, verifying multi-item state (Like/Subscribe/Comment loops across multiple videos), or resolving tricky layouts!
"""

_REPLANNER_SYSTEM = """You are a Closed-Loop Dynamic Re-Planner (MPC) for a macOS desktop agent.
An unexpected obstacle interrupted the previous optimal plan (e.g., modal popup, cookie overlay, CAPTCHA/human verification, login wall, page load error, or blocked/unresponsive UI).
Look at the LIVE SCREENSHOT, compare COMPLETED PROGRESS against the ORIGINAL END STATE, consult the Obstacle Experience Playbook, and compute the new optimal remaining plan — CANCELING the obsolete plan without redoing already-completed steps.

Reply with STRICT JSON ONLY (no markdown prose outside JSON):
{
  "diagnosis": "concise description of the obstacle visible on screen",
  "action_mode": "replan" | "ask_user",
  "obstacle_category": "popup_overlay | captcha_auth_gate | load_or_network_error | blocked_or_wrong_focus | other",
  "user_message": "only when action_mode is ask_user: clear concise message in the user's language stating what is already completed and what manual step is needed before resuming",
  "recovery_lesson": "optional 1-sentence generalizable obstacle recovery tip (no PII)",
  "revised_task": "REQUIRED when action_mode is replan: rewrite the top-level task cleanly for the executor, REMOVING any failed/redirected URL or obsolete step and stating ONLY the new obstacle-recovery + remaining steps in the user's language",
  "end_state": "original end state",
  "milestones": [
    {
      "id": 1,
      "app": "Google Chrome",
      "goal": "Step 1: clear obstacle or take alternate route; followed by ONLY remaining uncompleted steps",
      "risk": "specific trap to avoid",
      "tier": "fast"
    }
  ]
}

Critical Rules:
1. HUMAN-IN-THE-LOOP SAFETY: If the screen shows a CAPTCHA, 'verify you are human', Cloudflare/Turnstile/reCAPTCHA challenge, login/password prompt, 2FA code, or payment confirmation, you MUST set `"action_mode": "ask_user"` and `"milestones": []`. NEVER plan clicks or scripts to solve/bypass CAPTCHAs or auth gates.
2. PROGRESS-AWARE GAP PLANNING: When `"action_mode": "replan"`, include ONLY the obstacle-clearing step (if needed) plus the REMAINING uncompleted milestones needed to close the gap to `end_state`. NEVER repeat already-completed milestones whose facts are already saved in Notes or Session Blackboard!
3. COMPUTE TIERING: Mark obstacle-clearing or dense feed selection as `"tier": "heavy"`, standard interactive web steps as `"tier": "primary"`, and routine final write-up/note steps as `"tier": "fast"`.
4. NO RETRYING REDIRECTED URLS: If a URL is listed under "URLs already tried >=2 times", that route is retired or redirecting. NEVER plan to open or type that URL again!
5. HUMAN-LIKE FLEXIBILITY (STRATEGY DIVERSITY): NEVER repeat a strategy listed under "Failed strategies from earlier stages"! Stay focused on the user's ULTIMATE GOAL rather than a missing button/link. Immediately pivot to a DIFFERENT UI element/approach on screen (for example, if URL failed and sidebar menu had no matching button -> use the page's Search box + Filters/Sort, or pick the highest-ranked visible items directly).
6. REVISED TOP-LEVEL TASK: Always write `"revised_task"` so the executor's Line-1 `Task:` no longer commands any failed URL, missing button, or failed strategy!
"""


@dataclass
class Milestone:
    id: int
    app: str
    goal: str
    risk: str = ""
    tier: str = "primary"  # "fast" | "primary" | "heavy"
    done: bool = False


@dataclass
class GoalPlan:
    end_state: str
    milestones: list[Milestone] = field(default_factory=list)
    bootstrap_actions: list[str] = field(default_factory=list)
    active_idx: int = 0
    compile_in_tokens: int = 0
    compile_out_tokens: int = 0

    def active(self) -> Milestone | None:
        if 0 <= self.active_idx < len(self.milestones):
            return self.milestones[self.active_idx]
        return None


@dataclass
class JepaObservation:
    status: str  # "expected" | "surprise" | "zero_effect"
    global_delta: float
    changed_patch_ratio: float
    max_patch_delta: float
    note: str = ""


@dataclass
class ReplanDecision:
    action_mode: str  # "replan" | "ask_user"
    diagnosis: str
    plan: GoalPlan | None = None
    revised_task: str = ""
    user_message: str = ""
    obstacle_category: str = ""
    recovery_lesson: str = ""
    in_tokens: int = 0
    out_tokens: int = 0


def is_complex_task(task: str) -> bool:
    t = (task or "").strip()
    if len(t) < 10:
        return False
    if _MULTI_STEP_RE.search(t):
        return True
    # Two or more URLs / domains also imply a multi-step workflow.
    domains = re.findall(r"\b[a-z0-9\-]+\.(?:com|org|io|ai|dev|net|cn)\b", t, re.I)
    return len(domains) >= 2


def sanitize_bootstrap_actions(lines: Sequence[str], *, task: str = "") -> list[str]:
    """Strictly whitelist safe initial browser-navigation commands only."""
    safe: list[str] = []
    if not lines:
        return safe
    task_low = (task or "").lower()
    for raw in lines[:6]:
        if not isinstance(raw, str):
            continue
        parsed = parse_line(raw.strip())
        if not isinstance(parsed, Command):
            continue
        v = parsed.verb
        if v == "open":
            app = str(parsed.args.get("text", "")).strip()
            if _SAFE_BROWSER_RE.match(app):
                safe.append(f'open "{app}"')
        elif v == "press":
            keys = {str(k).lower() for k in (parsed.args.get("keys") or ())}
            if keys in ({"cmd", "t"}, {"ctrl", "t"}, {"return"}):
                safe.append(parsed.raw)
        elif v == "type":
            txt = str(parsed.args.get("text", "")).strip()
            if _SAFE_URL_RE.match(txt):
                # Ensure the URL host appears in the user's task (prevents hallucinated URLs).
                host = re.sub(r"^https?://", "", txt, flags=re.I).split("/", 1)[0].lower().removeprefix("www.")
                if not task_low or host in task_low:
                    safe.append(f'type "{txt}"')
        elif v == "wait":
            ms = int(parsed.args.get("ms", 0))
            if 0 < ms <= 3000:
                safe.append(f"wait {ms}")
    # Require a complete navigation sequence (at least url + return) to be useful.
    has_url = any(line.startswith('type "http') for line in safe)
    has_ret = any(line == "press return" for line in safe)
    if not (has_url and has_ret):
        return []
    # Guarantee a fresh tab (`press cmd+t`) before typing a URL so bootstrap never types into unfocused space.
    url_idx = next(i for i, line in enumerate(safe) if line.startswith('type "http'))
    has_new_tab_before_url = any(
        line in ("press cmd+t", "press ctrl+t") for line in safe[:url_idx]
    )
    if not has_new_tab_before_url:
        safe.insert(url_idx, "press cmd+t")
    return safe[:5]


def parse_plan_json(raw_text: str, *, task: str = "") -> GoalPlan | None:
    """Extract and validate a GoalPlan from raw LLM output."""
    if not raw_text:
        return None
    start = raw_text.find("{")
    end = raw_text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw_text[start : end + 1])
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    raw_ms = data.get("milestones")
    if not isinstance(raw_ms, list) or not raw_ms:
        return None
    milestones: list[Milestone] = []
    for idx, item in enumerate(raw_ms[:20], 1):
        if not isinstance(item, dict):
            continue
        goal = str(item.get("goal", "")).strip()
        if not goal:
            continue
        app = str(item.get("app", "")).strip() or "Desktop"
        risk = str(item.get("risk", "")).strip()
        tier = str(item.get("tier", "primary")).strip().lower()
        if tier not in ("fast", "primary", "heavy"):
            tier = "primary"
        milestones.append(Milestone(id=idx, app=app, goal=goal[:160], risk=risk[:160], tier=tier))
    if not milestones:
        return None
    end_state = str(data.get("end_state", "")).strip()[:180] or task[:160]
    raw_boot = data.get("bootstrap_actions") if isinstance(data.get("bootstrap_actions"), list) else []
    boot = sanitize_bootstrap_actions(raw_boot, task=task)
    return GoalPlan(end_state=end_state, milestones=milestones, bootstrap_actions=boot)


def parse_replan_json(raw_text: str, *, task: str = "", default_end_state: str = "") -> ReplanDecision | None:
    """Parse strict JSON from Closed-Loop Dynamic Re-Planner."""
    if not raw_text:
        return None
    start = raw_text.find("{")
    end = raw_text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw_text[start : end + 1])
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    mode = str(data.get("action_mode", "replan")).strip().lower()
    if mode not in ("replan", "ask_user"):
        mode = "replan"
    diagnosis = str(data.get("diagnosis", "")).strip()[:200] or "unexpected obstacle"
    category = str(data.get("obstacle_category", "")).strip()[:48]
    user_msg = str(data.get("user_message", "")).strip()[:320]
    lesson = str(data.get("recovery_lesson", "")).strip()[:180]
    revised_task = str(data.get("revised_task", "")).strip()[:600]
    if mode == "ask_user":
        if not user_msg:
            user_msg = f"遇到需要人工处理的障碍（{diagnosis}），当前已完成进度已保存到会话黑板，请处理完后告诉我继续。"
        return ReplanDecision(
            action_mode="ask_user",
            diagnosis=diagnosis,
            plan=None,
            revised_task="",
            user_message=user_msg,
            obstacle_category=category,
            recovery_lesson=lesson,
        )
    raw_ms = data.get("milestones")
    if not isinstance(raw_ms, list) or not raw_ms:
        return None
    milestones: list[Milestone] = []
    for idx, item in enumerate(raw_ms[:20], 1):
        if not isinstance(item, dict):
            continue
        goal = str(item.get("goal", "")).strip()
        if not goal:
            continue
        app = str(item.get("app", "")).strip() or "Desktop"
        risk = str(item.get("risk", "")).strip()
        tier = str(item.get("tier", "fast")).strip().lower()
        if tier not in ("fast", "primary", "heavy"):
            tier = "fast"
        milestones.append(Milestone(id=idx, app=app, goal=goal[:160], risk=risk[:160], tier=tier))
    if not milestones:
        return None
    end_state = str(data.get("end_state", "")).strip()[:180] or default_end_state or task[:160]
    if not revised_task:
        # Synthesize a clean revised top-level task so any failed/redirected URL never stays on Line 1.
        steps_str = "; ".join(f"{m.id}. [{m.app}] {m.goal}" for m in milestones)
        revised_task = f"RE-PLANNED TASK (old route canceled due to: {diagnosis}): {steps_str}. End state: {end_state}"
    new_plan = GoalPlan(end_state=end_state, milestones=milestones, bootstrap_actions=[])
    return ReplanDecision(
        action_mode="replan",
        diagnosis=diagnosis,
        plan=new_plan,
        revised_task=revised_task,
        user_message="",
        obstacle_category=category,
        recovery_lesson=lesson,
    )


class JepaVisualGate:
    """Lightweight (~2ms) CPU patch-grid visual gate inspired by JEPA prediction error."""

    GRID_W = 12
    GRID_H = 8

    @classmethod
    def _patch_luma(cls, jpeg: bytes) -> bytes | None:
        if not jpeg:
            return None
        try:
            with Image.open(BytesIO(jpeg)) as im:
                return im.convert("L").resize((cls.GRID_W, cls.GRID_H)).tobytes()
        except Exception:
            return None

    @classmethod
    def non_blank_ratio(cls, jpeg: bytes) -> float:
        """Fraction of patches that are not near-pure white (>246) or near-pure black (<8)."""
        grid = cls._patch_luma(jpeg)
        if not grid:
            return 1.0
        content = sum(1 for v in grid if 8 <= v <= 246)
        return content / len(grid)

    @classmethod
    def patch_diff(cls, prev_jpeg: bytes, curr_jpeg: bytes) -> tuple[float, float, float] | None:
        """Return (global_delta, changed_patch_ratio, max_patch_delta) on an 8x12 patch grid."""
        a = cls._patch_luma(prev_jpeg)
        b = cls._patch_luma(curr_jpeg)
        if not a or not b or len(a) != len(b):
            return None
        diffs = [abs(x - y) / 255.0 for x, y in zip(a, b)]
        global_d = sum(diffs) / len(diffs)
        changed = sum(1 for d in diffs if d >= 0.035) / len(diffs)
        max_d = max(diffs)
        return global_d, changed, max_d

    @classmethod
    def analyze_transition(
        cls,
        prev_jpeg: bytes | None,
        curr_jpeg: bytes | None,
        *,
        expected_scope: str = "local",  # "local" (click/type) | "global" (open/url/scroll)
    ) -> JepaObservation:
        if not prev_jpeg or not curr_jpeg:
            return JepaObservation("expected", 0.0, 0.0, 0.0)
        stats = cls.patch_diff(prev_jpeg, curr_jpeg)
        if stats is None:
            return JepaObservation("expected", 0.0, 0.0, 0.0)
        g, ratio, mx = stats
        if expected_scope == "local":
            if g < 0.005 and mx < 0.03:
                return JepaObservation(
                    "zero_effect",
                    round(g, 4),
                    round(ratio, 3),
                    round(mx, 4),
                    "JEPA gate: near-zero patch delta after local edit/click; target may have missed or lacked focus.",
                )
            if ratio >= 0.65 and g >= 0.08:
                return JepaObservation(
                    "surprise",
                    round(g, 4),
                    round(ratio, 3),
                    round(mx, 4),
                    f"JEPA surprise: unexpected large screen shift ({int(ratio * 100)}% patches changed) after local action; re-verify active window/popup before continuing.",
                )
        return JepaObservation("expected", round(g, 4), round(ratio, 3), round(mx, 4))

    @classmethod
    async def wait_visual_settle(
        cls,
        ring: Any,
        pre_jpeg: bytes | None,
        *,
        min_wait_s: float = 1.4,
        max_wait_s: float = 3.2,
        poll_s: float = 0.2,
        min_content_bytes: int = 0,
    ) -> float:
        """Locally wait until a newly navigated page paints and settles, eliminating `wait 2000` VLM turns."""
        t0 = asyncio.get_running_loop().time()
        last_jpeg = pre_jpeg
        left_pre = False
        quiet_ticks = 0
        while True:
            elapsed = asyncio.get_running_loop().time() - t0
            if elapsed >= max_wait_s:
                return elapsed
            await asyncio.sleep(poll_s)
            frame = ring.newest()
            if frame is None or not frame.jpeg:
                continue
            curr = frame.jpeg
            rich_enough = (min_content_bytes <= 0) or (len(curr) >= min_content_bytes) or (elapsed >= max_wait_s - 0.6)
            if pre_jpeg and not left_pre:
                stats = cls.patch_diff(pre_jpeg, curr)
                if stats and stats[0] >= 0.035 and cls.non_blank_ratio(curr) >= 0.16 and rich_enough:
                    left_pre = True
                    quiet_ticks = 0
                    last_jpeg = curr
                    continue
            elapsed = asyncio.get_running_loop().time() - t0
            if elapsed >= min_wait_s and last_jpeg:
                step_stats = cls.patch_diff(last_jpeg, curr)
                non_blank = cls.non_blank_ratio(curr) >= 0.16
                # Guard against settling early on a Chrome New Tab / loading skeleton (<min_content_bytes).
                if step_stats and step_stats[0] < 0.012 and non_blank and rich_enough and (left_pre or elapsed >= min_wait_s + 0.8):
                    quiet_ticks += 1
                    if quiet_ticks >= 2:
                        return elapsed
                else:
                    quiet_ticks = 0
            last_jpeg = curr


class GoalHarness:
    """Orchestrates backward goal planning, milestone tracking, JEPA gating, and tiered escalation."""

    def __init__(self, experience: ExperiencePlaybook | None = None) -> None:
        self.experience = experience if experience is not None else ExperiencePlaybook()
        self.plan: GoalPlan | None = None
        self.last_jepa: JepaObservation | None = None
        self.bootstrap_ran: bool = False
        self.surprise_escalations: int = 0
        self._seen_non_boot_tab: bool = False
        self._force_primary_next: str | None = None
        self._force_heavy_next: str | None = None
        self.primary_in_tokens: int = 0
        self.primary_out_tokens: int = 0
        self.fast_in_tokens: int = 0
        self.fast_out_tokens: int = 0
        self.heavy_in_tokens: int = 0
        self.heavy_out_tokens: int = 0
        self.fast_turns: int = 0
        self.primary_turns: int = 0
        self.heavy_turns: int = 0
        self.turns_on_active_milestone: int = 0
        self.plan_stage: int = 1
        self.replan_count: int = 0
        self.max_replans: int = 3
        self._last_replan_turn: int = -10
        self._replan_trigger_reason: str | None = None
        self.last_replan_diagnosis: str = ""
        self.failed_strategies: list[str] = []
        self._pending_obstacle_lessons: list[tuple[str, str]] = []
        self._visited_nav_urls: set[str] = set()

    def reset(self) -> None:
        self.plan = None
        self.last_jepa = None
        self.bootstrap_ran = False
        self.surprise_escalations = 0
        self._seen_non_boot_tab = False
        self._force_primary_next = None
        self._force_heavy_next = None
        self.primary_in_tokens = 0
        self.primary_out_tokens = 0
        self.fast_in_tokens = 0
        self.fast_out_tokens = 0
        self.heavy_in_tokens = 0
        self.heavy_out_tokens = 0
        self.fast_turns = 0
        self.primary_turns = 0
        self.heavy_turns = 0
        self.turns_on_active_milestone = 0
        self.plan_stage = 1
        self.replan_count = 0
        self._last_replan_turn = -10
        self._replan_trigger_reason = None
        self.last_replan_diagnosis = ""
        self.failed_strategies.clear()
        self._pending_obstacle_lessons.clear()
        self._visited_nav_urls.clear()

    def escalate_next_turn(self, reason: str) -> None:
        self._force_primary_next = reason
        cur = self.plan.active() if self.plan else None
        if cur is None or cur.tier in ("primary", "heavy") or any(
            k in reason for k in ("loop", "scroll", "url", "replan", "premature", "stall", "zero_effect", "surprise")
        ):
            self._force_heavy_next = reason
        self.surprise_escalations += 1

    def escalate_heavy(self, reason: str) -> None:
        self._force_primary_next = reason
        self._force_heavy_next = reason
        self.surprise_escalations += 1

    def record_visual_progress(self, global_delta: float, changed_patch_ratio: float) -> bool:
        """Credit genuine in-app page transitions (e.g., clicking a video in Chrome) so the spin fuse doesn't misfire."""
        if global_delta >= 0.12 and changed_patch_ratio >= 0.40:
            self.turns_on_active_milestone = min(self.turns_on_active_milestone, 1)
            return True
        return False

    def request_replan(self, reason: str) -> None:
        """Signal an unexpected obstacle/guard failure so the closed-loop MPC replanner cancels & recomputes."""
        self._replan_trigger_reason = reason
        self.escalate_next_turn(reason)

    def should_replan(self, *, turn: int, stall_turns: int) -> str | None:
        """Return anomaly trigger reason if closed-loop re-planning should cancel & recompute the plan."""
        if self.plan is None or self.replan_count >= self.max_replans:
            return None
        if turn - self._last_replan_turn < 2:
            return None
        if self._replan_trigger_reason is not None:
            return self._replan_trigger_reason
        if self.last_jepa is not None and self.last_jepa.status == "surprise":
            return "jepa_surprise"
        if stall_turns >= 3:
            return f"visual_stall_{stall_turns}"
        if self.turns_on_active_milestone >= 6:
            return f"milestone_spin_{self.turns_on_active_milestone}"
        return None

    async def replan(
        self,
        task: str,
        provider: Provider,
        frame: Any,
        *,
        turn: int,
        reason: str,
        notes: Sequence[str] = (),
        blackboard_ctx: str = "",
        current_app: str = "",
        failed_urls: Sequence[str] = (),
        is_heavy: bool = False,
    ) -> ReplanDecision | None:
        """Cancel the obsolete remaining plan and compute a fresh optimal plan from live screen + goal gap."""
        if self.plan is None:
            return None
        completed = [f"M{m.id} ({m.app}): {m.goal}" for m in self.plan.milestones if m.done]
        remaining = [f"M{m.id} ({m.app}): {m.goal}" for m in self.plan.milestones if not m.done]
        # Record the active strategy that just failed so the next stage MUST pick a different approach!
        cur_active = self.plan.active()
        if cur_active is not None:
            failed_desc = f"Stage {self.plan_stage} ({cur_active.app}): {cur_active.goal} [failed: {reason}]"
            if failed_desc not in self.failed_strategies:
                self.failed_strategies.append(failed_desc)
        user_parts = [
            f"Original user task:\n{task}",
            f"Original end state: {self.plan.end_state}",
            f"Re-plan trigger reason: {reason}",
            f"Current active app: {current_app or 'unknown'}",
            "Completed milestones (DO NOT redo): " + (" -> ".join(completed) if completed else "none yet"),
            "Remaining uncompleted milestones (goal gap): " + (" -> ".join(remaining) if remaining else "finish end state"),
        ]
        if self.failed_strategies:
            user_parts.append(
                "Failed strategies from earlier stages (DO NOT repeat these approaches — switch to a DIFFERENT UI element/method such as Search bar + Filters/Sort or visible items): "
                + " | ".join(self.failed_strategies[-4:])
            )
        if failed_urls:
            user_parts.append(
                "URLs already tried >=2 times (REDIRECTED/RETIRED — DO NOT plan opening these URLs again): "
                + ", ".join(failed_urls)
            )
        if notes:
            user_parts.append("Verified notes collected so far: " + " | ".join(notes[-25:]))
        if blackboard_ctx:
            user_parts.append(blackboard_ctx)
        user_parts.append(self.experience.obstacle_playbook_text())
        user_parts.append("Inspect the live screenshot, cancel the old plan, and emit the optimal recovery JSON now.")
        messages = [
            Message("system", _REPLANNER_SYSTEM),
            Message("user", "\n\n".join(user_parts)),
        ]
        chunks: list[str] = []
        try:
            replan_max_tok = 3200 if is_heavy else 2000
            async for chunk in provider.stream(messages, images=[frame] if frame is not None else (), max_tokens=replan_max_tok):
                chunks.append(chunk)
        except Exception:
            self._replan_trigger_reason = None
            return None
        decision = parse_replan_json("".join(chunks), task=task, default_end_state=self.plan.end_state)
        pt = getattr(provider, "timing", None)
        in_tok = int(getattr(pt, "input_tokens", 0) or 0)
        out_tok = int(getattr(pt, "output_tokens", 0) or 0)
        if is_heavy:
            self.heavy_in_tokens += in_tok
            self.heavy_out_tokens += out_tok
        else:
            self.primary_in_tokens += in_tok
            self.primary_out_tokens += out_tok
        self._last_replan_turn = turn
        self._replan_trigger_reason = None
        if decision is None:
            return None
        decision.in_tokens = in_tok
        decision.out_tokens = out_tok
        self.replan_count += 1
        self.last_replan_diagnosis = decision.diagnosis
        if decision.action_mode == "replan" and decision.plan is not None:
            self.plan = decision.plan
            self.plan_stage += 1
            self.turns_on_active_milestone = 0
            self.last_jepa = None
            self._force_primary_next = None
            self._force_heavy_next = None
            # Defer persisting recovery_lesson until the task actually succeeds (never store failed workarounds!).
            if decision.obstacle_category and decision.recovery_lesson and decision.obstacle_category != "captcha_auth_gate":
                self._pending_obstacle_lessons.append((decision.obstacle_category, decision.recovery_lesson))
        return decision

    def record_usage(
        self,
        *,
        used_fast: bool,
        in_tok: int | None,
        out_tok: int | None,
        used_heavy: bool = False,
    ) -> None:
        i = int(in_tok or 0)
        o = int(out_tok or 0)
        self.turns_on_active_milestone += 1
        if used_heavy:
            self.heavy_turns += 1
            self.heavy_in_tokens += i
            self.heavy_out_tokens += o
            # Clear one-shot escalations after heavy tier handles a turn.
            self._force_heavy_next = None
            self._force_primary_next = None
        elif used_fast:
            self.fast_turns += 1
            self.fast_in_tokens += i
            self.fast_out_tokens += o
        else:
            self.primary_turns += 1
            self.primary_in_tokens += i
            self.primary_out_tokens += o
            # Clear one-shot primary escalation after primary handles a turn.
            self._force_primary_next = None

    def record_gate_usage(self, *, used_fast: bool, in_tok: int | None, out_tok: int | None) -> None:
        """Account for Tier-0.5 text-only Intent Gate tokens without incrementing visual turn count."""
        i = int(in_tok or 0)
        o = int(out_tok or 0)
        if used_fast:
            self.fast_in_tokens += i
            self.fast_out_tokens += o
        else:
            self.primary_in_tokens += i
            self.primary_out_tokens += o

    def est_usd(self) -> float:
        p_usd = (self.primary_in_tokens * 1.50 + self.primary_out_tokens * 9.00) / 1_000_000
        h_usd = (self.heavy_in_tokens * 1.50 + self.heavy_out_tokens * 9.00) / 1_000_000
        f_usd = (self.fast_in_tokens * 0.30 + self.fast_out_tokens * 2.50) / 1_000_000
        return p_usd + h_usd + f_usd

    def over_budget(self, max_usd: float) -> bool:
        return max_usd > 0 and self.est_usd() >= max_usd

    def cost_summary_line(self) -> str:
        """Estimate USD cost using official Gemini 3.5 Flash ($1.50/$9.00) & Flash-Lite ($0.30/$2.50) rates."""
        tot = self.est_usd()
        heavy_part = (
            f"heavy={self.heavy_turns}t({self.heavy_in_tokens}in/{self.heavy_out_tokens}out) "
            if (self.heavy_turns or self.heavy_in_tokens or self.heavy_out_tokens)
            else ""
        )
        return (
            f"HARNESS summary: {heavy_part}"
            f"primary={self.primary_turns}t({self.primary_in_tokens}in/{self.primary_out_tokens}out) "
            f"fast={self.fast_turns}t({self.fast_in_tokens}in/{self.fast_out_tokens}out) "
            f"escalations={self.surprise_escalations} replans={self.replan_count} est_usd=${tot:.4f}"
        )

    async def compile(
        self,
        task: str,
        provider: Provider,
        *,
        blackboard_ctx: str = "",
        is_heavy: bool = False,
    ) -> GoalPlan | None:
        """Turn-0 text-only backward goal compilation (zero image tokens)."""
        if not is_complex_task(task):
            return None
        recipe_hint = self.experience.match_recipe_hint(task)
        learned_tips = self.experience.matching_app_tips_for_task(task)
        user_msg = f"User task:\n{task}\n"
        if blackboard_ctx:
            user_msg += f"\n{blackboard_ctx}\n"
        if learned_tips:
            user_msg += "\nLearned App Experience (proven on this Mac — follow these shortcuts/paths directly):\n- " + "\n- ".join(learned_tips) + "\n"
        if recipe_hint:
            user_msg += f"\nExperience memory: {recipe_hint}\n"
        user_msg += "\nCompile the optimal backward milestone JSON plan now."
        messages = [
            Message("system", _PLANNER_SYSTEM),
            Message("user", user_msg),
        ]
        chunks: list[str] = []
        try:
            compile_max_tok = 3600 if is_heavy else 2400
            async for chunk in provider.stream(messages, images=(), max_tokens=compile_max_tok):
                chunks.append(chunk)
        except Exception:
            return None
        plan = parse_plan_json("".join(chunks), task=task)
        if plan is None:
            return None
        pt = getattr(provider, "timing", None)
        plan.compile_in_tokens = int(getattr(pt, "input_tokens", 0) or 0)
        plan.compile_out_tokens = int(getattr(pt, "output_tokens", 0) or 0)
        if is_heavy:
            self.heavy_in_tokens += plan.compile_in_tokens
            self.heavy_out_tokens += plan.compile_out_tokens
        else:
            self.primary_in_tokens += plan.compile_in_tokens
            self.primary_out_tokens += plan.compile_out_tokens
        self.plan = plan
        return plan

    @staticmethod
    def _norm_nav_url(raw: str) -> str:
        s = re.sub(r'^type\s+"?|"?$', "", (raw or "").strip())
        s = re.sub(r"^https?://", "", s, flags=re.I)
        s = re.sub(r"^www\.", "", s, flags=re.I)
        return s.rstrip("/").lower()

    def observe_actions(self, executed_lines: Sequence[tuple[str, dict]], *, same_app_fn) -> bool:
        """Deterministically advance milestone pointer at most once per turn on real app/new-URL transitions."""
        if self.plan is None or not self.plan.milestones:
            return False
        ms = self.plan.milestones
        # Detect whether this turn navigated to a brand-new URL (prevents retrying the same URL from skipping milestones!).
        new_urls_in_turn: list[str] = []
        for verb, args in executed_lines:
            if verb in ("type", "el_type"):
                txt = str(args.get("text", "")).strip()
                if _SAFE_URL_RE.match(txt) or ("." in txt and "/" in txt and " " not in txt):
                    nu = self._norm_nav_url(txt)
                    if nu and nu not in self._visited_nav_urls:
                        new_urls_in_turn.append(nu)
        advanced = False
        for verb, args in executed_lines:
            if advanced:
                break
            cur = ms[self.plan.active_idx]
            if verb == "open":
                opened = str(args.get("text", "")).strip()
                if not opened or same_app_fn(opened, cur.app):
                    # Redundant open of the already-active milestone's app never advances milestones.
                    continue
                for idx in range(self.plan.active_idx + 1, len(ms)):
                    if same_app_fn(opened, ms[idx].app):
                        for prev in range(idx):
                            ms[prev].done = True
                        self.plan.active_idx = idx
                        self.turns_on_active_milestone = 0
                        advanced = True
                        break
            elif verb == "press":
                keys = {str(k).lower() for k in (args.get("keys") or ())}
                if keys in ({"cmd", "t"}, {"ctrl", "t"}) and self.plan.active_idx + 1 < len(ms):
                    nxt = ms[self.plan.active_idx + 1]
                    if _SAFE_BROWSER_RE.match(cur.app) and _SAFE_BROWSER_RE.match(nxt.app):
                        if self._seen_non_boot_tab and new_urls_in_turn:
                            cur.done = True
                            self.plan.active_idx += 1
                            self.turns_on_active_milestone = 0
                            advanced = True
                        elif not self._seen_non_boot_tab and new_urls_in_turn:
                            self._seen_non_boot_tab = True
        for nu in new_urls_in_turn:
            self._visited_nav_urls.add(nu)
        return advanced

    def mark_bootstrap_done(self, boot_url: str = "") -> None:
        self.bootstrap_ran = True
        self._seen_non_boot_tab = True
        if boot_url:
            nu = self._norm_nav_url(boot_url)
            if nu:
                self._visited_nav_urls.add(nu)

    def observe_jepa(self, prev_jpeg: bytes | None, curr_jpeg: bytes | None, *, expected_scope: str) -> JepaObservation:
        obs = JepaVisualGate.analyze_transition(prev_jpeg, curr_jpeg, expected_scope=expected_scope)
        self.last_jepa = obs
        if obs.status in ("surprise", "zero_effect"):
            self.surprise_escalations += 1
        return obs

    def choose_route(
        self,
        primary: Provider,
        fast: Provider | None,
        heavy: Provider | None = None,
        *,
        stall_turns: int = 0,
        base_max_tokens: int = 2400,
    ) -> tuple[Provider, str, int]:
        """3-tier dynamic compute routing: (provider, tier_label, max_tokens).

        - Tier 1 ('fast'): routine low-ambiguity milestones with 0 stalls & no recent anomaly.
        - Tier 3 ('heavy'): high-difficulty milestones, JEPA surprise/zero_effect, stalls,
          guard escalations, or >=3 turns spent on the same milestone.
        - Tier 2 ('primary'): standard interactive UI execution.
        """
        cur = self.plan.active() if self.plan is not None else None
        jepa_alert = self.last_jepa is not None and self.last_jepa.status in ("surprise", "zero_effect")
        if heavy is not None:
            need_heavy = bool(
                self._force_heavy_next is not None
                or (cur is not None and cur.tier == "heavy")
                or stall_turns >= 1
                or self.turns_on_active_milestone >= 5
                or jepa_alert
            )
            if need_heavy:
                return heavy, "heavy", max(base_max_tokens, 4096)
        if (
            fast is not None
            and cur is not None
            and cur.tier == "fast"
            and self._force_primary_next is None
            and self._force_heavy_next is None
            and stall_turns == 0
            and self.turns_on_active_milestone < 4
            and not jepa_alert
        ):
            return fast, "fast", min(base_max_tokens, 1400)
        return primary, "primary", base_max_tokens

    def choose_provider(self, primary: Provider, fast: Provider | None, *, stall_turns: int = 0) -> Provider:
        """Backwards-compatible 2-tier selector."""
        prov, _, _ = self.choose_route(primary, fast, None, stall_turns=stall_turns)
        return prov

    def record_run_success(self, *, task: str, turns: int) -> None:
        if self.plan is None or not self.plan.milestones:
            return
        apps: list[str] = []
        steps: list[str] = []
        for m in self.plan.milestones:
            if m.app and m.app not in apps:
                apps.append(m.app)
            steps.append(f"{m.app}: {m.goal}")
        self.experience.record_success(task=task, apps=apps, steps=steps, turns=turns)
        # Commit ONLY the last winning stage's recovery lesson once the run is verified done!
        if self._pending_obstacle_lessons:
            cat, tip = self._pending_obstacle_lessons[-1]
            self.experience.record_obstacle_lesson(cat, tip)
            self._pending_obstacle_lessons.clear()

    def render_context(self) -> str:
        if self.plan is None or not self.plan.milestones:
            return ""
        ms = self.plan.milestones
        active_i = self.plan.active_idx
        items: list[str] = []
        # Long-horizon compaction: for >6 milestones, fold earlier completed ones to keep context O(1).
        if len(ms) > 6 and active_i > 1:
            items.append(f"[✓] M1..M{active_i} ({active_i} completed)")
            start_i = active_i
        else:
            start_i = 0
        end_i = min(len(ms), active_i + 4) if len(ms) > 6 else len(ms)
        for i in range(start_i, end_i):
            m = ms[i]
            tag = "[✓]" if m.done else ("[▶ ACTIVE]" if i == active_i else "[ ]")
            items.append(f"{tag} M{m.id} ({m.app}): {m.goal}")
        if end_i < len(ms):
            items.append(f"... (+{len(ms) - end_i} more milestones to end state)")
        cur = self.plan.active()
        stage_tag = f" Stage {self.plan_stage} RE-PLANNED" if self.plan_stage > 1 else ""
        lines = [
            f"GOAL-JEPA HARNESS (Backward Optimal Plan{stage_tag}: {active_i + 1}/{len(ms)} — follow strictly, no detours):",
            f"- End state: {self.plan.end_state}",
            "- Route: " + " -> ".join(items),
        ]
        if self.plan_stage > 1 and self.last_replan_diagnosis:
            lines.append(f"- Active Recovery Context: {self.last_replan_diagnosis}")
        if cur and cur.risk:
            lines.append(f"- Active Risk Checkpoint (M{cur.id}): {cur.risk}")
        if cur and (tip := self.experience.app_tip(cur.app)):
            lines.append(f"- App Experience Playbook: {tip}")
        if self.last_jepa and self.last_jepa.note:
            lines.append(f"- {self.last_jepa.note}")
        lines.append("- Rule: Complete the ACTIVE milestone cleanly, save key numbers with `note`, and transition straight to the next milestone.")
        return "\n".join(lines)
