# Freefall-JEPA

**Open-Source Skydive Alternative Upgrade for [Freefall](https://github.com/walidboulanouar/freefall) (macOS): Goal-Conditioned Backward Planning + Dual-Channel JEPA Harness (~80–90% cheaper, `$0.04` for 3 real office tasks), 4-Tier Compute Waterfall, 67 ms Local Fuzzy File Finder, Self-Learning Procedural Memory, and Silent `Option+F` Command Bar.**

[English](README.md) | [简体中文](README.zh-CN.md)

[![CI](https://github.com/rhinorescuejason-cpu/freefall-jepa/actions/workflows/ci.yml/badge.svg)](https://github.com/rhinorescuejason-cpu/freefall-jepa/actions/workflows/ci.yml)
[![GitHub stars](https://img.shields.io/github/stars/rhinorescuejason-cpu/freefall-jepa?style=social)](https://github.com/rhinorescuejason-cpu/freefall-jepa/stargazers)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

📖 **Full M4 Max Benchmark Writeup:** [shortscutai.com/compare/freefall-jepa-vs-gemini-kimi-qwen-vl-macos-benchmarks](https://shortscutai.com/compare/freefall-jepa-vs-gemini-kimi-qwen-vl-macos-benchmarks)  
🔌 **Companion MCP Setup CLI (Glama A, 12+ Models & 9 Clients):** [rhinorescuejason-cpu/freefall-anywhere](https://github.com/rhinorescuejason-cpu/freefall-anywhere)

We stress-tested upstream Freefall live on an **Apple M4 Max (128 GB)** across **Gemini 3.5 Flash / Flash-Lite**, **Kimi K2.7**, and **local Qwen2.5-VL-7B-4bit (MLX)** — and built a **zero-training, model-agnostic Goal-JEPA Harness (`v0.9.1`)** that gives anyone a **Skydive-like `Option+F` desktop agent** at everyday cost (**~$0.02–$0.03** for an 8-milestone 4-app office marathon; **$0.04 billed total** across 3 back-to-back tasks including 67 ms / $0-visual-token local file search + WPS doc writing + 4-app workflow) with **self-growing app memory**.

## Live Demo (3 Back-to-Back Office Tasks · $0.04 Billed Total)

![Freefall-JEPA Option+F Live Demo](docs/demo.gif)

> **What you're seeing:** One live session with `Option+F` — **(1)** 67 ms / `$0`-visual-token fuzzy local file finder (30 matched files), **(2)** opening WPS Office to create a Word doc and draft a 200-word AI article (auto-distilling the app workflow), and **(3)** an 8-milestone, 4-app marathon (5 live GitHub repos + live web calculator `8 → 12` + macOS Calculator auto-clear sum `2,028` + Apple Notes report) in **9 turns / 0 replans**. All 3 tasks combined billed **$0.04 total**.

---

## Real-World Benchmark Summary (Apple M4 Max, `1920×1080`)

### 0. Goal-JEPA Harness `v0.9.1` Evolution (Same 3-App Task & 8-Milestone Marathon)

| Milestone / Live Test (Apple M4 Max) | Visual Turns | Actions | Wall Clock | Tokens (`in / out`) | Cost (Official Gemini 3.5 Rates) | Key Breakthrough |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Same 3-App Task — No Harness (`v0.2.1`)** | 12 turns | 60/60 `ok` | `48.73 s` | `39,030 / 610` | **$0.05 exact** *(live AI Studio: `$4.07→$4.02`)* | Baseline with deterministic desktop guards |
| **Same 3-App Task — Harness Alpha (`3.5-flash`)** | 7 turns | 37/37 `ok` | `35.92 s` | `25,085 / 920` | **~$0.033** `(-34%)` | Turn-0 backward goal compiler + `JEPA-SETTLE` (0 VLM wait turns) |
| **Same 3-App Task — Goal-JEPA `v0.3–v0.9.1` (4-Tier)** | **4 turns** | **30/30 `ok`** | **`28.61 s`** | **`15,228 / 865`** | **`$0.0108`** **`(-78.4% cost, -61% tokens)`** | Backward plan + Experience Playbook + Tier-1 `flash-lite` + `CALC-KEYS` hardware keycodes |
| **8-Milestone Marathon (`v0.9.1`: 5 live GitHub repos + Web Calc `8→12` + Calculator sum `2028` + Notes)** | **9 turns** *(7 fast + 2 primary)* | **100% `ok`** | **~55 s** | `36,530 / 1,662` | **`$0.0313` list / ~$0.01 cached** | `0` escalations, `0` replans, `0` heavy stalls (`1.2–2.3s/turn`), cross-subtask shared notes, bootstrap `cmd+t` guard |
| **Tier-0 Local Fuzzy File Finder (`Option+F`, 30-item Picker Window)** | **0 visual turns** | **1 local op** | **`50–67 ms` warm** | `479–940 / 35–48` *(text gate only)* | **`$0.0002–$0.0004`** *(0 screenshots)* | Bilingual fuzzy walk + macOS Spotlight merge → date-tagged Finder symlink picker (`01_YYYY-MM-DD_...`) |
| **Online Self-Learning + Oral `TEACH` (`v0.8–v0.9.1`)** | **0 turns (`TEACH`)** / **2–5 turns (App)** | Verified | Instant | `~500 text tokens` | **`~$0.0001` (`TEACH`) / `$0.009–$0.03`** | Auto-distills state-conditioned `WHEN → DO; ONCE → STOP` app workflows into `experience.json` |

### 1. Earlier Cross-Model Desktop Baselines (Apple M4 Max, `1920x1080` display)

Task A: *"Open Google Chrome, find the most-starred repository on GitHub, and click into it."*  
Task B: *"Open desktop messaging app, switch to a named chat window, and type & send a greeting."*

| Setup / Model | Capture Size | Latency / Turn | Commands Executed | Task Completion | Measured Token / Cost Impact | Real-World Failure / Result |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Upstream Freefall + Kimi K2.7** *(before)* | `1280×720` | `2.5–8.2s` | Dropped (`via=none`) | **0% (Failed)** | 100% baseline (wasted) | `temperature` HTTP 400 + `1.5s stale_target` rejected almost every cloud click |
| **Local Qwen2.5-VL-7B-4bit** *(LM Studio MLX)* | `1280×720` | **`0.63s` warm** | Repetitive loop | **0% (Failed)** | $0 API (`5.27 GiB` RAM) | Fast locally, but 7B VLM hijacked active tab (`cmd+l`) and looped on URL typing |
| **Freefall-JEPA + Kimi K2.7** | `1024×576` | `0.67–1.83s` | **12/12 `ok`** (`0 stale`) | Partial | **~36% fewer pixels/frame** | Smart URL planning, 0 tab hijack, 0 stale drops; pixel click drifted to Dock (`y=558`) |
| **Freefall-JEPA + Gemini 3.5 Flash (`minimal`)** | `1024×576` | `1.8–2.5s` | **26/26 `ok`** (`0 stale`) | **0% (Hit 12-turn cap)** | 12 turns burned | Accurate clicks, but zero-thinking lost track mid-task and restarted from Google |
| **Freefall-JEPA + Gemini 3.5 Flash (`low`)** | `1024×576` | `2.2–4.2s` | **11/11 `ok`** (Task A) | **100% Done (3 turns, `18.57s`)** | **~65%–75% fewer tokens** vs 12-turn baseline | Opened fresh tab, jumped straight to GitHub stars search, clicked #1 repo (`build-your-own-x`) |
| **Freefall-JEPA + Gemini 3.5 Flash (`low`)** | `1024×576` | `2.1–4.9s` | **6/6 `ok`** (Task B) | **100% Done (4 turns)** | **`8,630` in / `67` out** *(~$0.014/run @ $1.50/1M in)* | Screen barrier verified exact chat window before typing; **0 wrong-window sends** |
| **Freefall-JEPA v0.2 + Spatial Memory + Scroll Breaker** | `1024×576` | `1.6–4.4s` | **40/40 `ok`** *(Boss 3: 3-App Relay)* | **100% Done (9 turns, `35.33s`)** | **`26,722` in / `492` out** *(~$0.045/run)* | 2 fresh GitHub tabs (`316` & `299` stars, API-verified) → macOS Calculator (`615`, `17`) → Apple Notes card |

> Pricing calibrated to official Gemini 3.5 Flash (`$1.50 / 1M` in, `$9.00 / 1M` out) & Gemini 3.5 Flash-Lite (`$0.30 / 1M` in, `$2.50 / 1M` out) paid rates and cross-checked against live Google AI Studio billing (`$4.07 → $4.02 = $0.05`). Full raw logs: [`benchmarks/MODEL_BENCHMARKS.md`](benchmarks/MODEL_BENCHMARKS.md).

---

### 2. Goal-Conditioned JEPA Attention Router (Live Kimi API Closed-Loop Benchmark)

Inspired by [INTACT-JEPA (`zju3dv/INTACT-JEPA`)](https://github.com/zju3dv/INTACT-JEPA)-style goal-conditioned latent dynamics, `jepa_router/` runs locally in **7.51 ms/frame** (pure NumPy + Pillow, zero GPU required) to suppress background nuisance animations (clocks, live meters, scrolling tickers) and crop only goal-relevant regions + unexpected modal popups before calling a VLM:

![Closed-Loop Storyboard](benchmarks/closed_loop_storyboard.png)

| Metric (Live Kimi `kimi-k2.7-code-highspeed` Closed-Loop) | Full-Screen Stream Baseline | **JEPA Goal-Conditioned Multi-Crop** | Improvement |
| :--- | :---: | :---: | :---: |
| **150-Frame Action Recall** | — | **30 / 30 (100.0%)** | Perfect wakeup |
| **150-Frame Nuisance False Positives** | 115 / 115 (100.0% pixel diff) | **0 / 115 (0.0%)** | **-100% noise wakeups** |
| **Local Router Overhead** | 0 ms | **7.51 ms / frame** | Real-time on CPU |
| **Task Completion (Edit + Unexpected Popup)** | Failed (`cuts=1, saved=false`) | **100% Completed (`cuts=2, saved=true`)** | Solved |
| **VLM API Calls** | 25 calls | **5 calls** | **-80.0%** |
| **Prompt Tokens** | 35,100 | **4,391** | **-87.5%** |
| **Total Tokens** | 46,957 | **6,012** | **-87.2%** |
| **Wall-Clock Time** | 85.76 s | **13.77 s** | **6.23× faster** |

> Exact reproducible JSON trace: [`benchmarks/closed_loop_results.json`](benchmarks/closed_loop_results.json).

---

## What Freefall-JEPA `v0.9.1` Upgrades (Full Goal-JEPA Harness + 56-Test Suite)

Included as a clean `git apply`-verified patch (`patches/freefall-jepa.patch`) + 5 drop-in brain modules (`harness.py`, `blackboard.py`, `experience.py`, `file_finder.py`, `memory.py`) + 56-case regression suite (`patches/test_local_upgrades.py`):

### New in `v0.9.1` — Hardened Low-Latency Stability (`9-Turn / $0.0313` Marathon)
- **Fast Execution Default**: `harness_heavy_thinking_level` defaults to `""` (opt-in) so execution turns stay on 1.2–3s `flash-lite` + `flash[low]` instead of triggering 10–27s `high`-thinking stalls.
- **Interrupt Immunity**: User-interrupted turns (`interrupted`) are fully exempt from `JEPA-GATE zero_effect`, `stall_turns`, `dead_zones`, and replanning fuses.
- **Zero-False-Positive Replanning**: Typing small digits/URLs no longer increments `stall_turns`; `note` writes, milestone advances, and settled `JEPA-SETTLE` navigations immediately clear `stall_turns`; `visual_stall` threshold raised from `2 → 3`.
- **Bootstrap `cmd+t` Guarantee**: `sanitize_bootstrap_actions` automatically injects `press cmd+t` before `type "https://..."` whenever omitted by the planner.
- **Shared Run Notes & Clean-Prompt `$0` Fast-Pass**: Run-scoped `_run_notes` survive `task add`/`task activate` switches; self-contained structured URL prompts bypass `INTENT-GATE` at `$0` with zero prompt rewriting or unrelated blackboard leakage.

### Core `v0.9.x` — Universal Goal-JEPA Desktop Control Layer
- **Goal-Conditioned Backward Planning + 4-Tier Compute Waterfall (`patches/harness.py`)**:
  - **Turn-0 Backward Compiler (0 image tokens)**: Compiles optimal shortest-path milestones (up to 20 milestones / 100 turns + `$0.50` USD safety cap) from the terminal end-state with explicit risk checkpoints and strictly whitelisted safe browser bootstrap navigation.
  - **4-Tier Waterfall**: **Tier 0** (local CPU `$0`: fuzzy file finder, `JEPA-SETTLE` visual settle wait, `CALC-KEYS` macOS hardware keycode expansion, deterministic guards) → **Tier 1** (`gemini-3.5-flash-lite` `$0.30/1M`) for routine page reads / calculator / Notes → **Tier 2** (`gemini-3.5-flash [low]`) for dynamic web interaction → **Tier 3** (`gemini-3.5-flash [high]`) strictly for planning, obstacle re-planning, and stuck recovery.
- **Dual-Channel Conversational Noise Gate + `SessionBlackboard` + Online `TEACH` (`patches/blackboard.py`)**:
  - Filters ambient chatter with 0 screenshots and 0 desktop actions; extracts clean tasks buried inside casual speech; resolves cross-turn references (*"add those two numbers"*) from compact O(1) verified facts persisted across turns (30-min sliding TTL).
  - Say *"Remember: in App X, when Y happens do Z"* to save a reusable state-conditioned rule at `$0.0001` (0 visual turns).
- **Closed-Loop Multi-Stage MPC Re-Planner + Strategy Tabu Memory (`patches/harness.py`, `loop.py`)**:
  - On obstacles (unexpected popups, `URL-LOOP-BREAKER` redirect loops, visual stalls, or scroll/loop breakers), cancels the obsolete plan, rewrites the top-level task cleanly, blacklists failed strategies from earlier stages so the next stage pivots to a genuinely different UI path (e.g., Search bar + Filters), and safely pauses (`ask_user` + Blackboard checkpoint) on CAPTCHAs / login walls / 2FA.
- **Tier-0 Local Fuzzy File Finder + Interactive 30-Item Finder Picker (`patches/file_finder.py`)**:
  - Merges Desktop/Downloads/Documents walk + macOS Spotlight (`mdfind`) in **50–67 ms at $0 visual tokens**, opening either the exact folder, highlighting a single file (`open -R`), or popping a clean date-tagged Finder symlink picker window (`~/Library/Caches/Freefall/搜索结果/01_YYYY-MM-DD_...`) for Spacebar QuickLook preview & double-click without ever touching original files.
- **State-Conditioned Auto-Distilled Procedural Memory (`patches/experience.py`, `memory.py`)**:
  - After any unfamiliar third-party app succeeds, distills sanitized verified clicks & shortcuts (zero private user text) into `WHEN <state> -> DO <action>; ONCE <target state> -> STOP` rules in `~/.config/freefall/experience.json` so Run #2 skips trial-and-error.
- **Silent Office `Option+F` Centered Floating Command Bar + Sleep/Wake Recovery (`app/Sources/FreefallApp/`)**:
  - Press **`Option+F`** from any app to summon a Spotlight-style 580px centered floating text bar (auto-focused, hidden from screen capture, auto-dismisses on submit/Esc); fixed long-task popover height overflow (`ScrollView` maxHeight 200px); added macOS sleep/wake/unlock automatic `ScreenCaptureKit` reconnect + Python `STALE-CAPTURE-GUARD` frozen-frame breaker.

### Core Deterministic Desktop Reliability Guards (`v0.1–v0.2.1`)
1. **Browser Tab-Safety Guard (`cmd+l → cmd+t`)** & **Cloud Stale Window (`1.5s → 8.0s/16s` + MAD tolerance)**.
2. **Hard Screen-Change Barriers (`open` & Multi-Click)** & **Premature-`done` Guard** (per-app typing verification).
3. **Duplicate Loop Breaker**, **`URL-LOOP-BREAKER`**, **2ms Visual Watchdog**, & **Binary-Search Reverse-Scroll Damper / Breaker**.
4. **4-Tier Fuzzy macOS App Name Resolver** + space/CN/EN `same_app()` equivalence (`wpsoffice ↔ WPS Office`, `Notes ↔ 备忘录`).
5. **Native `1024px` Capture (`jpegQuality 0.62`)**, **`CALC-KEYS` Hardware Keycodes** (fixes macOS Calculator Unicode paste bug), **Structured Desktop Spatial Memory (`patches/memory.py`)**, and **Standalone Auto-Env/Proxy**.

---

## Quick Start

### Option A: Patch Your Upstream Freefall Installation (1 Command)

```bash
git clone https://github.com/walidboulanouar/freefall.git
git clone https://github.com/rhinorescuejason-cpu/freefall-jepa.git

./freefall-jepa/scripts/apply_to_freefall.sh ./freefall

cd freefall
FREEFALL_LOCAL_SIGN=1 app/scripts/bundle.sh   # stable local cert so macOS keeps TCC permissions across rebuilds
```

Save your Gemini API key securely (never paste keys in config files):
```bash
mkdir -p ~/.config/freefall && umask 077
printf 'export GEMINI_API_KEY="YOUR_KEY"\n' > ~/.config/freefall/gemini.env
chmod 600 ~/.config/freefall/gemini.env
```

Recommended `~/.config/freefall/config.toml` (`v0.9.1` Fast-Stable Goal-JEPA Harness):
```toml
provider = "gemini:gemini-3.5-flash"
decider = "local"
dry_run = false
confirmations = true

max_edge = 1024
jpeg_quality = 62
max_tokens = 2400
max_turns = 100
max_seconds = 900.0
gemini_thinking_level = "low"

harness = true
harness_intent_gate = true
harness_replan = true
harness_max_usd = 0.50
harness_fast_provider = "gemini:gemini-3.5-flash-lite"
# Opt-in Tier-3 heavy thinking ("high"); leave empty for fast 1.2-3s turns:
harness_heavy_thinking_level = ""
```

### Option B: Run the Standalone JEPA Attention Router & Live Proxy

```bash
pip install -e ".[dev]"
pytest -v

# Start the OpenAI-compatible JEPA Vision Proxy (e.g. upstream Kimi)
python3 jepa_router/jepa_proxy.py --upstream https://api.moonshot.cn/v1 --port 8799
```

---

## Hard-Won Engineering Lessons (Avoid These Traps!)

1. **NEVER resize screenshots inside an external proxy behind Freefall's back**: Freefall maps returned `(x, y)` clicks against its own captured `shotW × shotH`. Shrinking `1024 → 800` inside a proxy shifts every click ~22% up-left. Always resize natively inside `Capture.swift`.
2. **macOS ad-hoc rebuilds invalidate TCC silently**: After `make app`, merely toggling Screen Recording / Accessibility OFF→ON in macOS System Settings often keeps the stale code-signature hash. Either click **`-` to remove and `+` to re-add** `Freefall.app`, or use `make app-stable`.
3. **Why `thinkingLevel: "low"` beats `"minimal"` on Gemini Flash**: `minimal` saves ~1s/turn but loses task tracking and burns 12 turns failing; `low` finishes in 3–4 turns and cuts **total task tokens by 65%–75%**.
4. **Why 7B local VLMs aren't enough yet for complex GUI control**: On an Apple M4 Max (128 GB), `Qwen2.5-VL-7B-4bit` runs at an impressive `627ms`/turn for \$0, but lacks the spatial discipline to avoid tab hijacks and action loops on multi-step browser tasks.

---

## Support

If `freefall-jepa` saved you time or API tokens, please consider giving it a ⭐ on [GitHub](https://github.com/rhinorescuejason-cpu/freefall-jepa) — it helps others discover the project!

## License

MIT License — see [LICENSE](LICENSE). Built with gratitude on top of [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall).
