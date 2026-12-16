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

### Test 3: Freefall Turbo + Kimi K2.7 (`1024×576`, 8s stale window, tab-safety)
- **Execution**: `12 / 12` steps succeeded (`ok: True`, `0` `stale_target`, `0.67–1.83s` think latency).
- **What worked**: Automatically pressed `cmd+t` (preserved active tab), typed `github.com/search?q=stars%3A%3E0&type=repositories&s=stars&o=desc` directly.
- **What failed**: When trying to click a search result link on the `1024×576` frame, Kimi reversed scroll direction (`DY = -300`) and hallucinated `click 180 558` — 18px from the bottom edge, hitting Apple Maps on the macOS Dock.

### Test 4: Freefall Turbo + Gemini 3.5 Flash (`thinkingLevel: "minimal"`)
- **Execution**: `26 / 26` steps succeeded (`ok: True`, `0` `stale_target`, `0` Dock misclicks, `1.8–2.5s/turn`).
- **What failed**: Zero-thinking (`minimal`) detoured via `google.com`, emitted a typo line (`press me return`), lost track after clicking into results, restarted from a new tab at turn 10, and exhausted `max_turns = 12`.

### Test 5: Freefall Turbo + Gemini 3.5 Flash (`thinkingLevel: "low"` + all 8 upgrades)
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
    - **Total**: **`8,630` input tokens + `67` output tokens** (~`2,157` input tokens/turn, **< \$0.002** total cost).

---

## 2. JEPA Goal-Conditioned Attention Router Closed-Loop Benchmark

Measured with `jepa_router/test_closed_loop_kimi.py` against live Moonshot `kimi-k2.7-code-highspeed` on a simulated NLE editing timeline containing continuous background nuisance animations (clock, audio VU meters, preview ticker) + an unexpected modal popup interrupt:

| Mode | Completed? | API Calls | Prompt Tokens | Completion Tokens | Total Tokens | Wall Clock | Local JEPA Overhead |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Full-Screen Stream Baseline | No (`cuts=1, saved=false`) | 25 | 35,100 | 11,857 | 46,957 | 85.76 s | 0.0 ms |
| **JEPA Multi-Crop Router** | **Yes (`cuts=2, saved=true`)** | **5 (-80.0%)** | **4,391 (-87.5%)** | **1,621 (-86.3%)** | **6,012 (-87.2%)** | **13.77 s (6.23×)** | **75.4 ms total (7.51 ms/frame)** |

- **Key architectural finding**: Stacking narrow toolbars and wide timelines onto one padded canvas still bills VLM image tokens for black padding voids (`1,404` tokens/call). Emitting **separate tight `image_url` crops** per active ROI cut prompt tokens to `958` (editing) and `559` (popup interrupt) while improving completion from `0%` to `100%`.
