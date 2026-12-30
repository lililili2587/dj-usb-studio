# DJ USB Studio

**Pioneer XDJ-RX3 本地整曲排歌 · 真实 DJ 混音演示 · 原生 U 盘写入工作台**  
*Full-Track Local DJ Set Sequencer, Style-Aware Real-DJ Transition Coach & Native Pioneer XDJ-RX3 USB Exporter*

> 📖 **完整中文使用说明书**：[点击阅读 USER_GUIDE.md](./USER_GUIDE.md)（含三端安装指南、5 分钟上手流程、7 大风格 26 种换歌技巧速查与键盘打碟快捷键）

---

## 三端快速体验 · Downloads & Live Web Edition

| 平台 / Platform | 入口 / Download | 核心能力 / Capabilities |
| :--- | :--- | :--- |
| **🌐 在线网页版 (Web Edition)** | **[立即在线打开 Live Demo →](https://lililili2587.github.io/dj-usb-studio/)** | 零安装纯浏览器离线运行 · 内置 5 首多风格 Demo（House / EDM / Techno / Darkwave / DnB）· 支持拖入本地音频离线分析 · 7 大风格 26 种真实 DJ 换歌技法 + 上下双轨对拍尺 + 整场 Set 弧线图 · 导出 `rekordbox.xml` 与演出备忘单 |
| **🍎 macOS 原生桌面版** | **[下载 DJ-USB-Studio-v1.1.0-macOS.zip →](https://github.com/lililili2587/dj-usb-studio/releases/latest)** | 原生 Swift Cocoa + WebKit 桌面应用（独立 Dock 图标、⌘Q 联动退出）· 全曲 Python DSP（68–198 BPM 防倍速误差 / Bar 1.1 / Drop / Phrase）· 免费自动补全 WAV 封面与专辑 · 整曲无损改调（±6st）· 原生写入 XDJ-RX3 U 盘（`export.pdb` + `.DAT/.EXT/.2EX`） |
| **🪟 Windows 10/11 桌面版** | **[下载 DJ-USB-Studio-v1.1.0-Windows.zip →](https://github.com/lililili2587/dj-usb-studio/releases/latest)** | 一键静默单入口桌面端（无黑框）· 全套全曲 DSP、26 种真实 DJ 混音演示、和声体检、整曲改调与 XDJ-RX3 U 盘原生导出 |

---

## 核心亮点 · Key Features

### 1. 黑曜石精密硬件混音台 & Pioneer 风格对拍尺（Obsidian Studio Hardware UI）
- **100vh 固定视口桌面架构**：顶部固定双碟混音台与旋转唱盘，下方歌单侧边栏与排歌区独立滚动。
- **真实 Pioneer DJM 通道拓扑**：独立 **CH1 / CH2 竖向音量推子**（配电平光柱与金属推子帽）、中心直通横推、3 段 EQ、双极 **Sound Color FX（LPF / HPF）**、以及 **Post-Fader 3/4 拍同步 Echo Out**。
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

### 3. 全场 Set 规划、和声体检与 XDJ-RX3 原生写盘
- **整场 Set 弧线图（Set Arc Telemetry）**：实时可视化整张歌单总时长、BPM 曲线、能量柱与每处衔接状态（🟢 和谐 / 🟡 调性跨度 / 🔴 大跨速），点击任意衔接段直接跳转试听。
- **4 套演出曲线智能排歌 + 一键和声体检**：提供「暖场渐升 / 炸场双峰 / 暗潮调性流 / 平顺 BPM 流」4 种排歌模板；和声体检弹窗列出所有调性冲突与大跨速跳变，并给出最小半音一键改调修复按钮。
- **上机演出备忘单导出（Setlist Cue Sheet）**：一键生成深色高对比度打印/手机通用 HTML 演出单（含顺序、BPM、Camelot、推荐技法、A Out / B In 小节时间与 XDJ-RX3 实操提示）。
- **抗倍速 BPM 识别 + 节拍器网格校对**：BPM 侦测覆盖 `68–198 BPM`（解决 180 BPM 被折半成 90 BPM 的常见痛点），卡片右上角提供一键 `÷2 / ×2` 修正；网格编辑器内置 Web Audio 节拍器（咚-哒-哒-哒）与 4x 局部放大滚动波形。
- **无封面 WAV 自动配图 + 整曲无损改调 + 原生写盘**：免费自动匹配 600px 高清封面与专辑信息；支持 ±6 半音无损改调；原生写入 `/PIONEER/rekordbox/export.pdb` + `ANLZ0000.DAT/.EXT/.2EX`（防 `E-8305` 自动转码 + 二进制回读自检）。

---

## 安装与运行 · Installation

### macOS（Apple Silicon / Intel）
1. 下载最新的 `DJ-USB-Studio-v1.1.0-macOS.zip` 并解压到任意长期保留目录（如 `~/DJ-USB-Studio`）。
2. 双击运行 **`Install-macOS.command`**（首次若提示未验证开发者，右键 → 打开）：
   - 自动创建独立 `.venv` 并安装 Python 依赖；
   - 自动将原生 `DJ USB Studio.app` 安装到 `/Applications` 并启动。
3. 需本机已安装 Python 3.10+ 与 `ffmpeg`（推荐 `brew install ffmpeg`）。

### Windows 10 / 11
1. 下载最新的 `DJ-USB-Studio-v1.1.0-Windows.zip` 并解压到任意目录。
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
