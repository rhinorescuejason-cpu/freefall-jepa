# Freefall-JEPA

**Battle-tested reliability upgrades, Goal-Conditioned JEPA Vision Router, and real-world macOS benchmarks for [Freefall](https://github.com/walidboulanouar/freefall) desktop agents.**

[English](README.md) | [简体中文](README.zh-CN.md)

[![CI](https://github.com/rhinorescuejason-cpu/freefall-jepa/actions/workflows/ci.yml/badge.svg)](https://github.com/rhinorescuejason-cpu/freefall-jepa/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

📖 **Full M4 Max Benchmark Writeup:** [shortscutai.com/compare/freefall-jepa-vs-gemini-kimi-qwen-vl-macos-benchmarks](https://shortscutai.com/compare/freefall-jepa-vs-gemini-kimi-qwen-vl-macos-benchmarks)  
🔌 **Companion MCP Setup CLI (Glama A, 12+ Models & 9 Clients):** [rhinorescuejason-cpu/freefall-anywhere](https://github.com/rhinorescuejason-cpu/freefall-anywhere)

We stress-tested upstream Freefall live on an **Apple M4 Max (128 GB)** across **Gemini 3.5 Flash**, **Kimi K2.7 (`kimi-k2.7-code-highspeed`)**, and **local Qwen2.5-VL-7B-Instruct-4bit (MLX)** — hit every real-world failure mode (active browser tab hijacking, `1.5s stale_target` click drops on cloud reasoning models, blind typing into the wrong chat window, premature `done`, and 12-turn token burn) — and engineered deterministic fixes plus a lightweight JEPA attention router.

---

## Real-World Benchmark Summary

### 1. Live macOS Desktop Tests (Apple M4 Max, `1920x1080` display)

Task A: *"Open Google Chrome, find the most-starred repository on GitHub, and click into it."*  
Task B: *"Open desktop messaging app, switch to a named chat window, and type & send a greeting."*

| Setup / Model | Capture Size | Latency / Turn | Commands Executed | Task Completion | Measured Token / Cost Impact | Real-World Failure / Result |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Upstream Freefall + Kimi K2.7** *(before)* | `1280×720` | `2.5–8.2s` | Dropped (`via=none`) | **0% (Failed)** | 100% baseline (wasted) | `temperature` HTTP 400 + `1.5s stale_target` rejected almost every cloud click |
| **Local Qwen2.5-VL-7B-4bit** *(LM Studio MLX)* | `1280×720` | **`0.63s` warm** | Repetitive loop | **0% (Failed)** | \$0 API (`5.27 GiB` RAM) | Fast locally, but 7B VLM hijacked active tab (`cmd+l`) and looped on URL typing |
| **Freefall-JEPA + Kimi K2.7** | `1024×576` | `0.67–1.83s` | **12/12 `ok`** (`0 stale`) | Partial | **~36% fewer pixels/frame** | Smart URL planning, 0 tab hijack, 0 stale drops; pixel click drifted to Dock (`y=558`) |
| **Freefall-JEPA + Gemini 3.5 Flash (`minimal`)** | `1024×576` | `1.8–2.5s` | **26/26 `ok`** (`0 stale`) | **0% (Hit 12-turn cap)** | 12 turns burned | Accurate clicks, but zero-thinking lost track mid-task and restarted from Google |
| **Freefall-JEPA + Gemini 3.5 Flash (`low`)** | `1024×576` | `2.2–4.2s` | **11/11 `ok`** (Task A) | **100% Done (3 turns, `18.57s`)** | **~65%–75% fewer tokens** vs 12-turn baseline | Opened fresh tab, jumped straight to GitHub stars search, clicked #1 repo (`build-your-own-x`) |
| **Freefall-JEPA + Gemini 3.5 Flash (`low`)** | `1024×576` | `2.1–4.9s` | **6/6 `ok`** (Task B) | **100% Done (4 turns)** | **`8,630` in / `67` out** *(~\$0.014/run @ \$1.50/1M in)* | Screen barrier verified exact chat window before typing; **0 wrong-window sends** |
| **Freefall-JEPA v0.2 + Spatial Memory + Scroll Breaker** | `1024×576` | `1.6–4.4s` | **40/40 `ok`** *(Boss 3: 3-App Relay)* | **100% Done (9 turns, `35.33s`)** | **`26,722` in / `492` out** *(~\$0.045/run)* | 2 fresh GitHub tabs (`316` & `299` stars, API-verified) → macOS Calculator (`615`, `17`) → Apple Notes card |
| **Freefall-JEPA v0.2.1 (Live Billing-Verified 3-App Demo)** | `1024×576` | `1.6–4.6s` | **60/60 `ok`** *(GitHub + Web Calc + Calc + Notes)* | **100% Done (12 turns, `48.73s`)** | **`39,030` in / `610` out** (**\$0.05 exact live Google AI Studio billing: `\$4.07 → \$4.02`**) | Post-open focus settle + `cmd+a+backspace` replacement + zero duplicate lines; real billing receipt verified |
| **Freefall-JEPA v0.2 (Interactive Web Calc + Deep Recon)** | `1024×576` | `1.6–6.2s` | **36/36 `ok`** *(Boss 1)* / **61/61 `ok`** *(Boss 2)* | **100% Done (`11t / 49.1s` & `15t / 47.5s`)** | **~\$0.05–\$0.07 / run** | Eliminated 20-turn scroll sawtooth via reverse-scroll damping + hard oscillation breaker |

> Pricing calibrated to official Gemini 3.5 Flash paid rates (`\$1.50 / 1M input`, `\$9.00 / 1M output` incl. thinking tokens) and verified directly against Google AI Studio live billing (`\$4.07 → \$4.02 = \$0.05`). Full raw logs: [`benchmarks/MODEL_BENCHMARKS.md`](benchmarks/MODEL_BENCHMARKS.md).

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

## What Freefall-JEPA Upgrades (10 Deterministic Fixes)

Included as a clean, `git apply`-verified patch (`patches/freefall-jepa.patch` + `patches/memory.py`) + 18-case regression suite (`patches/test_local_upgrades.py`):

1. **Browser Tab-Safety Guard (`cmd+l → cmd+t`)**: Hard-rewrites bare `press cmd+l` / `ctrl+l` into `press cmd+t` / `ctrl+t` on fresh tasks unless the prompt explicitly targets the current tab (`current page`, `reload`, `当前页`, etc.).
2. **Cloud-Model Stale Window (`1.5s → 8.0s`) + MAD Pixel Tolerance**: Updates Swift `Safety.swift` / `ClientSession.swift` (`staleMs: 8000`, `radius: 24`) and Python `dispatch.py` (`stale_s=8.0`, mean absolute diff `> 12` instead of exact JPEG byte equality) so cloud reasoning latency (2–6s) stops getting silently dropped as `stale_target`.
3. **Hard Screen-Change Barriers (`open` & Multi-Click)**:
   - After opening any non-browser app (WeChat, Slack, DingTalk, etc.), hard-stops the turn before any `click` / `type` / `press` / `done` so the agent MUST observe the opened app first.
   - Blocks a second `click` in the same turn so sidebar-click + input-click + send can never blindly fire into the wrong chat.
   - Preserves fast 1-turn keyboard navigation (`open Chrome → cmd+t → type URL → return`) for browsers.
4. **Premature-`done` Guard**: Blocks hallucinated `done` if the user asked to type/send text and zero `type` commands have executed yet (while allowing passive reading tasks like *"check messages sent to me"*).
5. **Duplicate Loop Breaker & 2ms Visual Zero-Change Watchdog**: Blocks the 3rd identical consecutive mutating command (allowing `scroll` / arrow keys) and injects causal feedback when a mutating turn causes near-zero screen delta (`< 0.008`).
6. **4-Tier Fuzzy macOS App Name Resolver**: Resolves CN/EN aliases (`微信 → WeChat`, `谷歌浏览器 → Google Chrome`, `钉钉 → DingTalk`, `飞书 → Lark`), spacing/case mismatches (`SlackApp → Slack App`), substrings (`Edge → Microsoft Edge`), and minor typos via `difflib`.
7. **Native `1024px` Capture (`jpegQuality 0.62`) + `gemini_thinking_level = "low"` + Standalone Auto-Env/Proxy**:
   - Shrinks frames inside Swift `Capture.swift` so coordinates remain **1:1 aligned** (saving ~36% pixels natively).
   - Adds `gemini_thinking_level` in `config.toml`, auto-loads `~/.config/freefall/{gemini,kimi}.env`, auto-detects local HTTP proxy (`FREEFALL_LOCAL_PROXY_PORTS`), fixes Kimi `temperature = 1`, adds Chinese high-risk safety keywords (`删除 / 付款 / 转账 / 发邮件 / 下单`), and logs exact per-turn `in/out` tokens.
8. **Recoverable Error Replan**: Distinguishes hard security `deny` (still stops immediately) from recoverable client errors (feeds error back to the brain to replan instead of killing the task on turn 1).
9. **SuperNav-Inspired Structured Desktop Spatial Memory (`patches/memory.py`)**: Inspired by [zju3dv/SuperNav](https://github.com/zju3dv/SuperNav)'s spatial memory for long-horizon agents, maintains a compact structured memory across 20–30+ turns: apps visited, completed milestones, typed queries/URLs, **verified effective click landmarks**, and **visual dead zones** (clicks that caused near-zero screen delta — explicitly avoided on subsequent turns so the agent never loses track or clicks dead pixels repeatedly).
10. **Binary-Search Reverse-Scroll Damper + Hard Scroll-Oscillation Breaker + Sharpened `inspect`**: Clamps oversized `±500..±800` scroll jumps, automatically halves `dy` on direction reversals (binary-search landing instead of overshooting back and forth), hard-blocks scrolling after `>=2` consecutive reversals (forcing `cmd+f` / `cmd+-`), upgrades `inspect` crops to `LANCZOS` + `UnsharpMask`, and adds localized CN/EN `same_app()` equivalence (`Notes ↔ 备忘录`, `Calculator ↔ 计算器`, `System Settings ↔ 系统设置`).

---

## Quick Start

### Option A: Patch Your Upstream Freefall Installation (1 Command)

```bash
git clone https://github.com/walidboulanouar/freefall.git
git clone https://github.com/rhinorescuejason-cpu/freefall-jepa.git

./freefall-jepa/scripts/apply_to_freefall.sh ./freefall

cd freefall
make app        # or: make app-stable (uses local cert so rebuilds keep macOS permissions)
```

Save your Gemini API key securely (never paste keys in config files):
```bash
mkdir -p ~/.config/freefall && umask 077
printf 'export GEMINI_API_KEY="YOUR_KEY"\n' > ~/.config/freefall/gemini.env
chmod 600 ~/.config/freefall/gemini.env
```

Recommended `~/.config/freefall/config.toml`:
```toml
provider = "gemini:gemini-3.5-flash"
decider = "local"
dry_run = false
confirmations = true

max_edge = 1024
jpeg_quality = 62
max_tokens = 2400
max_turns = 30
max_seconds = 300.0
gemini_thinking_level = "low"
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

## License

MIT License — see [LICENSE](LICENSE). Built with gratitude on top of [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall).
