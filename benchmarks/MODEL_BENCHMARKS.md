# Real-World Model Benchmarks (Apple M4 Max 128 GB, macOS)

All numbers below were measured directly on an **Apple M4 Max (128 GB unified memory, `1920×1080` main display)** running live Freefall desktop sessions and live Kimi/Gemini APIs (2026-12-16).

---

## 1. Live Desktop End-to-End Tests

### Test 1: Upstream Freefall + Kimi K2.7 (`kimi-k2.7-code-highspeed`)
- **Initial blocker**: Moonshot Kimi rejects `temperature != 1` with HTTP 400 (`fixed in openai_compatible.py`).
- **Second blocker**: Kimi's internal reasoning latency (`2.5–8.2s`) exceeded Freefall's hardcoded `1500ms` `staleMs` cutoff (`Safety.swift` & `dispatch.py`), rejecting nearly every click with `status=failed, ok=False, via=none`.
- **Result**: `0%` completion before upgrades.

### Test 2: Local `Qwen2.5-VL-7B-Instruct-4bit` (LM Studio MLX on M4 Max)
- **Footprint**: `5.27 GiB` RAM, `627 ms` warm inference latency, `$0` API cost.
- **Behavior**: Fast responses, but immediately pressed `cmd+l` on the user's active browser tab (overwriting existing work) and entered a repetitive `type` loop without reaching the target repository.
- **Takeaway**: 7B quantized VLMs are great for fast local routing/classification, but unreliable for multi-step desktop grounding without stronger planning.

### Test 3: Freefall-JEPA + Kimi K2.7 (`1024×576`, 8s stale window, tab-safety)
- **Execution**: `12 / 12` steps succeeded (`ok: True`, `0` `stale_target`, `0.67–1.83s` think latency).
- **What worked**: Automatically pressed `cmd+t` (preserved active tab), typed `github.com/search?q=stars%3A%3E0&type=repositories&s=stars&o=desc` directly.
- **What failed**: When trying to click a search result link on the `1024×576` frame, Kimi reversed scroll direction (`DY = -300`) and hallucinated `click 180 558` — 18px from the bottom edge, hitting Apple Maps on the macOS Dock.

### Test 4: Freefall-JEPA + Gemini 3.5 Flash (`thinkingLevel: "minimal"`)
- **Execution**: `26 / 26` steps succeeded (`ok: True`, `0` `stale_target`, `0` Dock misclicks, `1.8–2.5s/turn`).
- **What failed**: Zero-thinking (`minimal`) detoured via `google.com`, emitted a typo line (`press me return`), lost track after clicking into results, restarted from a new tab at turn 10, and exhausted `max_turns = 12`.

### Test 5: Freefall-JEPA + Gemini 3.5 Flash (`thinkingLevel: "low"` + all 8 upgrades)
- **Task A (Browser: GitHub most-starred repo)**:
  - **Turns**: **3 turns** (`11 / 11` steps `ok: True`, `18.57s` total wall clock).
  - **Trajectory**:
    1. Turn 1: `open "Google Chrome"` → `wait 500` → `press cmd+t` → `type "https://github.com/search?q=stars%3A%3E1&s=stars&o=desc"` → `press return`
    2. Turn 2: Focus & load GitHub stars search
    3. Turn 3: `click 286 216 left` → `done "Found and opened codecrafters-io/build-your-own-x"`
  - **Token Savings vs 12-turn baseline**: `3 turns` vs `12 turns` = **-75% image/context requests**, **~65%–70% net cost reduction** even after accounting for `low` thinking tokens.
- **Task B (Desktop Messaging App: switch chat & send greeting)**:
  - **Turns**: **4 turns** (`ok: True`, `0` wrong-window sends thanks to the `open` + multi-click hard barriers).
  - **Exact Measured Tokens**:
    - Turn 1: `in=2,133 / out=13` (`open` + `wait`)
    - Turn 2: `in=2,150 / out=8` (`click` target chat in sidebar, stopped to verify)
    - Turn 3: `in=2,161 / out=18` (`click` input + `type` + `press return`)
    - Turn 4: `in=2,186 / out=28` (`done`)
    - **Total**: **`8,630` input tokens + `67` output tokens** (~`2,157` input tokens/turn, **~$0.014** at Gemini 3.5 Flash `$1.50 / 1M` input & `$9.00 / 1M` output incl. thinking).

