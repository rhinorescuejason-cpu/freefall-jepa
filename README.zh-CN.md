# Freefall-JEPA（Freefall 深度强化升级版 + JEPA 目标视觉路由器）

**针对开源桌面 Agent [Freefall](https://github.com/walidboulanouar/freefall) 的实战可靠性升级包、JEPA 目标导向视觉省 Token 路由器，以及 Apple M4 Max 真实跨模型对比实测数据（Gemini 3.5 Flash / Kimi K2.7 / 本地 Qwen2.5-VL-7B）。**

[English](README.md) | [简体中文](README.zh-CN.md)

[![CI](https://github.com/rhinorescuejason-cpu/freefall-jepa/actions/workflows/ci.yml/badge.svg)](https://github.com/rhinorescuejason-cpu/freefall-jepa/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

📖 **完整 M4 Max 实测对比文章：** [shortscutai.com/compare/freefall-jepa-vs-gemini-kimi-qwen-vl-macos-benchmarks](https://shortscutai.com/compare/freefall-jepa-vs-gemini-kimi-qwen-vl-macos-benchmarks)  
🔌 **配套多模型 MCP 配置工具（Glama A 级）：** [rhinorescuejason-cpu/freefall-anywhere](https://github.com/rhinorescuejason-cpu/freefall-anywhere)

我们在 **Apple M4 Max（128 GB 统一内存）** 上对原版 Freefall 进行了多轮真实桌面压测，把实际踩出来的每一个坑（覆盖当前浏览器标签页、云端模型 `1.5s stale_target` 疯狂丢点击、切软件盲打发错聊天窗口、未打字偷懒 `done`、中文高危安全盲区、12 轮死循环烧 Token）逐一用确定性代码彻底修掉，并整理了完整可复现的实测对比数据。

---

## 真实实测数据汇总（Apple M4 Max，`1920×1080` 桌面）

### 1. 真实桌面任务跨模型对比

- **任务 A**：*「帮我在 Google 浏览器找到 GitHub star 最多的项目并点进去」*
- **任务 B**：*「打开桌面聊天软件，切到指定联系人窗口并打字发送问候」*

| 方案 / 模型 | 截屏尺寸 | 单轮耗时 | 执行命中率 | 任务完成率 | 实测 Token / 成本变化 | 实测现象与根因 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **原版 Freefall + Kimi K2.7** *(升级前)* | `1280×720` | `2.5–8.2s` | 大量失败 (`via=none`) | **0%（失败）** | 100% 基准（白烧） | `temperature` HTTP 400 + 原版 `1.5s stale_target` 把云端点击全杀掉 |
| **本地 Qwen2.5-VL-7B-4bit** *(LM Studio MLX)* | `1280×720` | **`0.63s` 热启动** | 陷入重复循环 | **0%（失败）** | \$0 API（占 `5.27 GiB` 内存） | 本地极快，但 7B 小模型直接用 `cmd+l` 覆盖用户当前页并在地址栏死循环 |
| **Freefall-JEPA + Kimi K2.7** | `1024×576` | `0.67–1.83s` | **12/12 `ok`**（0 误杀） | 部分完成 | **单帧像素直降 36%** | 规划聪明（直拼 GitHub 榜单 URL），0 覆盖原页；但网页像素点击偏到 Dock（`y=558`） |
| **Freefall-JEPA + Gemini 3.5 Flash (`minimal`)** | `1024×576` | `1.8–2.5s` | **26/26 `ok`**（0 误杀） | **0%（跑满 12 轮）** | 跑满 12 轮 | 点击准很多，但零思考模式中途迷路重开标签页，耗光 12 轮 |
| **Freefall-JEPA + Gemini 3.5 Flash (`low` 轻思考)** | `1024×576` | `2.2–4.2s` | **11/11 `ok`**（任务 A） | **100% 完成（3 轮 / `18.57s`）** | **总 Token 节省约 65%–75%**（对比 12 轮） | 新开标签页直达 GitHub 榜单，第 3 轮精准点进第一名 `build-your-own-x` |
| **Freefall-JEPA + Gemini 3.5 Flash (`low` 轻思考)** | `1024×576` | `2.1–4.9s` | **6/6 `ok`**（任务 B） | **100% 完成（4 轮）** | **精确 `8,630` 输入 / `67` 输出** *(约 \$0.014/次，约 ¥0.10)* | 屏幕硬屏障强制确认窗口正确后再打字发送，**0 错发** |
| **Freefall-JEPA v0.2（魔王 3：双标签+计算器+备忘录）** | `1024×576` | `1.6–4.4s` | **40/40 `ok`** | **100% 完成（9 轮 / `35.33s`）** | **精确 `26,722` 输入 / `492` 输出** *(约 \$0.045/次)* | 双新标签实时查 GitHub Star（316/299）→ 苹果计算器（615/17）→ 苹果备忘录卡片，100% API 验真 |
| **Freefall-JEPA v0.2.1（Google 账单实扣验证 60 步演示）** | `1024×576` | `1.6–4.6s` | **60/60 `ok`**（跨 3 软件） | **100% 完成（12 轮 / `48.73s`）** | **`39,030` 输入 / `610` 输出**（**Google AI Studio 实扣 `\$4.07 → \$4.02 = \$0.05`，约 ¥0.36**） | `open` 焦点稳态 + `cmd+a+backspace` 精准改值 + 防重复打字，真实账单截图核验 |
| **Freefall-JEPA v0.2（魔王 1 & 2 网页调参/深度侦察）** | `1024×576` | `1.6–6.2s` | **36/36 `ok`** / **61/61 `ok`** | **100% 完成（`11 轮 / 49.1s` & `15 轮 / 47.5s`）** | **约 \$0.05–\$0.07 / 次** | 反向滚动阻尼 + 硬熔断彻底消灭 20 轮来回滚屏死循环 |

> 费用均已按 Gemini 3.5 Flash 官方付费价（输入 `\$1.50/1M`、输出含思考 `\$9.00/1M`）校准，并与 Google AI Studio 实时余额实扣（`\$4.07 → \$4.02 = \$0.05`）核对一致。完整明细见：[`benchmarks/MODEL_BENCHMARKS.md`](benchmarks/MODEL_BENCHMARKS.md)。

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

## 本项目包含的 10 项确定性升级（一键打补丁）

全部打包在经过 `git apply --check` 验证的补丁 [`patches/freefall-jepa.patch`](patches/freefall-jepa.patch) + [`patches/memory.py`](patches/memory.py) 和 18 项单元测试 [`patches/test_local_upgrades.py`](patches/test_local_upgrades.py) 中：

1. **浏览器新标签页硬保护（`cmd+l → cmd+t`）**：只要指令没明确要求操作当前页，底层自动把 `cmd+l` 升级为 `cmd+t`，绝不覆写你正在看的网页。
2. **云端模型 8 秒防误杀窗口 + MAD 像素容差**：Swift 客户端（`Safety.swift`、`ClientSession.swift`）和 Python 服务端（`dispatch.py`）窗口从 `1.5s` 提到 `8.0s`，检测半径缩至 `24px`，并用平均绝对像素差替代 JPEG 逐字节相等，彻底解决 Kimi / Gemini 点击被 `stale_target` 丢弃的问题。
3. **双层屏幕切换硬屏障（杜绝盲打发错人）**：
   - 打开非浏览器软件（微信、钉钉、Slack 等）后，硬截断同轮后续所有 `click / type / press / done`，强制下一轮看清界面再操作；
   - 同轮出现第二次 `click` 时硬截断，杜绝“点侧边栏 + 点输入框 + 回车发送”在同一轮盲发给错的人；
   - 浏览器仍保留 `open Chrome → cmd+t → 输网址 → return` 极速一轮通道。
4. **未打字禁提前 `done` 校验**：指令明确要求打字/发消息但全程未执行过 `type` 时，拦截模型偷懒提前 `done`（同时排除「帮我看看发给我的消息」这类只读任务，不误拦）。
5. **死循环熔断器 + 2ms 画面零变化看门狗**：同一动作连续重复第 3 次自动拦截并要求换策略；画面变化 `< 0.008` 自动注入因果反馈。
6. **4 层 macOS 应用名模糊匹配**：支持中英文别名（微信、钉钉、飞书、谷歌浏览器、系统设置等）、忽略空格/横杠/大小写（`SlackApp → Slack App`）、简称子串、轻度拼写纠错。
7. **原生 `1024px` 省 Token 截屏 + 轻思考配置 + 开机免终端自启**：在 Swift `Capture.swift` 内原生缩放保持 **1:1 坐标对齐**；支持 `config.toml` 配置 `gemini_thinking_level = "low"`、自动加载 `~/.config/freefall/{gemini,kimi}.env`、自动探测本机代理端口、补齐中文高危安全词（删除/付款/转账/下单/发邮件）以及每轮精确 `in/out` Token 日志。
8. **可恢复错误自动重规划**：安全 `deny` 依然立刻熔断，但普通执行失败（如应用名错、临时异常）改为反馈大脑在下一轮自我纠正，不再第一轮一错就杀全盘。
9. **受 SuperNav 启发的「结构化桌面空间记忆」（`patches/memory.py`）**：借鉴 [zju3dv/SuperNav](https://github.com/zju3dv/SuperNav) 的空间记忆架构，让 Freefall 跑 20–30 轮长任务不再失忆——持续追踪已访问 App、已完成里程碑、已输入的网址/内容，并把点击坐标自动分类为**有效命中地标（Verified Hits）**与**无效死区（Dead Zones，点击后画面零变化）**，后续轮次直接绕开死区、绝不原地重头再来。
10. **反向滚动二进制阻尼 + 滚动震荡硬熔断 + 锐化 `inspect`**：对超大滚动步长限幅、反向回滚时自动减半 `dy` 精准落位、连续折返 `>=2` 次直接硬拦截并强制改用 `cmd+f` / `cmd+-`；同时 `inspect` 局部放大升级为 `LANCZOS` + 轻度锐化，并补齐中文 macOS 应用等价判定（`Notes ↔ 备忘录`、`Calculator ↔ 计算器`、`System Settings ↔ 系统设置`）。

---

## 快速上手

### 方式一：一键升级你的 Freefall（推荐）

```bash
git clone https://github.com/walidboulanouar/freefall.git
git clone https://github.com/rhinorescuejason-cpu/freefall-jepa.git

./freefall-jepa/scripts/apply_to_freefall.sh ./freefall

cd freefall
make app        # 推荐用 make app-stable（本地证书签名，以后重编译不掉 macOS 权限）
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

## 开源协议

MIT License — 详见 [LICENSE](LICENSE)。本项目基于 [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall)（MIT）增强构建。
