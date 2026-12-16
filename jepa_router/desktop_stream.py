"""
Realistic 1280x720 NLE Desktop Stream Simulator with:
- Action-effective UI controls (Toolbar buttons + Timeline playhead/cuts/markers)
- 3 Aggressive Dynamic Nuisances changing violently every frame (video preview, animated ad banner, live ticking clock/logs)
- Unexpected modal popup interruption event
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1280, 720

ACTIONS = [
    "noop",         # 0: no action (only dynamic nuisances change)
    "step_right",   # 1: move playhead right
    "step_left",    # 2: move playhead left
    "split_cut",    # 3: split clip at playhead (Cmd+K)
    "add_marker",   # 4: add hook marker (M)
    "save_project", # 5: save checkpoint (Cmd+S)
]


def _load_font(size: int = 18):
    for path in (
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNS.ttf",
        "/Library/Fonts/Arial.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


FONT_SM = _load_font(15)
FONT_MD = _load_font(20)
FONT_LG = _load_font(26)


@dataclass
class DesktopState:
    playhead: float = 0.25  # normalized [0.08 .. 0.92] along timeline
    cuts: list[float] = field(default_factory=lambda: [0.18])
    markers: list[float] = field(default_factory=list)
    saved: bool = False
    last_action: str = "noop"
    tick: int = 0
    popup_active: bool = False
    popup_text: str = "WARNING: Overwrite master export? [CANCEL] [OK]"


class DesktopStreamEnv:
    """Simulates a noisy video-editor screen stream where ~40% of pixels are dynamic nuisance."""

    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)
        self.state = DesktopState()

    def reset(self, playhead: float | None = None) -> DesktopState:
        self.state = DesktopState(
            playhead=playhead if playhead is not None else self.rng.uniform(0.15, 0.85),
            cuts=[0.18],
            markers=[],
            saved=False,
            last_action="noop",
            tick=0,
            popup_active=False,
        )
        return self.state

    def step(self, action_idx: int, trigger_popup: bool = False) -> DesktopState:
        s = self.state
        s.tick += 1
        act = ACTIONS[action_idx]
        if act != "noop":
            s.last_action = act
        if trigger_popup:
            s.popup_active = True

        if act == "step_right":
            s.playhead = min(0.92, s.playhead + 0.08)
            s.saved = False
        elif act == "step_left":
            s.playhead = max(0.08, s.playhead - 0.08)
            s.saved = False
        elif act == "split_cut":
            if all(abs(c - s.playhead) > 0.03 for c in s.cuts):
                s.cuts.append(s.playhead)
            s.saved = False
        elif act == "add_marker":
            if all(abs(m - s.playhead) > 0.03 for m in s.markers):
                s.markers.append(s.playhead)
            s.saved = False
        elif act == "save_project":
            s.saved = True
            s.popup_active = False
        return s

    def render(self) -> Image.Image:
        s = self.state
        img = Image.new("RGB", (WIDTH, HEIGHT), (18, 20, 26))
        d = ImageDraw.Draw(img)

        # ---- Top Menu Bar (static + NUISANCE 1: ticking ms clock on top-right) ----
        d.rectangle([0, 0, WIDTH, 44], fill=(28, 31, 40))
        d.text((18, 12), "Premiere-Sim Pro  |  Sequence: Shorts_Cut_01", fill=(215, 222, 235), font=FONT_MD)
        clock_color = (self.rng.randint(120, 255), self.rng.randint(120, 255), self.rng.randint(120, 255))
        d.rectangle([970, 6, 1265, 38], fill=(42, 46, 58))
        d.text((982, 12), f"LIVE {s.tick:04d}ms CPU:{self.rng.randint(18,96)}%", fill=clock_color, font=FONT_MD)

        # ---- ACTION-EFFECTIVE REGION 1: Toolbar (top-left: x 20..420, y 60..390) ----
        d.rounded_rectangle([20, 60, 420, 405], radius=12, fill=(26, 30, 40), outline=(60, 72, 95), width=2)
        d.text((38, 74), "EDIT CONTROLS (ACTIONABLE)", fill=(150, 175, 220), font=FONT_MD)

        buttons = [
            ("SPLIT (Cmd+K)", "split_cut", (38, 118, 210, 182), (45, 95, 190)),
            ("MARKER (M)", "add_marker", (228, 118, 400, 182), (165, 115, 30)),
            ("<< STEP LEFT", "step_left", (38, 202, 210, 266), (52, 65, 86)),
            ("STEP RIGHT >>", "step_right", (228, 202, 400, 266), (52, 65, 86)),
            ("SAVE (Cmd+S)" if not s.saved else "SAVED [OK]", "save_project", (38, 286, 400, 356), (30, 138, 82) if s.saved else (175, 55, 55)),
        ]
        for label, key, box, base_col in buttons:
            active = s.last_action == key
            fill = tuple(min(255, c + 45) for c in base_col) if active else base_col
            outline = (255, 235, 120) if active else (95, 110, 135)
            d.rounded_rectangle(box, radius=8, fill=fill, outline=outline, width=3 if active else 1)
            d.text((box[0] + 16, box[1] + 20), label, fill=(255, 255, 255), font=FONT_MD)

        status_txt = f"Playhead: {int(s.playhead * 100)}% | Cuts: {len(s.cuts)} | Markers: {len(s.markers)}"
        d.text((38, 370), status_txt, fill=(195, 215, 240), font=FONT_SM)

        # ---- NUISANCE 2: Flashing Video Preview Monitor (top-center: x 445..955, y 60..405) ----
        # Violent random color/motion changes EVERY tick regardless of user action!
        bg_r, bg_g, bg_b = self.rng.randint(20, 235), self.rng.randint(20, 235), self.rng.randint(20, 235)
        d.rectangle([445, 60, 955, 405], fill=(bg_r, bg_g, bg_b), outline=(90, 90, 100), width=2)
        for _ in range(7):
            x0 = self.rng.randint(455, 880)
            y0 = self.rng.randint(75, 340)
            w = self.rng.randint(30, 90)
            h = self.rng.randint(25, 70)
            col = (self.rng.randint(0, 255), self.rng.randint(0, 255), self.rng.randint(0, 255))
            d.rectangle([x0, y0, min(950, x0 + w), min(398, y0 + h)], fill=col)
        d.rectangle([455, 70, 760, 104], fill=(0, 0, 0))
        d.text((465, 76), f"LIVE B-ROLL PREVIEW #{self.rng.randint(100,999)}", fill=(255, 255, 255), font=FONT_SM)

        # ---- NUISANCE 3: Animated Sidebar Ad & Scrolling Logs (right: x 975..1260, y 60..405) ----
        ad_col = (self.rng.randint(40, 250), self.rng.randint(40, 250), self.rng.randint(40, 250))
        d.rectangle([975, 60, 1260, 225], fill=ad_col, outline=(255, 255, 255), width=2)
        d.text((990, 88), f"PROMO FLASH #{self.rng.randint(10,99)}!", fill=(10, 10, 10), font=FONT_LG)
        d.text((990, 136), f"Unread Alerts: {self.rng.randint(1,99)}", fill=(20, 20, 20), font=FONT_MD)
        d.rectangle([975, 240, 1260, 405], fill=(12, 16, 22), outline=(55, 65, 80), width=1)
        for idx in range(7):
            c_log = (self.rng.randint(80, 220), self.rng.randint(150, 255), self.rng.randint(80, 220))
            d.text((985, 248 + idx * 21), f"[{s.tick+idx}] telemetry={self.rng.random():.4f}", fill=c_log, font=FONT_SM)

        # ---- ACTION-EFFECTIVE REGION 2: Timeline Panel (bottom: x 20..1260, y 425..700) ----
        d.rounded_rectangle([20, 425, 1260, 700], radius=12, fill=(22, 26, 35), outline=(65, 78, 105), width=2)
        d.text((38, 438), "TIMELINE TRACK V1 / A1 (GOAL: ALIGN PLAYHEAD -> SPLIT -> SAVE)", fill=(165, 195, 235), font=FONT_MD)

        # Track bar
        tx0, tx1, ty0, ty1 = 50, 1230, 495, 635
        d.rectangle([tx0, ty0, tx1, ty1], fill=(38, 52, 78), outline=(90, 120, 175), width=2)
        # Deterministic waveform bars
        for i in range(60):
            bx = tx0 + 10 + i * 19
            bh = int(18 + 32 * abs(math.sin(i * 0.45)))
            d.rectangle([bx, 595 - bh, bx + 10, 595 + bh // 2], fill=(80, 165, 230))

        # Target goal zone indicator (clear shaded green band at 54%..64%)
        gx0 = int(tx0 + 0.54 * (tx1 - tx0))
        gx1 = int(tx0 + 0.64 * (tx1 - tx0))
        d.rectangle([gx0, ty0, gx1, ty1], fill=(24, 92, 56), outline=(70, 255, 145), width=4)
        d.text((gx0 + 6, ty0 - 26), "TARGET CUT", fill=(70, 255, 145), font=FONT_MD)

        # Existing cuts (white vertical razor lines)
        for c in s.cuts:
            cx = int(tx0 + c * (tx1 - tx0))
            d.line([(cx, ty0), (cx, ty1)], fill=(255, 255, 255), width=4)

        # Markers (yellow diamonds at top of track)
        for m in s.markers:
            mx = int(tx0 + m * (tx1 - tx0))
            d.polygon([(mx, ty0 - 14), (mx + 10, ty0 - 2), (mx, ty0 + 10), (mx - 10, ty0 - 2)], fill=(255, 215, 40))

        # Playhead (bright red vertical cursor)
        px = int(tx0 + s.playhead * (tx1 - tx0))
        d.polygon([(px - 12, ty0 - 20), (px + 12, ty0 - 20), (px, ty0)], fill=(255, 65, 65))
        d.line([(px, ty0), (px, ty1 + 18)], fill=(255, 65, 65), width=5)

        # ---- UNEXPECTED MODAL POPUP OVERLAY (when triggered) ----
        if s.popup_active:
            d.rounded_rectangle([180, 170, 880, 490], radius=14, fill=(145, 25, 32), outline=(255, 220, 90), width=5)
            d.text((220, 210), "UNEXPECTED SYSTEM POPUP!", fill=(255, 235, 120), font=FONT_LG)
            d.text((220, 265), s.popup_text, fill=(255, 255, 255), font=FONT_MD)
            d.rounded_rectangle([240, 345, 460, 425], radius=8, fill=(40, 155, 85), outline=(255, 255, 255), width=2)
            d.text((275, 372), "PRESS ESC / SAVE", fill=(255, 255, 255), font=FONT_MD)
            d.rounded_rectangle([520, 345, 760, 425], radius=8, fill=(55, 60, 70), outline=(220, 220, 220), width=2)
            d.text((575, 372), "DO NOT CLICK OK", fill=(255, 180, 180), font=FONT_MD)

        return img