### Test 6: Long-Horizon Multi-App Boss Suite (Freefall-JEPA v0.2 / v0.2.1 + Spatial Memory + Scroll Damper & Breaker)
All multi-app stress tests ran live on **Apple M4 Max (`1024×576`, `gemini:gemini-3.5-flash` `thinkingLevel: "low"`, `max_turns = 30`)**. USD costs below are calibrated to official Gemini 3.5 Flash pricing (`$1.50 / 1M` input, `$9.00 / 1M` output incl. thinking tokens) and cross-checked against live Google AI Studio Billing:

| Boss Test | Workflow Tested | Before Scroll Damper/Breaker | **After v0.2 / v0.2.1 Upgrades** | Measured Tokens & Real Cost |
| :--- | :--- | :--- | :--- | :--- |
| **Boss 1 (3-App Relay)** | Chrome interactive Voiceover Calculator (read default → increase volume → read updated) → macOS Calculator arithmetic → Apple Notes 4-line summary | Failed (`max_turns = 30`, 20 turns stuck in `±300/±500/±800` scroll sawtooth) | **100% Done** (`11 turns / 36/36 ok / 49.1s`; hands-off repeat with live `SCROLL-DAMP` & `SCROLL-BREAKER` intervention: `25 turns / 63/63 ok / 90.9s`) | `32,603 in / 462 out` (~$0.05) |
| **Boss 2 (5-Step Web Recon)** | Open site → Skills category filter → Tools pricing lookup (2 tools) → Apple Notes structured comparison | — | **100% Done** (`15 turns / 61/61 ok / 47.54s`) | ~`43K in / 1.1K out` (~$0.07) |
| **Boss 3 (Dual-Tab GitHub + Calc + Notes)** | Open 2 fresh GitHub repo tabs (`zju3dv/SuperNav` & `zju3dv/SADL`) → read live Stars (`316`, `299`) → macOS Calculator sum (`615`) & diff (`17`) → Apple Notes synthesis card | — | **100% Done** (`9 turns / 40/40 ok / 35.33s`, 100% digit-for-digit API verified) | **`26,722 in / 492 out` (~$0.045)** |
| **Live Billing-Verified Demo (v0.2.1)** | Open `freefall-jepa` GitHub tab → open ShortsCutAI Astra Cost Calculator (`8 → 10` eps: `$76→$95` vs `$41.84→$52.30`) → macOS Calculator (`$42.70/mo`) → Apple Notes 4-line card | — | **100% Done** (`12 turns / 60/60 ok / 48.73s`, 0 wasted focus turns, 0 duplicate lines) | **`39,030 in / 610 out` — exact `$0.05` deducted on live Google AI Studio Billing (`$4.07 → $4.02`)** |

- **Why Boss 1 went from 30-turn failure → 11-turn pass**: Adding **binary-search reverse-scroll damping** (halving reverse `dy` after an overshoot + clamping wild `±500..±800` jumps) plus a **hard scroll-oscillation breaker** (blocking further scrolls after `>=2` reversals and forcing `cmd+f` / `cmd+-`) plus **keyboard-direct macOS Calculator input** eliminated the long-page scroll sawtooth completely.

### Test 7: Goal-JEPA Harness `v0.3–v0.9.1` Live Evolution (4-Tier Waterfall, 8-Milestone Marathon, Tier-0 Local File Finder, & Self-Learning)

