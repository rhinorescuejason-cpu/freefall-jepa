# Freefall-JEPA（Goal-JEPA 通用桌面控制层 + 四级算力瀑布 + `Option+F` 静音悬浮窗）

**面向 [Freefall](https://github.com/walidboulanouar/freefall) macOS 桌面智能体的「终点反推 Goal-JEPA Harness (`v0.9.1`)」：四级算力瀑布（`$0.05 → $0.0108`）、9 轮 `$0.0313`（缓存实付约 `$0.01`）跑通 8 里程碑马拉松、双通道噪点门控 + 跨轮黑板、多段闭环动态重规划、67ms/$0 视觉 Token 本地模糊找文件、状态条件自学习记忆，以及办公室静音 `Option+F` 屏幕正中悬浮命令框。**

[English](README.md) | [简体中文](README.zh-CN.md)

[![CI](https://github.com/rhinorescuejason-cpu/freefall-jepa/actions/workflows/ci.yml/badge.svg)](https://github.com/rhinorescuejason-cpu/freefall-jepa/actions/workflows/ci.yml)
[![GitHub stars](https://img.shields.io/github/stars/rhinorescuejason-cpu/freefall-jepa?style=social)](https://github.com/rhinorescuejason-cpu/freefall-jepa/stargazers)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

📖 **完整 M4 Max 实测对比文章：** [shortscutai.com/compare/freefall-jepa-vs-gemini-kimi-qwen-vl-macos-benchmarks](https://shortscutai.com/compare/freefall-jepa-vs-gemini-kimi-qwen-vl-macos-benchmarks)  
🔌 **配套多模型 MCP 配置工具（Glama A 级）：** [rhinorescuejason-cpu/freefall-anywhere](https://github.com/rhinorescuejason-cpu/freefall-anywhere)

我们在 **Apple M4 Max（128 GB 统一内存）** 上从零打磨出这套**免训练、不绑定特定模型**的桌面控制层，让普通人也能用上**高性价比的类 Skydive 桌面 Agent**（`Option+F` 一键悬浮直控）：8 里程碑跨 4 应用办公长任务实测仅 **9 轮 / 约 `$0.03`**（连跑本地秒搜文件 + WPS 写文档 + 4 应用长任务实扣仅 **`$0.04`**），跑完还会自动沉淀软件操作经验，**越用越熟、越用越省**。

## 真实实机演示（3 连办公任务实测 · 总计实扣仅 `$0.04`）

![Freefall-JEPA 真实桌面演示](docs/demo.gif)

> **演示全流程：** 一次连贯实战，全程 `Option+F` 悬浮直控 —— **① 本地秒搜模糊文件**（67ms / 0 视觉 Token / 弹出 30 项候选窗）→ **② WPS 新建 Word 自动写完 200 字 AI 文章**（自动蒸馏软件经验，越用越熟）→ **③ 跨 4 应用 8 里程碑长任务**（连查 5 个实时 GitHub 仓库 + 修改在线计算器表单 `8 → 12` 集 + 苹果计算器自动清零汇总 `2,028` + 备忘录输出完整中文报告，**9 轮 0 重规划**）。3 个完整办公任务实扣总计仅 **`$0.04`**。

---

## 真实实测数据汇总（Apple M4 Max，`1920×1080` 桌面）

### 0. Goal-JEPA Harness `v0.9.1` 核心演进实测（同任务对比 & 8 里程碑马拉松）

| 测试场景（Apple M4 Max 实机） | 视觉轮次 | 动作数 | 总耗时 | Token (`输入 / 输出`) | 实测成本（Gemini 3.5 官方价） | 核心突破 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **同款 3 应用接力 — 无 Harness (`v0.2.1`)** | 12 轮 | 60/60 `ok` | `48.73 s` | `39,030 / 610` | **$0.05 实扣** *(Google 账单 `$4.07→$4.02`)* | 基础确定性桌面护栏基线 |
| **同款 3 应用接力 — Harness Alpha (`3.5-flash`)** | 7 轮 | 37/37 `ok` | `35.92 s` | `25,085 / 920` | **约 $0.033** `(-34%)` | Turn-0 零图终点反推 + `JEPA-SETTLE`（0 Token 等页面加载） |
| **同款 3 应用接力 — Goal-JEPA `v0.3–v0.9.1`（四级路由）** | **4 轮** | **30/30 `ok`** | **`28.61 s`** | **`15,228 / 865`** | **`$0.0108`** **`(省 78.4% 费用 / 省 61% Token)`** | 终点反推 + 经验库 + Tier-1 `flash-lite` + `CALC-KEYS` 硬件键码 |
| **8 里程碑马拉松（`v0.9.1`：5 个实时 GitHub 仓 + 网页计算器 `8→12` + 苹果计算器 `2028` + 备忘录）** | **9 轮** *(7 轻 + 2 主)* | **100% `ok`** | **约 55 s** | `36,530 / 1,662` | **`$0.0313` 标价 / 约 `$0.01` 缓存实付** | `0` 次升级、`0` 次误重规划、单轮 `1.2–2.3s` 极速推进、跨子任务共享笔记、Bootstrap 强补 `cmd+t` |
| **Tier-0 本地模糊找文件（`Option+F` + 30 项访达点选窗）** | **0 视觉轮** | **本地 1 步** | **`50–67 ms` 热缓存** | `479–940 / 35–48` *(仅纯文本门控)* | **`$0.0002–$0.0004`** *(约 0.2 分钱，0 截屏)* | 桌面/下载/文档 + Spotlight 全盘双引擎合并，弹出带日期编号软链接窗（空格秒预览） |
| **陌生软件自学习 + 口语在线教学 `TEACH` (`v0.8–v0.9.1`)** | **0 轮 (`TEACH`)** / **2–5 轮** | 实时生效 | 毫秒级 | `约 500 纯文本 Token` | **`约 $0.0001` (`TEACH`) / `$0.009–$0.03`** | 自动蒸馏 `WHEN 状态 → 动作; ONCE 目标出现 → 停手` 写入 `experience.json` |

### 1. 早期跨模型桌面基线对比（Apple M4 Max）

- **任务 A**：*「帮我在 Google 浏览器找到 GitHub star 最多的项目并点进去」*
- **任务 B**：*「打开桌面聊天软件，切到指定联系人窗口并打字发送问候」*

| 方案 / 模型 | 截屏尺寸 | 单轮耗时 | 执行命中率 | 任务完成率 | 实测 Token / 成本变化 | 实测现象与根因 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **原版 Freefall + Kimi K2.7** *(升级前)* | `1280×720` | `2.5–8.2s` | 大量失败 (`via=none`) | **0%（失败）** | 100% 基准（白烧） | `temperature` HTTP 400 + 原版 `1.5s stale_target` 把云端点击全杀掉 |
| **本地 Qwen2.5-VL-7B-4bit** *(LM Studio MLX)* | `1280×720` | **`0.63s` 热启动** | 陷入重复循环 | **0%（失败）** | $0 API（占 `5.27 GiB` 内存） | 本地极快，但 7B 小模型直接用 `cmd+l` 覆盖用户当前页并在地址栏死循环 |
| **Freefall-JEPA + Kimi K2.7** | `1024×576` | `0.67–1.83s` | **12/12 `ok`**（0 误杀） | 部分完成 | **单帧像素直降 36%** | 规划聪明（直拼 GitHub 榜单 URL），0 覆盖原页；但网页像素点击偏到 Dock（`y=558`） |
| **Freefall-JEPA + Gemini 3.5 Flash (`minimal`)** | `1024×576` | `1.8–2.5s` | **26/26 `ok`**（0 误杀） | **0%（跑满 12 轮）** | 跑满 12 轮 | 点击准很多，但零思考模式中途迷路重开标签页，耗光 12 轮 |
| **Freefall-JEPA + Gemini 3.5 Flash (`low` 轻思考)** | `1024×576` | `2.2–4.2s` | **11/11 `ok`**（任务 A） | **100% 完成（3 轮 / `18.57s`）** | **总 Token 节省约 65%–75%**（对比 12 轮） | 新开标签页直达 GitHub 榜单，第 3 轮精准点进第一名 `build-your-own-x` |
| **Freefall-JEPA + Gemini 3.5 Flash (`low` 轻思考)** | `1024×576` | `2.1–4.9s` | **6/6 `ok`**（任务 B） | **100% 完成（4 轮）** | **精确 `8,630` 输入 / `67` 输出** *(约 $0.014/次，约 ¥0.10)* | 屏幕硬屏障强制确认窗口正确后再打字发送，**0 错发** |
| **Freefall-JEPA v0.2（魔王 3：双标签+计算器+备忘录）** | `1024×576` | `1.6–4.4s` | **40/40 `ok`** | **100% 完成（9 轮 / `35.33s`）** | **精确 `26,722` 输入 / `492` 输出** *(约 $0.045/次)* | 双新标签实时查 GitHub Star（316/299）→ 苹果计算器（615/17）→ 苹果备忘录卡片，100% API 验真 |

> 费用均已按 Gemini 3.5 Flash（`$1.50/$9.00`）与 Flash-Lite（`$0.30/$2.50`）官方付费价校准，并与 Google AI Studio 实扣余额（`$4.07 → $4.02 = $0.05`）核对一致。完整明细见：[`benchmarks/MODEL_BENCHMARKS.md`](benchmarks/MODEL_BENCHMARKS.md)。

---

### 2. JEPA 目标导向视觉注意力路由器（Kimi API 真实闭环压测）

受 INTACT-JEPA 启发，`jepa_router/` 在纯 CPU 上仅需 **7.51 ms/帧**（纯 NumPy + Pillow，无需 GPU），自动屏蔽屏幕上的无关动态干扰（时钟、电平表、滚动条），只在目标状态真实变化或突发弹窗中断时，裁剪精确 ROI 区域发给大模型：

![闭环对比分镜图](benchmarks/closed_loop_storyboard.png)

| 指标（Kimi `kimi-k2.7-code-highspeed` 真实闭环） | 全屏视频流基线 | **JEPA 目标多区域裁剪** | 提升幅度 |
| :--- | :---: | :---: | :---: |
| **150 帧真实动作召回率** | — | **30 / 30（100.0%）** | 零漏检 |
| **150 帧背景干扰误触发率** | 115 / 115（像素差分 100%） | **0 / 115（0.0%）** | **干扰误唤醒直降 100%** |
| **本地路由耗时** | 0 ms | **7.51 ms / 帧** | 纯 CPU 实时 |
| **任务完成度（剪辑 + 突发弹窗）** | 失败（`cuts=1, saved=false`） | **100% 完成（`cuts=2, saved=true`）** | 完整闭环 |
| **VLM API 调用次数** | 25 次 | **5 次** | **-80.0%** |
| **Prompt 输入 Token** | 35,100 | **4,391** | **-87.5%** |
| **总消耗 Token** | 46,957 | **6,012** | **-87.2%** |
| **总耗时** | 85.76 s | **13.77 s** | **提速 6.23 倍** |

> 可复现原始 JSON 结果：[`benchmarks/closed_loop_results.json`](benchmarks/closed_loop_results.json)。

---

## `v0.9.1` 完整升级清单（5 个核心新模块 + 56 项回归测试）

全部打包在经 `git apply --check` 验证的补丁 [`patches/freefall-jepa.patch`](patches/freefall-jepa.patch)、5 个独立核心模块（`harness.py` / `blackboard.py` / `experience.py` / `file_finder.py` / `memory.py`）和 56 条单元测试 [`patches/test_local_upgrades.py`](patches/test_local_upgrades.py) 中：

### `v0.9.1` 稳态加固（8 里程碑 9 轮 / `$0.0313` 零失误）
- **默认禁用慢速执行期 `heavy (high)`**：`harness_heavy_thinking_level` 默认置空（按需开启），全流程保持 1.2–3 秒/轮的极速节奏，消除 10–27 秒深度思考假死。
- **用户中断完全豁免**：被用户鼠标或系统打断（`interrupted`）的轮次绝不计入 `stall_turns`、`JEPA-GATE zero_effect`、`dead_zones` 或熔断。
- **杜绝正常翻页误重规划**：短输入打字不再误增 `stall_turns`；记录 `note`、推进里程碑或 `JEPA-SETTLE` 完成翻页后立即清零 `stall_turns`；重规划阈值由 `2` 收紧至 `3`。
- **Bootstrap 强兜底 `press cmd+t`**：首步导航缺少新建标签页时自动补齐 `press cmd+t`，杜绝往空白焦点打网址。
- **跨子任务共享笔记 + 干净长任务 `$0` 直通**：单次运行维护 `_run_notes` 不因 `task activate` 丢失前序笔记；带明确 URL 的结构化长任务直接跳过 `INTENT-GATE`（不改写原意、不混入旧黑板杂讯）。

### 通用 Goal-JEPA 桌面控制层（`v0.3–v0.9.1`）
- **终点反推最优规划 + 四级算力瀑布（`patches/harness.py`）**：
  - **Turn-0 零图反推编译器**：从最终目标倒推最短里程碑（最高 20 里程碑 / 100 轮 + `$0.50` 预算熔断）和每步风险哨卡，首步安全网址直接 0 视觉 Token 启动。
  - **四级算力调度**：**Tier 0 本地 CPU（`$0`）** → **Tier 1 `flash-lite`（`$0.30/1M`）**（读数/计算器/备忘录）→ **Tier 2 `3.5-flash [low]`**（动态网页交互）→ **Tier 3 `3.5-flash [high]`**（仅用于规划、闭环重规划和遇阻破局）。
- **双通道噪点门控 + 跨轮黑板 + 口语在线教学 `TEACH`（`patches/blackboard.py`）**：
  - 纯闲聊 0 截屏 0 动作直接静默过滤；混着废话的指令精准提纯；跨轮指代（“把刚才那俩数加起来”）从 O(1) 共享黑板自动补全。
  - 按 `Option+F` 随口说一句 *「记住：在 XX 软件里遇到 Y 时要做 Z」*，**0 视觉 Token、约 `$0.0001`** 立刻写成状态条件规则持久化。
- **多段闭环动态重规划（MPC）+ 策略禁忌记忆（`patches/harness.py`, `loop.py`）**：
  - 遇到弹窗、失效重定向网址（`URL-LOOP-BREAKER`）、连续卡死或死循环时，立刻作废旧路线并重写顶层 `Task:`，把失败过的策略拉进禁忌表迫使下一阶段换用全新界面路径（如顶部搜索框 + 筛选），遇验证码/登录墙/2FA 立刻安全暂停并把已完成进度锁进黑板。
- **Tier-0 本地模糊找文件 + 30 项日期编号访达点选窗（`patches/file_finder.py`）**：
  - 50–67ms 合并扫描 `桌面/下载/文档` + macOS 全盘 Spotlight（`mdfind`），**0 截屏、0 视觉 Token**，自动按相关度 + 时间生成 `01_YYYY-MM-DD_原文件名` 软链接窗口（空格即刻预览、双击直开原文件，绝不动原文件）。
- **状态条件式自学习记忆（`patches/experience.py`, `memory.py`）**：
  - 任何陌生第三方软件首次跑通后，自动将脱敏后的有效点击/快捷键序列蒸馏为 `WHEN 状态 → 动作; ONCE 目标出现 → 停手` 规则存入 `experience.json`（源码不写死第三方软件特例，所有应用通用进化）。
- **办公室静音 `Option+F` 屏幕正中悬浮窗 + 休眠解锁自动续流（`app/Sources/FreefallApp/`）**：
  - 任意软件按 **`Option+F`** 弹出 580px 毛玻璃悬浮命令框（自动聚焦、对录屏不可见、回车即执行并自动隐藏）；修复长任务菜单栏弹窗溢出（`ScrollView maxHeight: 200`）；新增 macOS 休眠/解锁自动重启录屏流 + Python `STALE-CAPTURE-GUARD` 冻帧 0 Token 熔断。

---

## 快速上手

### 方式一：一键升级你的 Freefall（推荐）

```bash
git clone https://github.com/walidboulanouar/freefall.git
git clone https://github.com/rhinorescuejason-cpu/freefall-jepa.git

./freefall-jepa/scripts/apply_to_freefall.sh ./freefall

cd freefall
FREEFALL_LOCAL_SIGN=1 app/scripts/bundle.sh   # 固定本地签名，以后重编译不再掉 macOS 权限
```

安全保存 Gemini API Key（不入代码、不入配置）：
```bash
mkdir -p ~/.config/freefall && umask 077
printf 'export GEMINI_API_KEY="你的Key"\n' > ~/.config/freefall/gemini.env
chmod 600 ~/.config/freefall/gemini.env
```

### 方式二：单独运行 JEPA 视觉路由与代理

```bash
pip install -e ".[dev]"
pytest -v

python3 jepa_router/jepa_proxy.py --upstream https://api.moonshot.cn/v1 --port 8799
```

---

## 踩坑血泪总结（帮后来者少走弯路）

1. **绝不要在外部代理里背着 Freefall 缩放截图**：Freefall 会按自己原始截图分辨率反算点击坐标，代理层偷偷把 `1024` 缩成 `800` 会让每次点击整体往左上偏 ~22%，缩放必须做在 `Capture.swift` 原生层。
2. **macOS ad-hoc 重编译掉权限的坑**：重编译 `Freefall.app` 后，系统设置里光“关→开”开关不会刷新旧二进制签名哈希，必须先点 **`-` 删掉旧条目再点 `+` 重新添加**，或者直接用 `make app-stable`。
3. **为什么 Gemini Flash 开 `low` 比 `minimal` 反而更省钱**：`minimal` 虽然单轮快 1 秒，但容易迷路跑满 12 轮失败；`low` 只要 3–4 轮就一次成功，整次任务总 Token 反而省 **65%–75%**。
4. **本地 7B 视觉模型的真实边界**：M4 Max 跑 `Qwen2.5-VL-7B-4bit` 确实只要 `0.63s`、0 费用，但现阶段 7B 小模型在多步复杂网页操作上仍容易出现定位失准与重复死循环，更适合做轻量单步判断或本地辅助路由。

---

## 支持项目

如果 `freefall-jepa` 帮你省下了时间和 Token，欢迎在 [GitHub](https://github.com/rhinorescuejason-cpu/freefall-jepa) 点个 ⭐ Star 支持一下！

## 开源协议

MIT License — 详见 [LICENSE](LICENSE)。本项目基于 [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall)（MIT）增强构建。
