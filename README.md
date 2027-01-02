# DJ USB Studio

**Pioneer XDJ-RX3 本地整曲排歌 · 真实 DJ 混音演示 · 原生 U 盘写入工作台**  
*Full-Track Local DJ Set Sequencer, Style-Aware Real-DJ Transition Coach & Native Pioneer XDJ-RX3 USB Exporter*

> 📖 **完整中文使用说明书**：[点击阅读 USER_GUIDE.md](./USER_GUIDE.md)（含三端安装指南、5 分钟上手流程、7 大风格 26 种换歌技巧速查与键盘打碟快捷键）

---

## 三端快速体验 · Downloads & Live Web Edition

| 平台 / Platform | 入口 / Download | 核心能力 / Capabilities |
| :--- | :--- | :--- |
| **🌐 在线网页版 (Web Edition)** | **[立即在线打开 Live Demo →](https://lililili2587.github.io/dj-usb-studio/)** | 零安装纯浏览器离线运行 · 内置 5 首多风格 Demo（House / EDM / Techno / Darkwave / DnB）· 支持拖入本地音频离线分析 · 7 大风格 26 种真实 DJ 换歌技法 + 上下双轨对拍尺 + 整场 Set 弧线图 · 导出 `rekordbox.xml` 与演出备忘单 |
| **🍎 macOS 原生桌面版** | **[下载 DJ-USB-Studio-v1.9.0-macOS.zip →](https://github.com/lililili2587/dj-usb-studio/releases/latest)** | 原生 Swift Cocoa + WebKit 桌面应用（macOS Tahoe Liquid Glass · 独立 Dock 图标、⌘Q 联动退出）· **三档本地/云端 AI 引擎（STFT-HPSS 人声热区 + Demucs v4 GPU 四分轨实时去人声 + 6 引擎 AI 音乐总监：Ollama / Codex CLI / Antigravity / Gemini·Claude CLI / OpenAI·DeepSeek·Gemini API）** · 曲目卡片独立原位试听 · 恒定主速度锁拍 + Setlist Doctor · 原生写入 XDJ-RX3 U 盘 |
| **🪟 Windows 10/11 桌面版** | **[下载 DJ-USB-Studio-v1.9.0-Windows.zip →](https://github.com/lililili2587/dj-usb-studio/releases/latest)** | 一键静默单入口桌面端（无黑框）· 全套 6 引擎 AI 音乐总监（Ollama / Codex / Antigravity / CLI / OpenAI & Gemini API）、Demucs v4 四分轨实时去人声、卡片原位试听、恒定主速度锁拍、Setlist Doctor 与 XDJ-RX3 U 盘原生导出 |

---

## 核心亮点 · Key Features

### 1. Apple HIG Liquid Glass 精密硬件混音台 & Pioneer 风格对拍尺
- **Apple macOS Tahoe 双层视觉架构**：悬浮顶栏、侧边栏、工具栏与弹窗采用 Liquid Glass 半透明毛玻璃材质，下方混音台与排歌区采用纯黑不透明内容层，支持整页平滑滚动与顶部折叠切换 **「26种技法」**。
- **真实 Pioneer DJM 通道拓扑**：独立 **CH1 / CH2 竖向音量推子**（配电平光柱与金属推子帽）、中心直通横推、2 行规整排布的 3 段 EQ + 双极 **Sound Color FX（LPF / HPF）**、以及 **Post-Fader 3/4 拍同步 Echo Out**。
- **STFT-HPSS 人声活性热区 & 5D 音色指纹（零外部模型纯本地 DSP）**：
  - 全曲自动做谐波/打击乐分离（STFT-HPSS）提取每 4 小节 **人声活性 / 底鼓密度 / 旋律密度 / 频谱亮度** 曲线，双碟与卡片波形顶部直接绘制 **紫色 `VOCAL` 人声热区条**，一眼看清哪段有唱腔、哪段纯器乐可安全长混；
  - 提取 5 维音色指纹自动打标情绪与质感（`明亮通透 / 冷峻暗涌 / 温暖醇厚 / 强劲轰炸 / 颗粒粗糙`）；
  - **双轨滑窗接点优化器**：预听 A→B 时以 4 小节为步长自动搜索 `(A 切出, B 切入)` 最佳组合，避开双轨人声同时叠加（人声打架率降至最低），优先促成「A 人声刚落 → B 切入」的顺滑交接，并在混音教练面板实时汇报人声安全度与音色融洽度。
- **本地 Demucs v4 四分轨引擎 & 实时去人声 / 纯人声混音（桌面版可选增强，零安装自动优雅降级至 STFT-HPSS）**：
  - 安装 `pip install demucs` 后即可自动调用 Apple Metal GPU (MPS) 或 NVIDIA CUDA，一键对单曲、当前 A+B 衔接或整张歌单执行 `htdemucs` 真实四分轨（`vocals / drums / bass / other`）；
  - 用真实分轨能量替换估算人声曲线，并在 Deck A / Deck B 控制区解锁 **「原曲 / 去人声 / 纯人声」** 实时无缝切换，混音教练支持一键 **「🔇 A去人声混」/「🔇 B去人声混」** 实现 0% 人声打架纯净长混。
- **多引擎 AI 音乐总监 & 逐首衔接点评（支持 6 大引擎，自由切换）**：
  - 桌面端支持 **🦙 本地 Ollama**、**💻 本地 Codex CLI (`codex exec`)**、**🚀 本地 Antigravity CLI (`agy`)**、**✨ 本地 Gemini / Claude CLI (`gemini-api` / `gemini` / `claude`)**、**🔑 OpenAI / DeepSeek / OpenRouter / 硅基流动 / LM Studio 兼容 API** 与 **💎 Google Gemini 官方 API**（网页版亦支持直连 OpenAI / DeepSeek / Gemini API）；内置一键厂商预设、本地加密/掩码保存 API Key 与 **「🔌 测试连接」**；
  - 基于每首歌的 BPM、Camelot 调性、5D 音色质感、人声热区与 Demucs 分轨状态，按自定义演出场景一键生成 **情绪叙事排歌顺序、演出章节与逐首衔接指导**，支持逐处试听并一键应用顺序 + 写入全单 Hot Cue；
  - 混音教练内置 **「🧠 AI 总监点评」** 按钮，实时针对 Deck A → B 给出定制化实操要点与去人声建议，支持一键采纳重演。
- **Pioneer XDJ-RX3 风格上下双轨实时对拍尺（Phase Meter）**：60fps 滚动双轨波形 + 红白 Beatgrid 节拍线 + 中心固定播放头 + 实时 `PHASE LOCKED (±ms)` 锁拍状态灯。
- **键盘真机打碟控制**：`Space` / `Shift+Space` 播停 A/B、`1–4` / `7–0` 触发 Hot Cue、`B` 瞬切低音（Bass Swap）、`←/→` 轻推横推、`C` 横推居中、`M` 一键预听衔接。

### 2. Drop 深度认知 + 7 大电音风格 × 26 种真实 DJ 换歌技法
内置 7 大风格分类与 Drop 冲击度识别，每种风格提供 **3–4 种** 可一键切换对比的真实 DJ 换歌技法，附带实时分镜教学卡片、XDJ-RX3 上机实操口诀，以及一键将验证好的 Mix Out / Mix In 写入 Hot Cue：
- **House / Tech House (4)**：16小节长混低音互换 · CH 推子阶梯推进 · 高通扫频抽离 · 旋律预告切 Drop
- **Techno / Melodic Techno (4)**：24小节滤波雕塑 · 三频逐层换血 (`HI→MID→LOW`) · 高通憋气炸底鼓 · 双盘同步推速 (`Tempo Ramp`)
- **EDM / Big Room / Bass House (4)**：Build-to-Drop 换头术 (`Drop Swap`) · Drop 尾接 Build · 双 Drop 高燃叠打 · Build 同步推速爬坡
- **Trance / Progressive (3)**：16小节 Breakdown 和声长混 · 24小节超慢双旋律叠轨 · 低通潜行渐开 (`LPF Reveal`)
- **Drum & Bass / Jungle (3)**：16小节双 Drop 叠打瞬切低音 · 8小节高速 CH 推子快切 · 高频预告 + Echo Out 砸 Drop
- **Dubstep / Trap / Bass (4)**：4小节 Echo Out 硬切 Drop · Breakdown 变速过桥 · 重低音换头术 · 低通沉水硬切 (`LPF Cut`)
- **Darkwave / Coldwave / Synth (4)**：8小节人声避让中频雕刻 · 冷峻合成器回声雾化（跨速万能） · 复古鼓机 Bassline 换轨 · 4小节短尾奏干脆切入

### 3. 恒定主速度锁拍（Set BPM Lock）+ 歌单深度诊断与一键完善（Setlist Doctor）
- **恒定主速度排歌 & 快歌降速试听**：点工具栏 **「🔒 恒速」** 锁定全场主速度（自动计算覆盖率最高的主 BPM，也可手动设定并选 `±6% / ±8% / ±10%` 容差），将快歌降速打、慢歌微提速纳入同一同速池，**解放排序自由度专注 Camelot 和声 + 能量叙事**；卡片与演出备忘单直接标出绿/黄/红调速刻度（如 `🔒 135.0 (降 -4.9%)`），双碟混音台与整单连播同步锁死目标主速度试听。
- **导入已有 DJ 歌单即可全面体检**：直接拖入本地音乐文件夹、**`rekordbox.xml`**（自动识别原歌单顺序与本地路径）或 **`.m3u/.m3u8`**，点击 **「歌单诊断 & 完善」** 自动从 **和声流畅 / 速度平顺 / 能量弧线 / 混音锚点 / RX3 硬件安全** 5 个维度给出 0–100 综合评分（S–D 级）。
- **精准揪出问题 + 过桥曲配方 + 一键完善**：自动定位调性碰撞（给出最小半音改调）、BPM 断崖跳变（生成精确到目标 BPM 与 Camelot 调性的过桥曲补歌建议）、疑似半速/倍速误判、能量轰炸疲劳、重复曲目与高危 `E-8305` 格式；支持预览「优化前 → 优化后」分数变化，**一键完成倍速修正 + 去重 + 最优曲线重排 + 批量写入全单 Mix Out (Cue D) / Mix In (Cue A)**！
- **整场 Set 弧线图（Set Arc Telemetry）**：实时可视化整张歌单总时长、BPM 曲线、能量柱与每处衔接状态（🟢 和谐 / 🟡 调性跨度 / 🔴 大跨速），点击任意衔接段直接跳转试听。
- **上机演出备忘单导出（Setlist Cue Sheet）**：一键生成深色高对比度打印/手机通用 HTML 演出单（含顺序、BPM、Camelot、推荐技法、A Out / B In 小节时间与 XDJ-RX3 实操提示）。
- **Retina 120 列/秒高清波形 + 节拍器网格校对**：2x Retina 高清三频波形（1200 列总览 + 120 cols/sec 局部放大），BPM 侦测覆盖 `68–198 BPM` 并支持卡片一键 `÷2 / ×2`；网格编辑器内置 Web Audio 节拍器（咚-哒-哒-哒）与 4x 局部放大滚动波形。
- **无封面 WAV 自动配图 + 整曲无损改调 + 原生写盘**：免费自动匹配 600px 高清封面与专辑信息；支持 ±6 半音无损改调；原生写入 `/PIONEER/rekordbox/export.pdb` + `ANLZ0000.DAT/.EXT/.2EX`（防 `E-8305` 自动转码 + 二进制回读自检）。

---

## 安装与运行 · Installation

### macOS（Apple Silicon / Intel）
1. 下载最新的 `DJ-USB-Studio-v1.9.0-macOS.zip` 并解压到任意长期保留目录（如 `~/DJ-USB-Studio`）。
2. 双击运行 **`Install-macOS.command`**（首次若提示未验证开发者，右键 → 打开）：
   - 自动创建独立 `.venv` 并安装 Python 依赖；
   - 自动将原生 `DJ USB Studio.app` 安装到 `/Applications` 并启动。
3. 需本机已安装 Python 3.10+ 与 `ffmpeg`（推荐 `brew install ffmpeg`）。可选增强：执行 `pip install demucs` 激活 GPU 四分轨去人声混音；AI 音乐总监支持直接接入本机 Ollama / Codex CLI / Antigravity CLI / Gemini CLI 或任意 OpenAI/DeepSeek/Gemini API。

### Windows 10 / 11
1. 下载最新的 `DJ-USB-Studio-v1.9.0-Windows.zip` 并解压到任意目录。
2. 双击运行 **`Install-Windows.bat`**：
   - 自动创建 `.venv`、安装依赖并在桌面生成无黑框单入口快捷方式 **DJ USB Studio**。
3. 需本机已安装 Python 3.10+ 与 `ffmpeg`（推荐 `winget install Gyan.FFmpeg`）。

### 从源码运行 / Build From Source
```bash
git clone https://github.com/lililili2587/dj-usb-studio.git
cd dj-usb-studio
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python launch.py
```

- 重新构建 macOS 原生 `.app`：`zsh scripts/build_macos_app.sh`
- 重新同步网页版 `docs/`：`zsh scripts/build_web.sh`

---

## License

MIT License — see [LICENSE](LICENSE).
