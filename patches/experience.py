"""Persistent App Experience Playbook & Cross-Run Recipe Memory for Goal-JEPA Harness.

Encodes universal macOS app operational priors (e.g. Calculator clears AC and requires
actual calculation; Notes starts with cmd+n; browser number boxes use click+cmd+a+backspace)
and continuously learns lightweight non-PII execution priors across completed runs:
- per-domain page-load settle timings (feeds JEPA-SETTLE min_wait_s dynamically)
- compact winning task recipes (apps + milestone sequence + turn count)
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any

from ..providers.base import Message, Provider


DEFAULT_EXPERIENCE_PATH = Path.home() / ".config" / "freefall" / "experience.json"

_APP_CANONICAL_ALIASES: dict[str, str] = {
    "计算器": "calculator",
    "苹果计算器": "calculator",
    "备忘录": "notes",
    "苹果备忘录": "notes",
    "谷歌浏览器": "google chrome",
    "chrome": "google chrome",
    "访达": "finder",
    "finder": "finder",
    "wps": "wpsoffice",
    "wps office": "wpsoffice",
    "wpsoffice": "wpsoffice",
    "wps文档": "wpsoffice",
    "微信": "wechat",
    "wechat": "wechat",
    "钉钉": "dingtalk",
    "dingtalk": "dingtalk",
    "飞书": "feishu",
    "lark": "feishu",
    "feishu": "feishu",
}

_DISTILL_SYSTEM = """You distill reusable macOS GUI procedural experience after a task succeeds (JEPA Experience Replay).
Given the user's goal type and the SANITIZED verified action trace per app (shortcuts, verified click zones, dead zones), write ONE concise, generalizable STATE-CONDITIONED rule per app so next time the agent succeeds on Turn 1 without trial-and-error OR repeating setup steps once already in the target state.

Reply with STRICT JSON ONLY:
{
  "lessons": [
    {"app": "canonical app name", "tip": "WHEN <screen/tab state> -> DO <verified action/shortcut>; ONCE <target state visible> -> STOP setup & proceed directly"}
  ]
}