| Live Test (Apple M4 Max, `1024×576`) | Visual Turns | Actions | Wall Clock | Tokens (`in / out`) | Est. / Actual Cost | Notes |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Same 3-App Task (`v0.2.1`, no Harness)** | 12 | 60/60 `ok` | `48.73 s` | `39,030 / 610` | **$0.05 exact** *(AI Studio `$4.07→$4.02`)* | Baseline |
| **Same 3-App Task (`v0.3-alpha`, `3.5-flash`)** | 7 | 37/37 `ok` | `35.92 s` | `25,085 / 920` | **~$0.033** `(-34%)` | Turn-0 backward plan + `JEPA-SETTLE` |
| **Same 3-App Task (`v0.3–v0.9.1`, 4-Tier `flash-lite`)** | **4** | **30/30 `ok`** | **`28.61 s`** | **`15,228 / 865`** | **`$0.0108`** **`(-78.4% cost)`** | `CALC-KEYS` hardware keycodes (`42.7` on Calculator), 0 visual primary turns |
| **Boss 4: 8-Milestone Marathon (`v0.3`, 5 live `zju3dv` repos + Web Calc `8→12` + Calc sum `1755` + CN Notes)** | **10** | **100% `ok`** | **~68 s** | `39,027 / 1,294` | **$0.045 list / ~$0.01–0.015 cached** | All 5 live repos + sum (`316+312+104+58+965=1755`) 100% API verified; 30-note memory fixed eviction bug |
| **Boss 4: 8-Milestone Marathon (`v0.9.1`, fast-stable default)** | **9** *(7 fast + 2 primary)* | **100% `ok`** | **~55 s** | `36,530 / 1,662` | **`$0.0313` list / ~$0.01 cached** | `0` escalations, `0` replans, `0` heavy stalls (`1.2–2.3s/turn`); live sum `316+341+113+58+1200=2028` + ShortsCutAI `$114.00/$62.76` |
| **GitHub Weekly Trending Top 3 → Notes (`v0.6` 3-Tier)** | **5** | **100% `ok`** | **~40 s** | `17,112 / 711` | **`$0.0259`** | `primary` for live web read (`3t`) + auto-downshift to `fast` `flash-lite` for Notes (`1.6s`) |
| **Tier-0 Local Fuzzy File Finder (`v0.7`, 30-Item Picker Window)** | **0 visual** | **1 local op** | **`50–67 ms` warm** | `479–940 / 35–48` *(text gate)* | **`$0.0002–$0.0004`** | Zero screenshots sent; bilingual fuzzy walk + `mdfind` Spotlight merge |
| **Unfamiliar App Self-Learning (`v0.8–v0.9.1`, WPS Office)** | **5–7** | **100% `ok`** | **~35 s** | `21,747 / 286` | **`$0.033`** | Automatically distilled verified clicks into `experience.json` (`EXPERIENCE-LEARNED`) |

---

## 2. JEPA Goal-Conditioned Attention Router Closed-Loop Benchmark

Measured with `jepa_router/test_closed_loop_kimi.py` against live Moonshot `kimi-k2.7-code-highspeed` on a simulated NLE editing timeline containing continuous background nuisance animations (clock, audio VU meters, preview ticker) + an unexpected modal popup interrupt:

| Mode | Completed? | API Calls | Prompt Tokens | Completion Tokens | Total Tokens | Wall Clock | Local JEPA Overhead |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Full-Screen Stream Baseline | No (`cuts=1, saved=false`) | 25 | 35,100 | 11,857 | 46,957 | 85.76 s | 0.0 ms |
| **JEPA Multi-Crop Router** | **Yes (`cuts=2, saved=true`)** | **5 (-80.0%)** | **4,391 (-87.5%)** | **1,621 (-86.3%)** | **6,012 (-87.2%)** | **13.77 s (6.23×)** | **75.4 ms total (7.51 ms/frame)** |

- **Key architectural finding**: Stacking narrow toolbars and wide timelines onto one padded canvas still bills VLM image tokens for black padding voids (`1,404` tokens/call). Emitting **separate tight `image_url` crops** per active ROI cut prompt tokens to `958` (editing) and `559` (popup interrupt) while improving completion from `0%` to `100%`.
