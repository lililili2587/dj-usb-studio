# DJ USB Studio

**Pioneer XDJ-RX3 本地整曲排歌 · 真实 DJ 混音演示 · 原生 U 盘写入工作台**  
*Full-Track Local DJ Set Sequencer, Style-Aware Real-DJ Transition Coach & Native Pioneer XDJ-RX3 USB Exporter*

> 📖 **完整中文使用说明书**：[点击阅读 USER_GUIDE.md](./USER_GUIDE.md)（含三端安装指南、5 分钟上手流程、22 种换歌技巧速查与常见问题）

---

## 三端快速体验 · Downloads & Live Web Edition

| 平台 / Platform | 入口 / Download | 核心能力 / Capabilities |
| :--- | :--- | :--- |
| **🌐 在线网页版 (Web Edition)** | **[立即在线打开 Live Demo →](https://lililili2587.github.io/dj-usb-studio/)** | 零安装纯浏览器离线运行 · 内置 4 首多风格电音 Demo（House / EDM / Techno / DnB）· 支持拖入本地音频离线分析 · 6 大风格 22 种真实 DJ 换歌技法实时推钮演示 · 导出 `rekordbox.xml` |
| **🍎 macOS 原生桌面版** | **[下载 DJ-USB-Studio-v1.0.0-macOS.zip →](https://github.com/lililili2587/dj-usb-studio/releases/latest)** | 原生 Swift Cocoa + WebKit 桌面应用（独立 Dock 图标、⌘Q 联动退出）· 全曲 Python DSP（BPM / Bar 1.1 / Drop / Phrase）· 整曲无损改调（±6st）· 原生写入 XDJ-RX3 U 盘（`export.pdb` + `.DAT/.EXT/.2EX`） |
| **🪟 Windows 10/11 桌面版** | **[下载 DJ-USB-Studio-v1.0.0-Windows.zip →](https://github.com/lililili2587/dj-usb-studio/releases/latest)** | 一键静默单入口桌面端（无黑框）· 全套全曲 DSP、22 种真实 DJ 混音演示、整曲改调与 XDJ-RX3 U 盘原生导出 |

---

## 核心亮点 · Key Features

### 1. 黑曜石精密硬件混音台（Obsidian Studio Hardware UI）
- **100vh 固定视口桌面架构**：顶部固定双碟混音台与旋转唱盘，下方歌单侧边栏与排歌区独立滚动。
- **真实 Pioneer DJM 通道拓扑**：独立 **CH1 / CH2 竖向音量推子**（配电平光柱与金属推子帽）、中心直通横推、3 段 EQ、双极 **Sound Color FX（LPF / HPF）**、以及 **Post-Fader 3/4 拍同步 Echo Out**。
- **传统 Tempo / Pitch 推钮实时演示**：Lead-In 阶段直观演示拨动 Tempo 推钮对速对齐，并支持双盘同步推速爬坡（Dual Tempo Ramp）。

### 2. Drop 深度认知 + 6 大电音风格 × 22 种真实 DJ 换歌技法
内置 6 大电音风格分类与 Drop 冲击度识别，每种风格提供 **3–4 种** 可一键切换对比的真实 DJ 换歌技法，附带实时分镜教学卡片、XDJ-RX3 上机实操口诀，以及一键将验证好的 Mix Out / Mix In 写入 Hot Cue：
- **House / Tech House (4)**：16小节长混低音互换 · CH 推子阶梯推进 · 高通扫频抽离 · 旋律预告切 Drop
- **Techno / Melodic Techno (4)**：24小节滤波雕塑 · 三频逐层换血 (`HI→MID→LOW`) · 高通憋气炸底鼓 · 双盘同步推速 (`Tempo Ramp`)
- **EDM / Big Room / Bass House (4)**：Build-to-Drop 换头术 (`Drop Swap`) · Drop 尾接 Build · 双 Drop 高燃叠打 · Build 同步推速爬坡
- **Trance / Progressive (3)**：16小节 Breakdown 和声长混 · 24小节超慢双旋律叠轨 · 低通潜行渐开 (`LPF Reveal`)
- **Drum & Bass / Jungle (3)**：16小节双 Drop 叠打瞬切低音 · 8小节高速 CH 推子快切 · 高频预告 + Echo Out 砸 Drop
- **Dubstep / Trap / Bass (4)**：4小节 Echo Out 硬切 Drop · Breakdown 变速过桥 · 重低音换头术 · 低通沉水硬切 (`LPF Cut`)

### 3. 全曲 DSP、无损改调与 Pioneer XDJ-RX3 原生写盘（桌面版）
- **Rekordbox 级节奏与乐句分析**：自动识别 BPM、Bar 1.1 自动重拍对齐、`Intro / Build / Drop / Break / Outro` 乐句结构、Camelot 调性、三频段波形与自动 Hot Cue A–D；内置网格微调编辑器（`±10ms` / 挪拍 / `÷2` / `×2`）。
- **整曲无损改调（±6 半音）**：支持保速改调（Preserve Tempo）与黑胶变速改调（Varispeed），自动联动更新 Camelot 调性、智能排歌顺序并导出改调后的 XDJ-RX3 原生 WAV，随时秒级还原原曲。
- **原生 XDJ-RX3 U 盘导出与防 `E-8305`**：直接写入字节精确的 `/PIONEER/rekordbox/export.pdb`（支持 UTF-16LE 中文歌名与歌单）与 `ANLZ0000.DAT/.EXT/.2EX`（含三频波形 `PWV6/PWV7`、Beatgrid `PQTZ`、乐句 `PSSI`、扩展 Hot Cue `PCO2`），自动将 32-bit float WAV / 96kHz / ALAC / OGG 转为 16-bit 44.1kHz PCM WAV，并自动执行二进制回读自检。
- **Chrome 插件直连联动**：无缝配合 [Quick Music Preview 划词试听](https://github.com/lililili2587/quick-music-preview) 一键推送在线收藏歌单并自动模糊匹配本地无损曲库。

---

## 安装与运行 · Installation

### macOS（Apple Silicon / Intel）
1. 下载最新的 `DJ-USB-Studio-v1.0.0-macOS.zip` 并解压到任意长期保留目录（如 `~/DJ-USB-Studio`）。
2. 双击运行 **`Install-macOS.command`**（首次若提示未验证开发者，右键 → 打开）：
   - 自动创建独立 `.venv` 并安装 Python 依赖；
   - 自动将原生 `DJ USB Studio.app` 安装到 `/Applications` 并启动。
3. 需本机已安装 Python 3.10+ 与 `ffmpeg`（推荐 `brew install ffmpeg`）。

### Windows 10 / 11
1. 下载最新的 `DJ-USB-Studio-v1.0.0-Windows.zip` 并解压到任意目录。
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
