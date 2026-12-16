"""SuperNav-inspired Structured Desktop Spatial Memory for long-horizon GUI tasks.

Instead of relying solely on a flat list of raw command strings (which loses early
context past 10-12 turns), DesktopMemory maintains a compact structured summary of:
- apps visited and current active app
- URLs / search queries / messages already entered
- spatial click landmarks separated into verified hits vs dead zones (zero visual effect)
- completed milestones and consecutive stall count
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SpatialLandmark:
    app: str
    x: int
    y: int
    verb: str
    turn: int
    delta: float | None = None
    worked: bool | None = None


@dataclass
class DesktopMemory:
    current_app: str = ""
    apps_visited: list[str] = field(default_factory=list)
    new_tabs_opened: int = 0
    typed_entries: list[str] = field(default_factory=list)
    milestones: list[str] = field(default_factory=list)
    verified_hits: list[SpatialLandmark] = field(default_factory=list)
    dead_zones: list[SpatialLandmark] = field(default_factory=list)
    _pending_clicks: list[SpatialLandmark] = field(default_factory=list)
    _pending_long_types: list[tuple[str, str]] = field(default_factory=list)
    _verified_long_types: set[tuple[str, str]] = field(default_factory=set)
    _recent_scroll_dirs: list[str] = field(default_factory=list)
    _recent_scroll_dys: list[int] = field(default_factory=list)
    stall_turns: int = 0

    def reset(self) -> None:
        self.current_app = ""
        self.apps_visited.clear()
        self.new_tabs_opened = 0
        self.typed_entries.clear()
        self.milestones.clear()
        self.verified_hits.clear()
        self.dead_zones.clear()
        self._pending_clicks.clear()
        self._pending_long_types.clear()
        self._verified_long_types.clear()
        self._recent_scroll_dirs.clear()
        self._recent_scroll_dys.clear()
        self.stall_turns = 0

    def record_action(self, verb: str, args: dict, *, turn: int, ok: bool, space: str = "pixels", frame_w: int = 0, frame_h: int = 0) -> None:
        if not ok:
            if verb in ("click", "double") and "x" in args and "y" in args:
                cx, cy = self._norm_xy(args["x"], args["y"], space, frame_w, frame_h)
                self._add_dead_zone(SpatialLandmark(self.current_app or "screen", cx, cy, verb, turn, delta=0.0, worked=False))
            return

        if verb == "scroll":
            dy = int(args.get("dy", 0))
            if dy != 0:
                self._recent_scroll_dirs.append("down" if dy > 0 else "up")
                self._recent_scroll_dys.append(dy)
                if len(self._recent_scroll_dirs) > 6:
                    self._recent_scroll_dirs.pop(0)
                if len(self._recent_scroll_dys) > 6:
                    self._recent_scroll_dys.pop(0)
            return
        if verb in ("open", "type", "el_type", "click", "double", "press"):
            self._recent_scroll_dirs.clear()
            self._recent_scroll_dys.clear()

        if verb == "open":
            app = str(args.get("text", "")).strip()
            if app:
                self.current_app = app
                if app not in self.apps_visited:
                    self.apps_visited.append(app)
                self._add_milestone(f'Opened "{app}"')
        elif verb == "press":
            keys = {str(k).lower() for k in (args.get("keys") or ())}
            if keys in ({"cmd", "t"}, {"ctrl", "t"}):
                self.new_tabs_opened += 1
                self._add_milestone(f"Opened new tab #{self.new_tabs_opened}")
        elif verb in ("type", "el_type"):
            txt = str(args.get("text", "")).strip()
            if txt:
                short = txt if len(txt) <= 72 else txt[:69] + "..."
                if short not in self.typed_entries:
                    self.typed_entries.append(short)
                if len(txt) >= 18 and not txt.startswith(("http://", "https://", "github.com", "www.")):
                    self._pending_long_types.append((self.current_app or "screen", txt))
                if short.startswith(("http://", "https://", "github.com", "www.")):
                    self._add_milestone(f"Navigated to {short}")
                else:
                    self._add_milestone(f'Typed "{short}"')
        elif verb in ("click", "double") and "x" in args and "y" in args:
            cx, cy = self._norm_xy(args["x"], args["y"], space, frame_w, frame_h)
            self._pending_clicks.append(SpatialLandmark(self.current_app or "screen", cx, cy, verb, turn))

    def observe_turn_delta(self, delta: float | None, *, had_mutation: bool) -> None:
        if not had_mutation or delta is None:
            self._pending_clicks.clear()
            self._pending_long_types.clear()
            return
        if delta < 0.008:
            self.stall_turns += 1
            for lm in self._pending_clicks:
                lm.delta = round(delta, 4)
                lm.worked = False
                self._add_dead_zone(lm)
        else:
            self.stall_turns = 0
            for lm in self._pending_clicks:
                lm.delta = round(delta, 4)
                lm.worked = True
                self.verified_hits.append(lm)
                if len(self.verified_hits) > 8:
                    self.verified_hits.pop(0)
            for item in self._pending_long_types:
                self._verified_long_types.add(item)
        self._pending_clicks.clear()
        self._pending_long_types.clear()

    def has_verified_long_type(self, text: str) -> bool:
        txt = text.strip()
        if len(txt) < 18:
            return False
        return (self.current_app or "screen", txt) in self._verified_long_types

    def is_near_dead_zone(self, x: int, y: int, *, radius: int = 18, app: str | None = None) -> bool:
        target_app = app if app is not None else (self.current_app or "screen")
        for dz in self.dead_zones:
            if dz.app == target_app and abs(dz.x - x) <= radius and abs(dz.y - y) <= radius:
                return True
        return False

    def render(self, *, space: str = "pixels") -> str:
        parts: list[str] = []
        if self.apps_visited:
            parts.append(f"Apps visited: {', '.join(self.apps_visited[-5:])} (active: {self.current_app or 'unknown'})")
        if self.milestones:
            parts.append("Completed milestones: " + " -> ".join(self.milestones[-8:]))
        if self.typed_entries:
            parts.append("Already typed/navigated: " + " | ".join(self.typed_entries[-5:]))
        unit = "grid" if space == "norm1000" else "px"
        if self.verified_hits:
            hits = ", ".join(f"{h.app}@({h.x},{h.y})[{unit}]" for h in self.verified_hits[-4:])
            parts.append(f"Verified effective clicks: {hits}")
        if self.dead_zones:
            dzs = ", ".join(f"{d.app}@({d.x},{d.y})[{unit}]" for d in self.dead_zones[-5:])
            parts.append(f"Dead zones (NO screen effect — AVOID clicking these again): {dzs}")
        if self.is_scroll_oscillating():
            parts.append(
                "WARNING: Repeated up/down scrolling detected — STOP scrolling back and forth! "
                "Use press cmd+- (or ctrl+-) to zoom out and see inputs + results together, or press cmd+f to jump directly to target text."
            )
        if self.stall_turns >= 2:
            parts.append(f"WARNING: {self.stall_turns} consecutive turns had near-zero screen change; change strategy or shortcut.")
        if not parts:
            return ""
        return "Structured Desktop Memory (do not repeat completed milestones or click dead zones):\n- " + "\n- ".join(parts)

    def scroll_reversals(self) -> int:
        """Count direction reversals in the recent consecutive scroll sequence."""
        dirs = self._recent_scroll_dirs
        return sum(1 for a, b in zip(dirs, dirs[1:]) if a != b)

    def last_scroll_dy(self) -> int | None:
        return self._recent_scroll_dys[-1] if self._recent_scroll_dys else None

    def is_scroll_oscillating(self) -> bool:
        """True when the agent scrolled >=3 times in a row with direction reversals (saw-toothing)."""
        dirs = self._recent_scroll_dirs
        return len(dirs) >= 3 and ("up" in dirs and "down" in dirs)

    def _add_milestone(self, text: str) -> None:
        if not self.milestones or self.milestones[-1] != text:
            self.milestones.append(text)
            if len(self.milestones) > 12:
                self.milestones.pop(0)

    def _add_dead_zone(self, lm: SpatialLandmark) -> None:
        if not self.is_near_dead_zone(lm.x, lm.y, radius=14, app=lm.app):
            self.dead_zones.append(lm)
            if len(self.dead_zones) > 10:
                self.dead_zones.pop(0)

    @staticmethod
    def _norm_xy(x: int, y: int, space: str, w: int, h: int) -> tuple[int, int]:
        if space == "norm1000" and w > 0 and h > 0:
            return round(x * 1000 / w), round(y * 1000 / h)
        return int(x), int(y)