Rules:
- Keep each `tip` under 170 characters and NEVER include private document content, personal names, emails, or one-off numbers.
- ALWAYS use state-conditioned transition logic: specify WHEN to trigger the setup step AND ONCE the target state (e.g. blank editor, search results, dialog dismissed) is visible, STOP repeating setup and move to the next step!
- Focus on reusable UI mechanics: exact shortcuts, verified click areas, and dead-zone traps to avoid.
"""

# Universal OS-level macOS priors ONLY (third-party apps like WPS/WeChat/DingTalk/Notion are learned dynamically
# via JEPA Experience Replay & natural-language TEACH commands into ~/.config/freefall/experience.json).
DEFAULT_APP_PRIORS: dict[str, str] = {
    "calculator": (
        "Calculator experience: on the turn AFTER opening Calculator, ALWAYS type the ENTIRE arithmetic "
        "expression in ONE single type command (e.g. type \"316+312+104+58+957\" + press return) so the real "
        "result appears on screen — never skip Calculator mentally or split one expression into multiple type lines "
        "(Harness auto-clears AC via escape+c on the first type and sends hardware keycodes)."
    ),
    "notes": (
        "Notes experience: when asked to create a new note, ALWAYS press cmd+n first even if an older "
        "similar note is already visible on screen; NEVER copy unrelated old notes from the Notes sidebar! "
        "Write in the EXACT language requested by the user (e.g. Chinese when asked in Chinese), copy EVERY "
        "saved number/title verbatim from THIS task's Notes without swapping labels, type all requested lines, and emit done in one turn."
    ),
    "google chrome": (
        "Browser experience: ALWAYS pair press cmd+t with type \"https://...\" and press return in the SAME turn "
        "(never end a turn on an empty new tab, and do NOT repeat open \"Google Chrome\" when already in Chrome); "
        "read top-header stats/badges directly before using cmd+f or scrolling so you do not jump past header numbers; "
        "use click -> cmd+a -> backspace -> type -> tab to replace values in HTML number/text fields cleanly."
    ),
    "safari": (
        "Browser experience: ALWAYS pair press cmd+t with type \"https://...\" and press return in the SAME turn; "
        "read top-header stats directly before cmd+f or scrolling; use click -> cmd+a -> backspace -> type -> tab "
        "to replace input field values cleanly."
    ),
    "finder": (
        "Finder experience: to open Desktop/Downloads/Documents directly, use open \"~/Desktop\" (or ~/Downloads, ~/Documents) "
        "instead of repeating open \"Finder\"; to open a visible folder, use double X Y directly (NEVER click then double in the "
        "same turn) or click once then press cmd+o on the next turn; if a folder/file is hard to spot visually, press cmd+space "
        "for Spotlight search."
    ),
}

# Universal obstacle-recovery experience priors used by the v0.5 Closed-Loop Dynamic Re-Planner.
DEFAULT_OBSTACLE_PRIORS: dict[str, str] = {
    "popup_overlay": (
        "Modal popup / cookie banner / promotional overlay blocking the screen: press escape first or click "
        "Close/×/Reject/Not Now, then immediately resume the remaining uncompleted milestones."
    ),
    "captcha_auth_gate": (
        "CAPTCHA / 'verify you are human' / Cloudflare challenge / login wall / 2FA / payment confirmation: "
        "NEVER attempt to click through, solve, or bypass. Return action_mode='ask_user' immediately, summarize "
        "completed progress, and ask the user to complete verification manually so the remaining milestones can resume."
    ),
    "load_or_network_error": (
        "Page stuck loading, 404, or network error: press cmd+r once to reload or open a fresh tab to an alternate "
        "direct URL instead of repeatedly clicking unresponsive elements."
    ),
    "blocked_or_wrong_focus": (
        "Repeated zero-effect clicks or stolen focus: re-open the target app cleanly, dismiss any foreground dialog "
        "with escape, or switch to keyboard shortcuts (cmd+l, cmd+f, cmd+n)."
    ),
    "url_redirect_or_retired": (
        "Requested URL repeatedly redirects or a target menu button no longer exists: stay locked on the user's "
        "ULTIMATE GOAL (not a dead button name!). Escalate through distinct fallback entries in order — "
        "(1) use the site's top Search bar + Filter/Sort (e.g. Today / View count / Rating), "
        "(2) switch to an alternate in-page category/sidebar tab, or "
        "(3) work directly with the top visible items on the current page. NEVER repeat an entry method that already failed!"
    ),
}


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-\.]+", " ", (s or "").strip().lower()).strip()


def _extract_domains(text: str) -> list[str]:
    found = re.findall(r"\b([a-z0-9][a-z0-9\-]*(?:\.[a-z0-9\-]+)*\.[a-z]{2,12})\b", (text or "").lower())
    out: list[str] = []
    for d in found:
        d = d.removeprefix("www.")
        if d not in out:
            out.append(d)
    return out


@dataclass
class ExperiencePlaybook:
    path: Path | None = DEFAULT_EXPERIENCE_PATH
    domain_settle_s: dict[str, float] = field(default_factory=dict)
    recipes: list[dict[str, Any]] = field(default_factory=list)
    app_notes: dict[str, list[str]] = field(default_factory=dict)
    obstacle_lessons: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.path is not None:
            self.load()

    def load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(data, dict):
            return
        ds = data.get("domain_settle_s")
        if isinstance(ds, dict):
            self.domain_settle_s = {str(k): float(v) for k, v in ds.items() if isinstance(v, (int, float))}
        recs = data.get("recipes")
        if isinstance(recs, list):
            self.recipes = [r for r in recs[-20:] if isinstance(r, dict)]
        an = data.get("app_notes")
        if isinstance(an, dict):
            self.app_notes = {str(k): [str(x) for x in v[:4]] for k, v in an.items() if isinstance(v, list)}
        ol = data.get("obstacle_lessons")
        if isinstance(ol, dict):
            self.obstacle_lessons = {str(k)[:48]: str(v)[:180] for k, v in list(ol.items())[-16:] if str(v).strip()}

    def save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "domain_settle_s": {k: round(v, 2) for k, v in list(self.domain_settle_s.items())[-40:]},
                "recipes": self.recipes[-20:],
                "app_notes": self.app_notes,
                "obstacle_lessons": dict(list(self.obstacle_lessons.items())[-16:]),
            }
            self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def record_obstacle_lesson(self, category: str, tip: str) -> None:
        cat = _norm(category).replace(" ", "_")[:48]
        clean_tip = (tip or "").strip()[:180]
        if not cat or not clean_tip:
            return
        self.obstacle_lessons[cat] = clean_tip
        if len(self.obstacle_lessons) > 16:
            oldest = next(iter(self.obstacle_lessons))
            self.obstacle_lessons.pop(oldest, None)
        self.save()

    def obstacle_playbook_text(self) -> str:
        """Render built-in + learned obstacle recovery priors for closed-loop dynamic re-planning."""
        merged = dict(DEFAULT_OBSTACLE_PRIORS)
        for k, v in self.obstacle_lessons.items():
            merged[k] = v
        lines = ["Obstacle Experience Playbook (apply the matching optimal recovery policy):"]
        for k, v in merged.items():
            lines.append(f"- [{k}] {v}")
        return "\n".join(lines)

    @classmethod
    def canonical_app(cls, app_name: str) -> str:
        key = _norm(app_name)
        return _APP_CANONICAL_ALIASES.get(key, key)

    def record_app_note(self, app_name: str, tip: str) -> bool:
        """Persist a distilled procedural tip for an app (deduplicated, capped at 4 per app)."""
        canonical = self.canonical_app(app_name)
        cleaned_raw = re.sub(r"\s*\(?\s*<=?\s*170\s*chars.*$", "", (tip or "").strip(), flags=re.I)
        clean = re.sub(r"\s+", " ", cleaned_raw).strip()[:180]
        if not canonical or len(clean) < 12:
            return False
        existing = self.app_notes.setdefault(canonical, [])
        norm_new = _norm(clean)
        for i, old in enumerate(existing):
            if _norm(old) == norm_new or norm_new[:40] == _norm(old)[:40]:
                existing[i] = clean
                self.save()
                return True
        existing.append(clean)
        if len(existing) > 4:
            existing.pop(0)
        self.save()
        return True

    def app_tip(self, app_name: str) -> str:
        """Return compact operational experience tip (built-in + self-learned) for the active app."""
        canonical = self.canonical_app(app_name)
        parts: list[str] = []
        if canonical in DEFAULT_APP_PRIORS:
            parts.append(DEFAULT_APP_PRIORS[canonical])
        for extra in self.app_notes.get(canonical, ())[-2:]:
            parts.append(f"[Learned] {extra}" if not extra.startswith("[Learned]") else extra)
        return " ".join(parts)

    def matching_app_tips_for_task(self, task: str) -> list[str]:
        """Find any self-learned or user-taught app_notes (+ general habits) relevant to `task`."""
        if not self.app_notes:
            return []
        t_low = (task or "").lower()
        t_norm = _norm(task)
        matched_keys: list[str] = []
        if "general" in self.app_notes:
            matched_keys.append("general")
        for alias, canon in _APP_CANONICAL_ALIASES.items():
            if canon in self.app_notes and (alias in t_low or alias in t_norm) and canon not in matched_keys:
                matched_keys.append(canon)
        for canon in self.app_notes:
            if canon and canon != "general" and (canon in t_low or canon in t_norm) and canon not in matched_keys:
                matched_keys.append(canon)
        out: list[str] = []
        for canon in matched_keys[:4]:
            notes = self.app_notes.get(canon) or ()
            if notes:
                out.append(f"{canon}: " + " | ".join(notes[-2:]))
        return out

    async def distill_app_experience(
        self,
        *,
        task: str,
        app_traces: dict[str, dict[str, list[str]]],
        provider: Provider | None = None,
    ) -> list[tuple[str, str]]:
        """Consolidate verified winning actions into reusable per-app procedural tips (JEPA Experience Replay)."""
        if not app_traces:
            return []
        # Focus learning on apps that either aren't in built-in priors OR took >=3 steps (so we capture real workflows).
        candidates: dict[str, dict[str, list[str]]] = {}
        for app, info in app_traces.items():
            canon = self.canonical_app(app)
            acts = info.get("actions") or []
            if canon not in DEFAULT_APP_PRIORS or len(acts) >= 4:
                candidates[canon] = info
        if not candidates:
            return []

        learned: list[tuple[str, str]] = []
        if provider is not None:
            trace_lines = [f"Task intent (high-level): {task[:160]}"]
            for canon, info in candidates.items():
                trace_lines.append(f"- App `{canon}` verified sequence: " + " -> ".join(info.get("actions") or ()))
                if info.get("dead_zones"):
                    trace_lines.append(f"  Dead zones (failed clicks): {', '.join(info['dead_zones'])}")
            messages = [
                Message("system", _DISTILL_SYSTEM),
                Message("user", "\n".join(trace_lines)),
            ]
            chunks: list[str] = []
            try:
                async for ch in provider.stream(messages, images=(), max_tokens=400):
                    chunks.append(ch)
                raw = "".join(chunks)
                s, e = raw.find("{"), raw.rfind("}")
                if s >= 0 and e > s:
                    data = json.loads(raw[s : e + 1])
                    for item in (data.get("lessons") or ())[:3]:
                        if isinstance(item, dict):
                            a = str(item.get("app", "")).strip()
                            tip = str(item.get("tip", "")).strip()
                            if a and tip and self.record_app_note(a, tip):
                                learned.append((self.canonical_app(a), tip[:180]))
            except Exception:
                pass

        # Deterministic zero-cost fallback if provider was absent or yielded no parseable JSON
        if not learned:
            for canon, info in candidates.items():
                acts = [a for a in (info.get("actions") or ()) if not a.startswith('open "')][:6]
                if len(acts) >= 2:
                    tip = f"Proven {canon} path: " + " -> ".join(acts)
                    if info.get("dead_zones"):
                        tip += f" (avoid dead clicks: {', '.join(info['dead_zones'][:2])})"
                    if self.record_app_note(canon, tip):
                        learned.append((canon, tip[:180]))
        return learned

    def recommended_min_wait(self, url_or_text: str, *, default: float = 1.4) -> float:
        """Use learned domain settle timing (bounded 1.2s..2.8s) to avoid premature blank-page reads."""
        domains = _extract_domains(url_or_text)
        for d in domains:
            if d in self.domain_settle_s:
                learned = self.domain_settle_s[d]
                return max(1.2, min(2.8, round(learned * 0.75, 2)))
        return default

    def record_domain_settle(self, url_or_text: str, settled_s: float) -> None:
        if settled_s <= 0.2 or settled_s > 12.0:
            return
        domains = _extract_domains(url_or_text)
        if not domains:
            return
        d = domains[0]
        prev = self.domain_settle_s.get(d)
        self.domain_settle_s[d] = round(settled_s if prev is None else (0.65 * prev + 0.35 * settled_s), 2)
        self.save()

    def match_recipe_hint(self, task: str) -> str:
        """Find the best past winning recipe sharing domains or multi-app pattern with `task`."""
        if not self.recipes:
            return ""
        t_doms = set(_extract_domains(task))
        t_low = (task or "").lower()
        best: dict[str, Any] | None = None
        best_score = 0
        for rec in reversed(self.recipes):
            score = 0
            r_doms = set(rec.get("domains") or ())
            score += 3 * len(t_doms & r_doms)
            for app in rec.get("apps") or ():
                if str(app).lower() in t_low:
                    score += 1
            if score > best_score:
                best_score = score
                best = rec
        if best is None or best_score < 2:
            return ""
        route = " -> ".join(best.get("steps") or ())
        return f"Past winning recipe ({best.get('turns', '?')} turns): {route}"

    def record_success(self, *, task: str, apps: list[str], steps: list[str], turns: int) -> None:
        domains = _extract_domains(task)
        entry = {
            "domains": domains[:4],
            "apps": apps[:5],
            "steps": [s[:90] for s in steps[:5]],
            "turns": int(turns),
        }
        # Deduplicate by (domains, apps) keeping the faster (fewer-turn) winning trajectory.
        key = (tuple(entry["domains"]), tuple(entry["apps"]))
        for i, old in enumerate(self.recipes):
            if (tuple(old.get("domains") or ()), tuple(old.get("apps") or ())) == key:
                if turns <= int(old.get("turns", 999)):
                    self.recipes[i] = entry
                self.save()
                return
        self.recipes.append(entry)
        if len(self.recipes) > 20:
            self.recipes.pop(0)
        self.save()
