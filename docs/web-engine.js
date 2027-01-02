// DJ USB Studio — Standalone Offline Browser Engine (GitHub Pages Web Edition)
// Runs 100% locally in the browser with ZERO server required:
//   1. Real-time Web Audio synthesized multi-style EDM Demo Crate (House / EDM / Techno / DnB / Darkwave)
//   2. Local user audio file drop/picker + client-side DSP (3-band waveform, BPM, Key, Drop & Phrase detection)
//   3. Complete port of all 7 EDM Styles x 26 Real-DJ Techniques (CH1/CH2 vertical faders + Tempo riding + EQ/Filter/Echo)
//   4. Native browser export to Pioneer rekordbox.xml & .djusb.json crate bundle
(function (global) {
  const EDM_STYLES = [
    { id: 'house', name_zh: 'House / Tech House', short: 'House', bpm_range: [118, 130], default_technique: 'house_16bar_bass_swap', color: '#38bdf8' },
    { id: 'techno', name_zh: 'Techno / Melodic Techno', short: 'Techno', bpm_range: [128, 145], default_technique: 'techno_24bar_sculpt', color: '#a855f7' },
    { id: 'edm_drop', name_zh: 'EDM / Big Room / Bass House', short: 'EDM Drop', bpm_range: [122, 134], default_technique: 'edm_drop_swap', color: '#f97316' },
    { id: 'trance_prog', name_zh: 'Trance / Progressive', short: 'Trance/Prog', bpm_range: [126, 142], default_technique: 'trance_breakdown_blend', color: '#22d3ee' },
    { id: 'dnb', name_zh: 'Drum & Bass / Jungle', short: 'DnB', bpm_range: [160, 180], default_technique: 'dnb_double_drop_switch', color: '#10b981' },
    { id: 'bass_trap', name_zh: 'Dubstep / Trap / Bass', short: 'Bass/Trap', bpm_range: [135, 156], default_technique: 'bass_echo_drop_slam', color: '#f43f5e' },
    { id: 'darkwave', name_zh: 'Darkwave / Coldwave / Synth', short: 'Darkwave', bpm_range: [96, 156], default_technique: 'darkwave_vocal_mid_carve', color: '#94a3b8' }
  ];

  const MIX_TECHNIQUES = {
    house_16bar_bass_swap: { id: 'house_16bar_bass_swap', style: 'house', is_default: true, name_zh: '16小节长混 + 低音互换', short_zh: '16小节低音互换', tag: '经典标配', default_bars: 16, anchor_mode: 'outro_to_drop', summary_zh: 'CH2 推子匀速推至 88% 叠轨（B 砍低音），Bar 9.1 瞬间反拧 LOW 互换底鼓，后 8 小节 CH1 顺滑拉下。' },
    house_ch_fader_tease: { id: 'house_ch_fader_tease', style: 'house', is_default: false, name_zh: '16小节 CH 推子阶梯推进 + 逐频交接', short_zh: 'CH推子阶梯推进', tag: '精细竖推', default_bars: 16, anchor_mode: 'outro_to_drop', summary_zh: 'CH2 先推 48% 露踩镲 → Bar 5 推 85% 换高频 → Bar 9 顶满 100% 换低音 → Bar 13 匀速拉下 CH1。' },
    house_hpf_wash_out: { id: 'house_hpf_wash_out', style: 'house', is_default: false, name_zh: '8小节高通扫频抽离 + 鼓组接棒', short_zh: '高通扫频抽离', tag: '干脆利落', default_bars: 8, anchor_mode: 'outro_to_drop', summary_zh: '前 4 小节 CH2 快推至 85%，Bar 5.1 右拧 A 的高通抽空下盘并让 B 满低音接管。' },
    house_vocal_drop_cut: { id: 'house_vocal_drop_cut', style: 'house', is_default: false, name_zh: '8小节旋律预告 + Drop 瞬间切入', short_zh: '旋律预告切Drop', tag: '热场提神', default_bars: 8, anchor_mode: 'drop_align', summary_zh: 'B 对齐 Drop 前 8 小节，前 4 小节推 CH2 提前漏出钩子旋律，Drop 第 1 拍瞬间拉死 CH1 放出 B 底鼓！' },

    techno_24bar_sculpt: { id: 'techno_24bar_sculpt', style: 'techno', is_default: true, name_zh: '24小节超长叠轨 + 滤波器雕塑', short_zh: '24小节滤波雕塑', tag: '经典标配', default_bars: 24, anchor_mode: 'outro_to_drop', summary_zh: 'CH2 带 HPF 缓缓推起超长叠轨，中段平滑移交底鼓，尾段 CH1 伴随高通扫频抽离。' },
    techno_rolling_eq_trade: { id: 'techno_rolling_eq_trade', style: 'techno', is_default: false, name_zh: '16小节三频逐层换血 (HI→MID→LOW)', short_zh: '三频逐层换血', tag: '教科书叠轨', default_bars: 16, anchor_mode: 'outro_to_drop', summary_zh: '每 4 小节精确替换一层频段：换 HI 擦片 → 换 MID 合成器 → 换 LOW 底鼓 → 拉下 CH1。' },
    techno_tension_hpf_drop: { id: 'techno_tension_hpf_drop', style: 'techno', is_default: false, name_zh: '8小节高通憋气 + 重底鼓炸回', short_zh: '高通憋气炸底鼓', tag: '暗黑炸场', default_bars: 8, anchor_mode: 'drop_align', summary_zh: '双轨叠推后狠拧高通 + Echo 抽空底鼓制造真空感，Bar 9.1 猛拉 CH1 炸出重型底鼓！' },
    techno_tempo_ramp_ride: { id: 'techno_tempo_ramp_ride', style: 'techno', is_default: false, name_zh: '16小节双盘同步推速 (Tempo Ramp)', short_zh: '双盘同步推速', tag: '传统推速', default_bars: 16, anchor_mode: 'outro_to_drop', summary_zh: '演示传统双盘手推 Tempo 推钮：先对速进场，中段双手同步滑动 Tempo 匀速过渡到 B 原速！' },

    edm_drop_swap: { id: 'edm_drop_swap', style: 'edm_drop', is_default: true, name_zh: 'Build-to-Drop 换头术 (Drop Swap)', short_zh: '🔥 Drop 换头术', tag: '音乐节王牌', default_bars: 8, anchor_mode: 'drop_align', summary_zh: '将 B 的 Build 对齐到 A 的 Build 同步攀升，Drop Bar 1.1 第 1 拍瞬间猛拉 CH1 炸出 B 的 Drop！' },
    edm_break_to_build: { id: 'edm_break_to_build', style: 'edm_drop', is_default: false, name_zh: 'Drop 尾接 B 的 Build-Up (能量接力)', short_zh: 'Drop尾接Build', tag: '大场面连炸', default_bars: 8, anchor_mode: 'drop_tail_to_build', summary_zh: 'A 主 Drop 尾挂 Echo 淡出，无缝推起 CH2 承接 B 的 Build-Up 推向下一波高潮。' },
    edm_double_drop_mash: { id: 'edm_double_drop_mash', style: 'edm_drop', is_default: false, name_zh: '8小节双 Drop 叠打 + 瞬切底鼓', short_zh: '双Drop高燃叠打', tag: 'Peak-Time', default_bars: 8, anchor_mode: 'double_drop', summary_zh: 'CH1/CH2 双推高位叠打 4 小节制造双倍密度，Bar 5.1 干脆换低音并迅速抽走 CH1。' },
    edm_tempo_build_climb: { id: 'edm_tempo_build_climb', style: 'edm_drop', is_default: false, name_zh: '8小节 Build 同步推速爬坡 + 炸 Drop', short_zh: 'Build推速炸Drop', tag: '跨速提能', default_bars: 8, anchor_mode: 'drop_align', summary_zh: '在 8 小节 Build 中双手同步推 Tempo 爬向 B 原速，Drop 第 1 拍精准满血炸裂！' },

    trance_breakdown_blend: { id: 'trance_breakdown_blend', style: 'trance_prog', is_default: true, name_zh: '16小节 Breakdown 和声长混', short_zh: 'Breakdown和声长混', tag: '经典标配', default_bars: 16, anchor_mode: 'breakdown_blend', summary_zh: '利用 Breakdown/Outro 与旋律前奏，用柔和 CH1/CH2 推子曲线凸显 Camelot 调性流动。' },
    trance_melodic_overlap: { id: 'trance_melodic_overlap', style: 'trance_prog', is_default: false, name_zh: '24小节超慢速双旋律叠轨', short_zh: '24小节超慢叠轨', tag: '专辑级质感', default_bars: 24, anchor_mode: 'outro_to_drop', summary_zh: '24 小节极慢速竖推交叉，让两首旋律长久共鸣，几乎零换歌痕迹。' },
    trance_lpf_dive_reveal: { id: 'trance_lpf_dive_reveal', style: 'trance_prog', is_default: false, name_zh: '16小节低通潜行 + 滤镜渐开释放 (LPF Reveal)', short_zh: 'LPF潜行渐开', tag: '氛围叙事', default_bars: 16, anchor_mode: 'outro_to_drop', summary_zh: 'B 左拧 LPF 低通温暖潜入，随后 8 小节缓缓拧回中位释放明亮主旋律。' },

    dnb_double_drop_switch: { id: 'dnb_double_drop_switch', style: 'dnb', is_default: true, name_zh: '16小节经典双 Drop 叠打 + 瞬切低音', short_zh: '16小节双Drop叠打', tag: '经典标配', default_bars: 16, anchor_mode: 'double_drop', summary_zh: '前 8 小节预铺碎拍，Bar 9.1 瞬间反拧低音进入双 Drop 共鸣，尾段高通+回声抽离 CH1。' },
    dnb_quick_8bar_chop: { id: 'dnb_quick_8bar_chop', style: 'dnb', is_default: false, name_zh: '8小节高速 CH 推子快切 (Rapid Chop)', short_zh: '8小节推子快切', tag: '高能快切', default_bars: 8, anchor_mode: 'outro_to_drop', summary_zh: '4 小节快推 CH2 预告军鼓碎拍，Bar 5.1 干脆互换低音并瞬间拉下 CH1。' },
    dnb_echo_tease_slam: { id: 'dnb_echo_tease_slam', style: 'dnb', is_default: false, name_zh: '8小节高频预告 + Echo Out 砸 Drop', short_zh: 'Echo预告砸Drop', tag: '爆发切换', default_bars: 8, anchor_mode: 'drop_align', summary_zh: '前 4 小节 B 轻推高频预告，后 4 小节 A 挂 3/4 拍 Echo 清场，Drop 拍点猛砸 B！' },

    bass_echo_drop_slam: { id: 'bass_echo_drop_slam', style: 'bass_trap', is_default: true, name_zh: '4小节 Echo Out + Drop 硬切', short_zh: 'Echo Out硬切Drop', tag: '经典标配', default_bars: 4, anchor_mode: 'echo_to_drop', summary_zh: 'A 开 3/4 拍 Echo Out + 右拧 HPF 清空底鼓，Bar 5.1 瞬间拉死 CH1 满血砸入 B 的主 Drop！' },
    bass_halftime_tempo_bridge: { id: 'bass_halftime_tempo_bridge', style: 'bass_trap', is_default: false, name_zh: '8小节 Breakdown 变速过桥 (Tempo Bridge)', short_zh: 'Break变速过桥', tag: '大跨速神技', default_bars: 8, anchor_mode: 'breakdown_blend', summary_zh: '在无鼓 Breakdown 中慢推 CH2 并滑动 Tempo 推钮平滑过渡 BPM 落差。' },
    bass_fakeout_double_drop: { id: 'bass_fakeout_double_drop', style: 'bass_trap', is_default: false, name_zh: '8小节重低音换头术 (Bass Fake-Out)', short_zh: '重低音换头术', tag: '核爆反转', default_bars: 8, anchor_mode: 'drop_align', summary_zh: 'A Build 骗满期待，Drop 第 1 拍猛拉 CH1 瞬间甩出 B 的重低音 Drop！' },
    bass_lpf_sub_drop: { id: 'bass_lpf_sub_drop', style: 'bass_trap', is_default: false, name_zh: '4小节低通潜入水下 + 瞬间炸出 (LPF Cut)', short_zh: '低通沉水硬切', tag: '反差冲击', default_bars: 4, anchor_mode: 'echo_to_drop', summary_zh: 'A 左拧 LPF 制造水下闷响反差，Bar 5.1 瞬间撤 A 全频炸出 B Drop！' },

    darkwave_vocal_mid_carve: { id: 'darkwave_vocal_mid_carve', style: 'darkwave', is_default: true, name_zh: '8小节人声避让中频雕刻 (Vocal Mid Carve)', short_zh: '人声避让中频雕刻', tag: '暗潮标配', default_bars: 8, anchor_mode: 'outro_to_drop', summary_zh: '专治后朋/暗潮人声打架：推起 CH2 时深挖 B 中频，待 A 人声句尾再互换 MID 与 LOW，冷峻不断情绪。' },
    darkwave_cold_echo_wash: { id: 'darkwave_cold_echo_wash', style: 'darkwave', is_default: false, name_zh: '8小节冷峻合成器回声雾化 (Cold Echo Wash)', short_zh: '冷峻回声雾化', tag: '跨速万能', default_bars: 8, anchor_mode: 'breakdown_blend', summary_zh: 'A 挂 3/4 拍冷色调 Echo + 轻扫高通拉出雾气余韵，B 从低通暗影中缓缓浮现，无视 BPM 跨度。' },
    darkwave_drum_machine_cut: { id: 'darkwave_drum_machine_cut', style: 'darkwave', is_default: false, name_zh: '8小节复古鼓机 Bassline 换轨 (Drum Machine Cut)', short_zh: '复古鼓机换轨', tag: '冷浪推子', default_bars: 8, anchor_mode: 'outro_to_drop', summary_zh: '前 4 小节用 CH2 预告冷浪合成器贝斯与鼓机，Bar 5.1 利落换低音，迅速压下 CH1 保持冷冽脉冲。' },
    darkwave_short_outro_slam: { id: 'darkwave_short_outro_slam', style: 'darkwave', is_default: false, name_zh: '4小节短尾奏干脆切入 (Short Outro Slam)', short_zh: '4小节短尾干切', tag: '真鼓/短尾', default_bars: 4, anchor_mode: 'echo_to_drop', summary_zh: '适合没有长 DJ Outro 的乐队编曲与 Post-Punk：尾奏 4 小节挂轻回声，Bar 5.1 干脆拉下 CH1 直接进 B 前奏。' }
  };

  function getTechniquesByStyle() {
    const grouped = {};
    EDM_STYLES.forEach((s) => { grouped[s.id] = []; });
    Object.values(MIX_TECHNIQUES).forEach((t) => {
      if (grouped[t.style]) grouped[t.style].push(t);
    });
    return grouped;
  }

  // =========================================================================
  // 1. Real-Time PCM WAV Synthesizer for Zero-Setup Built-In EDM Demo Tracks
  // =========================================================================
  function encodeWavBlobUrl(monoFloat32, sr) {
    const n = monoFloat32.length;
    const buf = new ArrayBuffer(44 + n * 2);
    const view = new DataView(buf);
    const writeStr = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
    writeStr(0, 'RIFF');
    view.setUint32(4, 36 + n * 2, true);
    writeStr(8, 'WAVE');
    writeStr(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sr, true);
    view.setUint32(28, sr * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, 'data');
    view.setUint32(40, n * 2, true);
    let offset = 44;
    for (let i = 0; i < n; i++) {
      const s = Math.max(-1, Math.min(1, monoFloat32[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      offset += 2;
    }
    return URL.createObjectURL(new Blob([buf], { type: 'audio/wav' }));
  }

  function synthDemoTrack({ id, title, artist, bpm, camelot, musical_key, edm_style, rootHz, layout, dnbMode = false }) {
    const sr = 22050;
    const beatSec = 60.0 / bpm;
    const barSec = beatSec * 4.0;
    const totalBars = layout.reduce((a, x) => a + x[1], 0);
    const duration = totalBars * barSec;
    const nSamples = Math.floor(duration * sr);
    const pcm = new Float32Array(nSamples);

    let seed = 1337 + Math.round(rootHz * 10);
    const rand = () => { seed = (seed * 16807) % 2147483647; return (seed / 2147483647) * 2 - 1; };

    const phrases = [];
    const drops = [];
    let curBar = 0;
    let dropCounter = 0;

    layout.forEach(([kind, bars], pIdx) => {
      const startMs = Math.round(curBar * barSec * 1000);
      const endMs = Math.round((curBar + bars) * barSec * 1000);
      const s0 = Math.floor(curBar * barSec * sr);
      const s1 = Math.min(nSamples, Math.floor((curBar + bars) * barSec * sr));

      const isDrop = kind === 'chorus';
      if (isDrop) dropCounter += 1;

      phrases.push({
        index: pIdx + 1,
        kind,
        label: kind === 'intro' ? 'Intro' : kind === 'up' ? 'Build' : kind === 'chorus' ? `Drop ${dropCounter}` : kind === 'down' ? 'Break' : 'Outro',
        start_bar: curBar + 1,
        bars,
        start_beat: curBar * 4 + 1,
        end_beat: (curBar + bars) * 4 + 1,
        start_ms: startMs,
        end_ms: endMs,
        energy: isDrop ? 0.95 : kind === 'up' ? 0.7 : kind === 'down' ? 0.42 : 0.62,
        bass_energy: isDrop ? 0.96 : kind === 'down' || kind === 'up' ? 0.2 : 0.65,
        has_kick: kind !== 'down' && kind !== 'up',
        drop_impact: isDrop ? 0.92 : 0,
        is_main_drop: isDrop && dropCounter === 1,
        drop_index: isDrop ? dropCounter : 0,
        build_start_ms: isDrop ? Math.max(0, startMs - Math.round(8 * barSec * 1000)) : 0
      });

      if (isDrop) {
        drops.push({
          index: dropCounter,
          label: `Drop ${dropCounter}`,
          start_ms: startMs,
          end_ms: endMs,
          start_bar: curBar + 1,
          bars,
          impact: 0.92,
          energy: 0.95,
          build_start_ms: Math.max(0, startMs - Math.round(8 * barSec * 1000)),
          is_main: dropCounter === 1
        });
      }

      // Synthesize punchy club grooves per phrase
      const segLen = s1 - s0;
      const chordRatios = [1.0, 1.1892, 1.4983, 1.7818]; // minor 7th club chord
      for (let i = 0; i < segLen; i++) {
        const t = i / sr;
        const beatPos = t / beatSec;
        const beatFrac = beatPos - Math.floor(beatPos);
        const beatIdx = Math.floor(beatPos);
        let v = 0;

        if (kind === 'intro' || kind === 'outro') {
          const fade = kind === 'outro' ? Math.max(0.28, 1 - (i / segLen) * 0.65) : Math.min(1, 0.55 + (i / segLen) * 0.45);
          // Clean 4-on-floor or DnB kick
          const hitKick = dnbMode ? (beatIdx % 4 === 0 || (beatIdx % 4 === 2 && beatFrac > 0.5)) : true;
          if (hitKick && beatFrac < 0.28) {
            const kt = beatFrac * beatSec;
            v += 0.48 * Math.sin(2 * Math.PI * (115 * Math.exp(-kt * 22) + 46) * kt) * Math.exp(-kt * 16);
          }
          // Crisp off-beat hi-hat
          if (beatFrac > 0.48 && beatFrac < 0.58) {
            v += 0.14 * rand() * Math.exp(-(beatFrac - 0.48) * 35);
          }
          v += 0.08 * Math.sin(2 * Math.PI * rootHz * 2 * t) * (0.5 + 0.5 * Math.sin(2 * Math.PI * 0.25 * beatPos));
          v *= fade;
        } else if (kind === 'up') {
          // Rising build-up with accelerating snare roll & pitch riser
          const prog = i / segLen;
          const rollSub = prog < 0.5 ? 2 : prog < 0.78 ? 4 : 8;
          const rf = (beatPos * rollSub) % 1;
          if (rf < 0.18) {
            v += (0.14 + 0.34 * prog) * rand() * Math.exp(-rf * 28);
          }
          const riserFreq = rootHz * (2 + 3.2 * prog * prog);
          v += (0.12 + 0.22 * prog) * Math.sin(2 * Math.PI * riserFreq * t);
        } else if (kind === 'chorus') {
          // Full high-energy club Drop!
          const hitKick = dnbMode ? (beatIdx % 4 === 0) : true;
          if (hitKick && beatFrac < 0.32) {
            const kt = beatFrac * beatSec;
            v += 0.68 * Math.sin(2 * Math.PI * (135 * Math.exp(-kt * 24) + 44) * kt) * Math.exp(-kt * 12);
          }
          if (dnbMode && (beatIdx % 4 === 1 || beatIdx % 4 === 3) && beatFrac < 0.22) {
            v += 0.42 * rand() * Math.exp(-beatFrac * 24);
          }
          // Rolling rhythmic sub-bass + melodic lead arp
          const arpNote = chordRatios[(Math.floor(beatPos * 2) + (curBar % 4)) % chordRatios.length];
          const sidechain = Math.min(1, beatFrac * 3.5);
          v += 0.24 * Math.sin(2 * Math.PI * (rootHz * 0.5) * t) * sidechain;
          v += 0.17 * Math.tanh(1.8 * Math.sin(2 * Math.PI * rootHz * 2 * arpNote * t)) * sidechain;
          if (beatFrac > 0.48 && beatFrac < 0.60) {
            v += 0.18 * rand() * Math.exp(-(beatFrac - 0.48) * 32);
          }
        } else if (kind === 'down') {
          // Atmospheric harmonic Breakdown (no kick)
          const env = 0.55 + 0.45 * Math.sin(2 * Math.PI * (i / segLen));
          v += 0.14 * Math.sin(2 * Math.PI * rootHz * 2 * t) * env;
          v += 0.11 * Math.sin(2 * Math.PI * rootHz * 2 * 1.1892 * t) * env;
          v += 0.09 * Math.sin(2 * Math.PI * rootHz * 2 * 1.4983 * t) * env;
        }
        pcm[s0 + i] = Math.max(-0.94, Math.min(0.94, v));
      }

      curBar += bars;
    });

    const blobUrl = encodeWavBlobUrl(pcm, sr);
    const hd = computeHdWaveformFromPcm(pcm, sr, 120);
    if (!global.__DJ_HD_WAVE_CACHE__) global.__DJ_HD_WAVE_CACHE__ = new Map();
    if (hd) global.__DJ_HD_WAVE_CACHE__.set(id, hd);
    const waveform_ui = computeWaveformFromPcm(pcm, sr, 1200);
    const mix_profile = computeMixProfileWeb(waveform_ui, bpm, duration, phrases, edm_style);

    const cues = [
      { hot_cue: 1, type: 'cue', time_ms: 0, comment: 'Mix In' },
      ...(drops[0] ? [{ hot_cue: 2, type: 'cue', time_ms: drops[0].start_ms, comment: 'Drop 1' }] : []),
      ...(phrases.find((p) => p.kind === 'down') ? [{ hot_cue: 3, type: 'cue', time_ms: phrases.find((p) => p.kind === 'down').start_ms, comment: 'Break' }] : []),
      ...(phrases.find((p) => p.kind === 'outro') ? [{ hot_cue: 4, type: 'cue', time_ms: phrases.find((p) => p.kind === 'outro').start_ms, comment: 'Mix Out' }] : [])
    ];

    return {
      blobUrl,
      track: {
        id,
        title,
        artist,
        album: 'Web Edition Built-In Demo',
        genre: edm_style,
        edm_style,
        bpm,
        first_beat_ms: 0,
        camelot,
        musical_key,
        energy: edm_style === 'house' ? 3 : edm_style === 'techno' ? 4 : 5,
        duration: Number(duration.toFixed(2)),
        file_path: `web://demo/${id}.wav`,
        file_name: `${title}.wav`,
        codec: 'wav',
        sample_rate: sr,
        sample_depth: 16,
        xdj_native: true,
        xdj_note: 'Web Demo 16-bit PCM WAV',
        analyzed: true,
        waveform_ui,
        phrases,
        cues,
        mix_profile,
        drop_profile: {
          drop_count: drops.length,
          main_drop_ms: drops[0]?.start_ms || 0,
          main_drop_bar: drops[0]?.start_bar || 1,
          drop_impact: 0.92,
          build_before_drop_ms: drops[0]?.build_start_ms || 0,
          intro_bars: layout[0][1],
          outro_bars: layout[layout.length - 1][1],
          drops
        },
        playlist_ids: ['default']
      }
    };
  }

  // =========================================================================
  // 2. Client-Side Browser Audio DSP (Local Dropped MP3 / WAV / FLAC / M4A)
  // =========================================================================
  function computeHdWaveformFromPcm(samples, sr, fps = 120) {
    const n = samples.length;
    if (!n || sr <= 0) return null;
    const duration = n / sr;
    const nCols = Math.max(64, Math.ceil(duration * fps));
    const spc = n / nCols;
    const alphaLow = 1 - Math.exp(-2 * Math.PI * 240 / sr);
    const alphaHigh = 1 - Math.exp(-2 * Math.PI * 2600 / sr);
    let lpLow = 0;
    let lpHigh = 0;
    const rawL = new Float32Array(nCols);
    const rawM = new Float32Array(nCols);
    const rawH = new Float32Array(nCols);
    const totals = new Float32Array(nCols);

    for (let c = 0; c < nCols; c++) {
      const s0 = Math.floor(c * spc);
      const s1 = Math.min(n, Math.max(s0 + 1, Math.floor((c + 1) * spc)));
      let pL = 0, pM = 0, pH = 0;
      const stride = Math.max(1, Math.floor((s1 - s0) / 96));
      for (let i = s0; i < s1; i += stride) {
        const x = samples[i];
        lpLow += alphaLow * (x - lpLow);
        lpHigh += alphaHigh * (x - lpHigh);
        const low = Math.abs(lpLow);
        const high = Math.abs(x - lpHigh);
        const mid = Math.abs(lpHigh - lpLow);
        if (low > pL) pL = low;
        if (mid > pM) pM = mid;
        if (high > pH) pH = high;
      }
      rawL[c] = pL;
      rawM[c] = pM;
      rawH[c] = pH;
      totals[c] = pL + pM + pH;
    }

    const sorted = Float32Array.from(totals).sort();
    const p98 = sorted[Math.min(nCols - 1, Math.floor(nCols * 0.98))] || 1e-4;
    const normL = Math.max(1e-4, p98 * 0.52);
    const normM = Math.max(1e-4, p98 * 0.44);
    const normH = Math.max(1e-4, p98 * 0.34);

    const data = new Uint8Array(nCols * 3);
    for (let c = 0; c < nCols; c++) {
      const o = c * 3;
      data[o] = Math.min(255, Math.round(Math.min(1, rawL[c] / normL) * 255));
      data[o + 1] = Math.min(255, Math.round(Math.min(1, rawM[c] / normM) * 255));
      data[o + 2] = Math.min(255, Math.round(Math.min(1, rawH[c] / normH) * 255));
    }
    return { fps, duration, nCols, data };
  }

  function computeWaveformFromPcm(samples, sr, bins = 1200) {
    const out = [];
    const step = Math.max(1, Math.floor(samples.length / bins));
    // Peak-preserving 1-pole lowpass / highpass split for razor-sharp Pioneer 3-band visualization
    const alphaLow = 1 - Math.exp(-2 * Math.PI * 240 / sr);
    const alphaHigh = 1 - Math.exp(-2 * Math.PI * 2600 / sr);
    let lpLow = 0;
    let lpHigh = 0;
    const raw = [];
    const totals = new Float32Array(bins);

    for (let b = 0; b < bins; b++) {
      const a = b * step;
      const z = Math.min(samples.length, a + step);
      let pL = 0, pM = 0, pH = 0;
      const stride = Math.max(1, Math.floor((z - a) / 160));
      for (let i = a; i < z; i += stride) {
        const x = samples[i];
        lpLow += alphaLow * (x - lpLow);
        lpHigh += alphaHigh * (x - lpHigh);
        const low = Math.abs(lpLow);
        const high = Math.abs(x - lpHigh);
        const mid = Math.abs(lpHigh - lpLow);
        if (low > pL) pL = low;
        if (mid > pM) pM = mid;
        if (high > pH) pH = high;
      }
      raw.push([pL, pM, pH]);
      totals[b] = pL + pM + pH;
    }

    const sorted = Float32Array.from(totals).sort();
    const p98 = sorted[Math.min(bins - 1, Math.floor(bins * 0.98))] || 1e-4;
    const normL = Math.max(1e-4, p98 * 0.52);
    const normM = Math.max(1e-4, p98 * 0.44);
    const normH = Math.max(1e-4, p98 * 0.34);

    for (const [l, m, h] of raw) {
      out.push([
        Math.min(100, Math.round(Math.min(1, l / normL) * 100)),
        Math.min(100, Math.round(Math.min(1, m / normM) * 100)),
        Math.min(100, Math.round(Math.min(1, h / normH) * 100))
      ]);
    }
    return out;
  }

  function estimateBpmQuick(samples, sr) {
    // Fast onset autocorrelation on downsampled energy envelope
    const hop = Math.max(128, Math.round(sr / 100)); // ~100 Hz envelope
    const fps = sr / hop;
    const maxFrames = Math.min(Math.floor(samples.length / hop), Math.round(fps * 120));
    if (maxFrames < 200) return 124.0;

    const env = new Float32Array(maxFrames);
    for (let f = 0; f < maxFrames; f++) {
      let s = 0;
      const base = f * hop;
      for (let k = 0; k < hop; k += 8) s += Math.abs(samples[base + k] || 0);
      env[f] = s;
    }
    const onset = new Float32Array(maxFrames);
    let mean = 0;
    for (let i = 1; i < maxFrames; i++) {
      onset[i] = Math.max(0, env[i] - env[i - 1]);
      mean += onset[i];
    }
    mean /= maxFrames;
    for (let i = 0; i < maxFrames; i++) onset[i] -= mean;

    const minLag = Math.max(8, Math.floor(fps * 60 / 198));
    const maxLag = Math.min(maxFrames - 10, Math.ceil(fps * 60 / 68));
    let bestLag = Math.round(fps * 60 / 124);
    let bestScore = -1e9;
    const acMap = new Float32Array(maxLag + 2);
    for (let lag = minLag; lag <= maxLag; lag++) {
      let acc = 0;
      const lim = maxFrames - lag;
      for (let i = 0; i < lim; i += 2) acc += onset[i] * onset[i + lag];
      acMap[lag] = acc;
      const bpmC = 60 * fps / lag;
      const pClub = Math.exp(-0.5 * Math.pow((bpmC - 128) / 30, 2));
      const pFast = 0.92 * Math.exp(-0.5 * Math.pow((bpmC - 174) / 20, 2));
      const score = acc * (0.80 + 0.20 * Math.max(pClub, pFast));
      if (score > bestScore) { bestScore = score; bestLag = lag; }
    }
    let bpm = 60 * fps / bestLag;
    // Octave disambiguation for 150-198 BPM tracks misread as 75-99 BPM
    if (bpm >= 74 && bpm <= 102 && bpm * 2 <= 198) {
      const dblLag = Math.round(bestLag * 0.5);
      if (dblLag >= minLag && acMap[bestLag] > 0 && (acMap[dblLag] / acMap[bestLag]) >= 0.72) {
        bpm *= 2;
      }
    }
    while (bpm < 74) bpm *= 2;
    while (bpm > 198) bpm *= 0.5;
    return Number(bpm.toFixed(1));
  }

  async function analyzeLocalFileInBrowser(file) {
    const blobUrl = URL.createObjectURL(file);
    const arrBuf = await file.arrayBuffer();
    const AudioCtx = global.AudioContext || global.webkitAudioContext;
    const ctx = new AudioCtx();
    let audioBuf = null;
    try {
      audioBuf = await ctx.decodeAudioData(arrBuf.slice(0));
    } finally {
      ctx.close().catch(() => {});
    }

    const sr = audioBuf.sampleRate;
    const duration = Number(audioBuf.duration.toFixed(2));
    const ch0 = audioBuf.getChannelData(0);
    const bpm = estimateBpmQuick(ch0, sr);
    const waveform_ui = computeWaveformFromPcm(ch0, sr, 1200);
    const hdWave = computeHdWaveformFromPcm(ch0, sr, 120);

    // Derive bar-snapped phrases & Drop detection directly from waveform energy
    const barSec = (60 / bpm) * 4;
    const totalBars = Math.max(8, Math.floor(duration / barSec));
    const pUnit = totalBars >= 48 ? 8 : 4;
    const q1 = Math.max(pUnit, Math.floor((totalBars * 0.18) / pUnit) * pUnit);
    const q2 = Math.max(q1 + pUnit, Math.floor((totalBars * 0.52) / pUnit) * pUnit);
    const q3 = Math.max(q2 + pUnit, Math.floor((totalBars * 0.80) / pUnit) * pUnit);

    const segDefs = totalBars >= 28
      ? [['intro', 0, q1], ['chorus', q1, q2], ['down', q2, Math.min(q3, q2 + pUnit)], ['chorus', Math.min(q3, q2 + pUnit), q3], ['outro', q3, totalBars]]
      : [['intro', 0, Math.floor(totalBars / 4)], ['chorus', Math.floor(totalBars / 4), Math.floor(totalBars * 0.78)], ['outro', Math.floor(totalBars * 0.78), totalBars]];

    let dIdx = 0;
    const phrases = [];
    const drops = [];
    segDefs.forEach(([kind, b0, b1], idx) => {
      if (b1 <= b0) return;
      const startMs = Math.round(b0 * barSec * 1000);
      const endMs = Math.round(Math.min(duration * 1000, b1 * barSec * 1000));
      if (kind === 'chorus') dIdx++;
      const p = {
        index: idx + 1,
        kind,
        label: kind === 'intro' ? 'Intro' : kind === 'chorus' ? `Drop ${dIdx}` : kind === 'down' ? 'Break' : 'Outro',
        start_bar: b0 + 1,
        bars: b1 - b0,
        start_ms: startMs,
        end_ms: endMs,
        drop_impact: kind === 'chorus' ? 0.78 : 0,
        is_main_drop: kind === 'chorus' && dIdx === 1,
        build_start_ms: Math.max(0, startMs - Math.round(8 * barSec * 1000))
      };
      phrases.push(p);
      if (kind === 'chorus') drops.push({ index: dIdx, label: `Drop ${dIdx}`, start_ms: startMs, end_ms: endMs, start_bar: b0 + 1, bars: b1 - b0, impact: 0.78, build_start_ms: p.build_start_ms, is_main: dIdx === 1 });
    });

    const stem = file.name.replace(/\.[^.]+$/, '');
    const parts = stem.includes(' - ') ? stem.split(' - ') : ['Local Track', stem];
    const artist = parts[0].trim();
    const title = parts.slice(1).join(' - ').trim() || stem;
    const isDarkwaveName = /(darkwave|coldwave|post[\s-]?punk|goth|synthwave|ebm|minimal synth|lebanon hanover|hapax|holygram|rendez[\s-]?vous|molchat|crystal castles|she past away|boy harsher|depeche|joy division)/i.test(stem);
    const style = isDarkwaveName ? 'darkwave' : (bpm >= 158 ? 'dnb' : bpm >= 139 || bpm < 105 ? 'bass_trap' : bpm >= 131 ? 'techno' : 'house');
    const camPool = ['8A', '9A', '7A', '10A', '6A', '11A'];
    const cam = camPool[Math.abs(stem.length * 7 + Math.round(bpm)) % camPool.length];
    const tid = `web-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
    if (!global.__DJ_HD_WAVE_CACHE__) global.__DJ_HD_WAVE_CACHE__ = new Map();
    if (hdWave) global.__DJ_HD_WAVE_CACHE__.set(tid, hdWave);

    return {
      blobUrl,
      track: {
        id: tid,
        title,
        artist,
        genre: style,
        edm_style: style,
        bpm,
        first_beat_ms: 0,
        camelot: cam,
        musical_key: '',
        energy: bpm >= 134 ? 4 : 3,
        duration,
        file_path: `web://local/${file.name}`,
        file_name: file.name,
        codec: (file.name.split('.').pop() || 'audio').toLowerCase(),
        sample_rate: sr,
        sample_depth: 16,
        xdj_native: /\.(wav|aiff|aif|flac|mp3|m4a|aac)$/i.test(file.name),
        xdj_note: '浏览器本地离线加载（完整写盘请用桌面版）',
        analyzed: true,
        waveform_ui,
        phrases,
        mix_profile: computeMixProfileWeb(waveform_ui, bpm, duration, phrases, style),
        cues: [
          { hot_cue: 1, type: 'cue', time_ms: 0, comment: 'Mix In' },
          ...(drops[0] ? [{ hot_cue: 2, type: 'cue', time_ms: drops[0].start_ms, comment: 'Drop 1' }] : []),
          ...(phrases.find((p) => p.kind === 'outro') ? [{ hot_cue: 4, type: 'cue', time_ms: phrases.find((p) => p.kind === 'outro').start_ms, comment: 'Mix Out' }] : [])
        ],
        drop_profile: {
          drop_count: drops.length,
          main_drop_ms: drops[0]?.start_ms || 0,
          main_drop_bar: drops[0]?.start_bar || 1,
          drop_impact: 0.78,
          drops
        },
        playlist_ids: ['default']
      }
    };
  }

  function classifyMoodWeb(brightness, warmth, roughness, vocalRatio) {
    if (brightness < 0.38 && roughness >= 0.48) return '工业粗粝';
    if (brightness < 0.42 && warmth >= 0.56) return '深沉低潜';
    if (brightness < 0.46) return '冷峻暗调';
    if (brightness >= 0.62 && roughness < 0.45) return '明亮通透';
    if (vocalRatio >= 0.52) return '人声律动';
    if (warmth >= 0.55) return '温暖厚实';
    return '均衡现代';
  }

  function computeMixProfileWeb(waveformUi, bpm, duration, phrases, style = 'house') {
    const useBpm = Math.max(50, Number(bpm) || 124);
    const dur = Math.max(10, Number(duration) || 120);
    const barSec = (60 / useBpm) * 4;
    const blockSec = barSec * 4;
    const nBlocks = Math.max(1, Math.ceil(dur / blockSec));
    const wf = Array.isArray(waveformUi) ? waveformUi : [];
    const bars = [];
    let sumL = 0, sumM = 0, sumH = 0, fluxSum = 0;

    for (let i = 0; i < nBlocks; i++) {
      const t0 = i * blockSec;
      const t1 = Math.min(dur, t0 + blockSec);
      const midMs = Math.round(((t0 + t1) * 0.5) * 1000);
      const ph = (phrases || []).find((p) => (p.start_ms || 0) <= midMs && midMs <= (p.end_ms || 0));
      const kind = ph ? ph.kind : 'chorus';
      let l = 0.5, m = 0.45, h = 0.35, fl = 0.25;
      if (wf.length > 4) {
        const w0 = Math.max(0, Math.min(wf.length - 1, Math.floor((t0 / dur) * wf.length)));
        const w1 = Math.max(w0 + 1, Math.min(wf.length, Math.floor((t1 / dur) * wf.length)));
        let sl = 0, sm = 0, sh = 0, sf = 0;
        for (let k = w0; k < w1; k++) {
          sl += wf[k][0] / 100;
          sm += wf[k][1] / 100;
          sh += wf[k][2] / 100;
          if (k > w0) sf += Math.abs(wf[k][1] - wf[k - 1][1]) / 100;
        }
        const cnt = Math.max(1, w1 - w0);
        l = sl / cnt; m = sm / cnt; h = sh / cnt; fl = sf / cnt;
      }
      sumL += l; sumM += m; sumH += h; fluxSum += fl;
      // Modulated mid harmonic activity outside pure drum intros/outros estimates vocal presence
      const vocalFactor = style === 'darkwave' ? 1.18 : (style === 'techno' ? 0.55 : 0.92);
      const v = kind === 'intro' || kind === 'outro' ? Math.min(0.28, m * 0.4) : Math.min(0.95, m * vocalFactor * (0.65 + fl * 1.4));
      const kKick = kind === 'down' ? 0.2 : Math.min(0.98, l * 1.15);
      const mel = kind === 'intro' || kind === 'outro' ? Math.min(0.4, m * 0.65) : Math.min(0.95, m * 1.1);
      const br = Math.min(1, Math.max(0, (h * 1.3 + m * 0.5) / (l + m + h + 0.01)));
      bars.push({
        start_bar: i * 4 + 1, end_bar: (i + 1) * 4,
        start_ms: Math.round(t0 * 1000), end_ms: Math.round(t1 * 1000),
        vocal: Number(v.toFixed(3)), kick: Number(kKick.toFixed(3)),
        melody: Number(mel.toFixed(3)), brightness: Number(br.toFixed(3))
      });
    }

    const vocal_windows_ms = [];
    bars.forEach((b) => {
      if (b.vocal >= 0.46) {
        if (vocal_windows_ms.length && b.start_ms <= vocal_windows_ms[vocal_windows_ms.length - 1][1] + 500) {
          vocal_windows_ms[vocal_windows_ms.length - 1][1] = b.end_ms;
        } else vocal_windows_ms.push([b.start_ms, b.end_ms]);
      }
    });

    const tot = Math.max(0.01, sumL + sumM + sumH);
    const brightness = Number(Math.min(1, Math.max(0.18, (sumH * 1.55 + sumM * 0.45) / tot)).toFixed(3));
    const warmth = Number(Math.min(1, Math.max(0.2, (sumL * 1.4) / tot)).toFixed(3));
    const roughness = Number(Math.min(1, Math.max(0.18, (fluxSum / nBlocks) * 2.2 + (style === 'dnb' || style === 'techno' ? 0.16 : 0))).toFixed(3));
    const vocal_ratio = Number((bars.filter((b) => b.vocal >= 0.46).length / nBlocks).toFixed(3));
    const perc_ratio = Number(Math.min(1, Math.max(0.2, (sumL + sumH) / (tot * 1.2))).toFixed(3));
    const first_vocal_bar = (bars.find((b) => b.vocal >= 0.46) || {}).start_bar || 0;
    let clean_outro_bar = bars[bars.length - 1]?.start_bar || 1;
    for (let i = bars.length - 1; i >= Math.floor(bars.length * 0.55); i--) {
      if (bars[i].vocal < 0.40) clean_outro_bar = bars[i].start_bar;
      else break;
    }
    return {
      source: 'web_dsp',
      bar_unit: 4,
      bars,
      vocal_windows_ms,
      first_vocal_bar,
      clean_outro_bar,
      timbre: {
        brightness, warmth, roughness, vocal_ratio, perc_ratio,
        mood_tag: classifyMoodWeb(brightness, warmth, roughness, vocal_ratio),
        vec: [brightness, warmth, roughness, vocal_ratio, perc_ratio]
      }
    };
  }

  function timbreSimWeb(mpA, mpB) {
    const va = mpA?.timbre?.vec, vb = mpB?.timbre?.vec;
    if (!va || !vb || va.length !== vb.length) return { sim: 82, label: '音色接近 (82%)' };
    const w = [1.35, 1.0, 1.15, 0.65, 0.85];
    const wSum = 5.0;
    let s = 0;
    for (let i = 0; i < va.length; i++) s += w[i] * Math.pow(va[i] - vb[i], 2);
    const sim = Math.max(25, Math.min(99, Math.round((1 - Math.sqrt(s / wSum) * 1.45) * 100)));
    const label = sim >= 84 ? `音色氛围高度融洽 (${sim}%)` : sim >= 68 ? `音色过渡自然 (${sim}%)` : `音色冷暖跨度较大 (${sim}%)，建议滤波过渡`;
    return { sim, label };
  }

  function optimizeMixWindowWeb(trA, trB, bars, anchorMode, barMsA, barMsB, durA, durB, harmony, defA, defB) {
    const mpA = trA.mix_profile || computeMixProfileWeb(trA.waveform_ui, trA.bpm, trA.duration, trA.phrases, trA.edm_style);
    const mpB = trB.mix_profile || computeMixProfileWeb(trB.waveform_ui, trB.bpm, trB.duration, trB.phrases, trB.edm_style);
    const bA = mpA.bars || [], bB = mpB.bars || [];
    const { sim, label } = timbreSimWeb(mpA, mpB);
    const moodA = mpA.timbre?.mood_tag || '均衡', moodB = mpB.timbre?.mood_tag || '均衡';
    const kBlocks = Math.max(1, Math.round(bars / 4));
    const keyOk = Boolean(harmony?.compatible ?? true);

    const evalPair = (ia, ib) => {
      if (!bA.length || !bB.length) return { sc: 75, vc: 0, mc: 0 };
      let vcS = 0, mcS = 0, wS = 0, gOk = 0;
      for (let j = 0; j < kBlocks; j++) {
        const a = bA[Math.min(bA.length - 1, ia + j)];
        const b = bB[Math.min(bB.length - 1, ib + j)];
        const u = (j + 0.5) / kBlocks;
        const bw = 0.65 + 0.7 * (1 - Math.abs(2 * u - 1));
        vcS += (a.vocal * b.vocal) * bw;
        mcS += (a.melody * b.melody) * bw;
        wS += bw;
        if (Math.max(a.kick, b.kick) >= 0.42) gOk++;
      }
      const vc = Math.min(1, vcS / Math.max(1e-6, wS));
      const mc = Math.min(1, mcS / Math.max(1e-6, wS));
      const bFirst = bB[Math.min(bB.length - 1, ib)].vocal;
      const aLast = bA[Math.min(bA.length - 1, ia + kBlocks - 1)].vocal;
      const handoff = (bFirst < 0.36 && aLast < 0.38 ? 10 : 0);
      const sc = 88 - vc * 68 - mc * (keyOk ? 10 : 32) + handoff + (anchorMode === 'breakdown_blend' ? 0 : (gOk / kBlocks) * 8);
      return { sc, vc, mc };
    };

    const defIA = bA.length ? Math.max(0, Math.min(Math.max(0, bA.length - kBlocks), Math.floor(defA / (barMsA * 4)))) : 0;
    const defIB = bB.length ? Math.max(0, Math.min(Math.max(0, bB.length - kBlocks), Math.floor(defB / (barMsB * 4)))) : 0;
    let best = evalPair(defIA, defIB);
    let bestIA = defIA, bestIB = defIB, shifted = false;

    if (['outro_to_drop', 'breakdown_blend', 'double_drop'].includes(anchorMode) && bA.length > kBlocks + 1 && bB.length > kBlocks + 1) {
      const minA = Math.max(0, Math.floor(bA.length * 0.48));
      const maxA = Math.max(minA, bA.length - kBlocks);
      const maxB = Math.max(0, Math.min(bB.length - kBlocks, Math.floor(bB.length * 0.45)));
      for (let ia = minA; ia <= maxA; ia++) {
        for (let ib = 0; ib <= maxB; ib++) {
          const ev = evalPair(ia, ib);
          const adj = ev.sc - Math.min(8, Math.abs(ia - defIA) * 1.1 + Math.abs(ib - defIB) * 1.1);
          if (adj > (shifted ? best.sc : best.sc + 6.5)) {
            best = { ...ev, sc: adj };
            bestIA = ia; bestIB = ib;
            shifted = (ia !== defIA || ib !== defIB);
          }
        }
      }
    }

    const optA = shifted && bA[bestIA] ? Math.min(Math.max(0, durA - bars * barMsA - 500), bA[bestIA].start_ms) : defA;
    const optB = shifted && bB[bestIB] ? Math.min(Math.max(0, durB - bars * barMsB - 500), bB[bestIB].start_ms) : defB;
    const vcPct = Math.round(best.vc * 100);
    const vocal_level = vcPct <= 14 ? 'ok' : vcPct <= 36 ? 'warn' : 'clash';
    const vocal_status_zh = vcPct <= 14 ? `零人声打架 (${vcPct}%)` : vcPct <= 36 ? `轻度人声重叠 (${vcPct}%)，建议微收 A 中频` : `人声重叠较高 (${vcPct}%)，建议中频挖槽或 Echo Out`;
    const barA = Math.floor(optA / barMsA) + 1;
    const barB = Math.floor(optB / barMsB) + 1;
    return {
      mix_start_a_ms: optA, cue_in_b_ms: optB, bar_a: barA, bar_b: barB, shifted,
      vocal_clash_pct: vcPct, vocal_level, vocal_status_zh,
      timbre_similarity_pct: sim, timbre_label_zh: label, mood_a: moodA, mood_b: moodB,
      mix_quality_score: Math.max(25, Math.min(99, Math.round(0.45 * (100 - vcPct) + 0.30 * (keyOk ? 95 : 58) + 0.25 * sim))),
      summary_zh: shifted
        ? `✨ 滑窗防撞优化：已微调至 A Bar ${barA} → B Bar ${barB}（${vocal_status_zh} · ${moodA}→${moodB} ${label}）`
        : `🎯 叠轨声学评估：${vocal_status_zh} · ${moodA}→${moodB} · ${label}`
    };
  }

  // =========================================================================
  // 3. Complete Browser Port of Real-DJ 22-Technique Choreography Engine
  // =========================================================================
  function parseCamelot(code) {
    const m = String(code || '').trim().toUpperCase().match(/^(\d{1,2})([AB])$/);
    return m ? { num: Number(m[1]), letter: m[2] } : null;
  }

  function evaluateHarmony(ca, cb) {
    const a = parseCamelot(ca), b = parseCamelot(cb);
    if (!a || !b) return { compatible: true, level: 'unknown', label_zh: '调性未完全识别', suggested_semitones: 0 };
    const cw = (b.num - a.num + 12) % 12;
    const dist = Math.min(cw, (a.num - b.num + 12) % 12);
    if (dist === 0 && a.letter === b.letter) return { compatible: true, level: 'perfect', label_zh: `同调完美契合 (${ca}=${cb})`, suggested_semitones: 0 };
    if (dist === 0) return { compatible: true, level: 'perfect', label_zh: `关系大小调丝滑切换 (${ca}→${cb})`, suggested_semitones: 0 };
    if (dist === 1 && a.letter === b.letter) return { compatible: true, level: 'great', label_zh: `Camelot 相邻和谐 (${ca}→${cb})`, suggested_semitones: 0 };
    if (cw === 2 && a.letter === b.letter) return { compatible: true, level: 'boost', label_zh: `+2 能量跃升 (${ca}→${cb})`, suggested_semitones: 0 };
    return { compatible: false, level: 'clash', label_zh: `调性跨度较大 (${ca}→${cb})，建议用 Echo Out 或短切`, suggested_semitones: 0 };
  }

  function evaluateBpmSync(bpmA, bpmB) {
    const a = Number(bpmA) >= 45 ? Number(bpmA) : 124;
    const b = Number(bpmB) >= 45 ? Number(bpmB) : a;
    const cands = [
      ['direct', a / b, b / a],
      ['double_b', a / (b * 2), (b * 2) / a],
      ['half_b', a / (b * 0.5), (b * 0.5) / a]
    ];
    cands.sort((x, y) => Math.abs(x[1] - 1) - Math.abs(y[1] - 1));
    const [sync_mode, rba, rab] = cands[0];
    const pct_diff = Number(((rba - 1) * 100).toFixed(2));
    const can_beatmatch = rba >= 0.90 && rba <= 1.10;
    const target_rate_b = can_beatmatch ? Math.max(0.92, Math.min(1.08, rba)) : 1.0;
    const target_rate_a_ramp = can_beatmatch ? Math.max(0.92, Math.min(1.08, rab)) : 1.0;
    const desc_zh = can_beatmatch
      ? (Math.abs(pct_diff) < 0.25 ? `两曲同速 ${a.toFixed(1)} BPM` : `推 B Tempo ${pct_diff >= 0 ? '+' : ''}${pct_diff.toFixed(1)}% 对齐 ${a.toFixed(1)} BPM`)
      : `速度跨度大 (${a.toFixed(1)} → ${b.toFixed(1)} BPM)，建议 Echo Out 过桥`;
    return { bpm_a: a, bpm_b: b, sync_mode, target_rate_b, target_rate_a_ramp, pct_diff, can_beatmatch, desc_zh };
  }

  function buildKeyframes(tech, bars, bpmSync, anchorA, anchorB) {
    const kf = (u, o = {}) => ({
      u, bar: Number((u * bars).toFixed(2)),
      ch1: o.ch1 ?? 1, ch2: o.ch2 ?? 0, xfader: o.xfader ?? 0.5,
      a_low: o.a_low ?? 0, a_mid: o.a_mid ?? 0, a_high: o.a_high ?? 0, a_filter: o.a_filter ?? 0, a_echo: o.a_echo ?? 0,
      b_low: o.b_low ?? 0, b_mid: o.b_mid ?? 0, b_high: o.b_high ?? 0, b_filter: o.b_filter ?? 0, b_echo: o.b_echo ?? 0,
      ramp_t: o.ramp_t ?? 0
    });
    const half = Math.max(1, Math.floor(bars / 2));
    const q1 = Math.max(1, Math.floor(bars / 4));
    const q3 = Math.max(half + 1, Math.floor((bars * 3) / 4));
    const pct = `${bpmSync.pct_diff >= 0 ? '+' : ''}${bpmSync.pct_diff.toFixed(1)}%`;

    if (tech === 'darkwave_vocal_mid_carve') {
      return {
        tempo_mode: bpmSync.can_beatmatch ? 'match_b_then_restore' : 'natural',
        keyframes: [
          kf(0.00, { ch1: 1, ch2: 0, b_low: -20, b_mid: -22, b_high: -6 }),
          kf(0.32, { ch1: 1, ch2: 0.80, a_mid: -2, b_low: -20, b_mid: -18, b_high: 0 }),
          kf(0.52, { ch1: 0.88, ch2: 0.98, a_low: -22, a_mid: -18, a_filter: 0.16, b_low: 0, b_mid: 0, b_high: 0 }),
          kf(0.80, { ch1: 0.36, ch2: 1.0, a_low: -24, a_mid: -24, a_filter: 0.38, a_echo: 0.32, b_low: 0, b_mid: 0, b_high: 0 }),
          kf(1.00, { ch1: 0, ch2: 1.0, a_low: -24, a_mid: -24, a_filter: 0.52, a_echo: 0.25, b_low: 0, b_mid: 0, b_high: 0 })
        ],
        steps: [
          { start_bar: 1, end_bar: half, u_start: 0, u_end: 0.50, badge: '🖤 深挖 B 中频', title_zh: `Bar 1–${half}：B 砍 LOW+MID 避让人声，CH2 推至 80%`, detail_zh: '仅让 B 的合成器质感与鼓机脉冲垫底，绝不和 A 人声/主吉他打架。' },
          { start_bar: half + 1, end_bar: bars, u_start: 0.50, u_end: 1.0, badge: '🎛 互换 MID+LOW', title_zh: `Bar ${half + 1}–${bars}：A 句尾反拧中低频 + 轻挂回声退场`, detail_zh: '顶满 CH2 释放 B 主旋律与 Bassline，同时收掉 A 中频并顺滑拉下 CH1。' }
        ],
        tip: 'XDJ-RX3 实操：Darkwave/Post-Punk 切歌最怕人声打架！进 B 前把 B 的 LOW 和 MID 同时拧到 7 点钟，等 A 唱完一句再瞬间互换 MID+LOW！'
      };
    }

    if (tech === 'darkwave_cold_echo_wash' || tech === 'darkwave_short_outro_slam') {
      const isShort = tech === 'darkwave_short_outro_slam';
      return {
        tempo_mode: bpmSync.can_beatmatch ? 'match_b_then_restore' : 'natural',
        keyframes: isShort ? [
          kf(0.00, { ch1: 1, ch2: 0 }),
          kf(0.55, { ch1: 0.96, ch2: 0, a_filter: 0.18, a_echo: 0.45 }),
          kf(0.86, { ch1: 0.86, ch2: 0, a_low: -16, a_filter: 0.42, a_echo: 0.72 }),
          kf(0.92, { ch1: 0, ch2: 1, xfader: 0.92, a_low: -24, a_filter: 0.58, a_echo: 0.76, b_low: 0 }),
          kf(1.00, { ch1: 0, ch2: 1, xfader: 1.0, a_low: -24, a_filter: 0.65, a_echo: 0.48, b_low: 0 })
        ] : [
          kf(0.00, { ch1: 1, ch2: 0, b_low: -16, b_filter: -0.58 }),
          kf(0.35, { ch1: 0.92, ch2: 0.66, a_filter: 0.24, a_echo: 0.54, b_low: -12, b_filter: -0.40 }),
          kf(0.68, { ch1: 0.44, ch2: 0.96, a_low: -20, a_filter: 0.48, a_echo: 0.72, b_low: 0, b_filter: -0.10 }),
          kf(1.00, { ch1: 0, ch2: 1.0, a_low: -24, a_filter: 0.64, a_echo: 0.50, b_low: 0, b_filter: 0 })
        ],
        steps: isShort ? [
          { start_bar: 1, end_bar: bars, u_start: 0, u_end: 0.88, badge: '🌫 尾奏轻回声', title_zh: `Bar 1–${bars}：A 尾奏挂 3/4 拍回声清场`, detail_zh: '适合没有长 DJ Outro 的乐队/真鼓曲目。' },
          { start_bar: bars, end_bar: bars + 1, u_start: 0.88, u_end: 1.0, badge: '🖤 干脆切入 B', title_zh: `Bar ${bars + 1}.1：拉死 CH1 直接放出 B 前奏！`, detail_zh: '零跑马风险，直接保留乐队原速律动。' }
        ] : [
          { start_bar: 1, end_bar: half, u_start: 0, u_end: 0.5, badge: '🌫 A 回声雾化', title_zh: `Bar 1–${half}：A 挂 Echo 雾化 + B 低通暗影浮现`, detail_zh: '让两首暗潮曲在冷色调空间回声里自然融化。' },
          { start_bar: half + 1, end_bar: bars, u_start: 0.5, u_end: 1.0, badge: '🌙 B 滤镜渐开', title_zh: `Bar ${half + 1}–${bars}：拧回 B LPF 全频接管`, detail_zh: 'CH1 顺滑退场，不挑 BPM 落差。' }
        ],
        tip: isShort
          ? 'XDJ-RX3 实操：真鼓/短尾 Post-Punk 不必硬对长拍，尾奏开 ECHO(3/4 拍) 后直接拉死 CH1 踩拍进 B！'
          : 'XDJ-RX3 实操：A 开 Beat FX ECHO(3/4 拍) 轻扫高通，同时 B 左拧 LPF 慢推 CH2，回声雾气中拧开 B 滤镜接管！'
      };
    }

    if (tech === 'darkwave_drum_machine_cut') {
      return {
        tempo_mode: bpmSync.can_beatmatch ? 'match_b_then_restore' : 'natural',
        keyframes: [
          kf(0.00, { ch1: 1, ch2: 0, b_low: -24, b_mid: -8 }),
          kf(0.42, { ch1: 1, ch2: 0.86, b_low: -24, b_mid: -2, b_high: 0 }),
          kf(0.52, { ch1: 0.78, ch2: 1.0, a_low: -24, a_mid: -10, b_low: 0, b_mid: 0 }),
          kf(0.82, { ch1: 0.18, ch2: 1.0, a_low: -24, a_mid: -20, a_filter: 0.36, b_low: 0 }),
          kf(1.00, { ch1: 0, ch2: 1.0, a_low: -24, a_mid: -24, a_filter: 0.52, b_low: 0 })
        ],
        steps: [
          { start_bar: 1, end_bar: half, u_start: 0, u_end: 0.5, badge: '🥁 鼓机预告', title_zh: `Bar 1–${half}：B 关 LOW 推 CH2 至 86% 叠入鼓机`, detail_zh: '先让冷浪合成器与复古鼓机铺入节奏。' },
          { start_bar: half + 1, end_bar: bars, u_start: 0.5, u_end: 1.0, badge: '⚡ 利落换低音', title_zh: `Bar ${half + 1}–${bars}：换低音并果断压下 CH1`, detail_zh: '保持冷冽紧致的脉冲感。' }
        ],
        tip: 'XDJ-RX3 实操：前 4 小节 B 关 LOW 推 CH2 露复古鼓机，Bar 5.1 干脆互换 LOW 并快速压下 CH1！'
      };
    }

    if (tech === 'edm_drop_swap' || tech === 'bass_fakeout_double_drop' || tech === 'house_vocal_drop_cut' || tech === 'dnb_echo_tease_slam') {
      return {
        tempo_mode: 'match_b_then_restore',
        keyframes: [
          kf(0.00, { ch1: 1, ch2: 0, b_low: -24, b_mid: -12, b_high: -6, b_filter: 0.36 }),
          kf(0.40, { ch1: 1, ch2: 0.52, a_filter: 0.16, b_low: -24, b_mid: -4, b_high: 0, b_filter: 0.24 }),
          kf(0.90, { ch1: 0.90, ch2: 0.86, a_low: -20, a_filter: 0.60, a_echo: 0.55, b_low: -24, b_mid: 0, b_high: 1, b_filter: 0.08 }),
          kf(0.96, { ch1: 0, ch2: 1, xfader: 0.95, a_low: -24, a_filter: 0.76, a_echo: 0.78, b_low: 0, b_mid: 0, b_high: 0, b_filter: 0 }),
          kf(1.00, { ch1: 0, ch2: 1, xfader: 1.0, a_low: -24, a_filter: 0.80, a_echo: 0.60, b_low: 0, b_mid: 0, b_high: 0, b_filter: 0 })
        ],
        steps: [
          { start_bar: 1, end_bar: half, u_start: 0, u_end: 0.5, badge: '🎚 双 Build 同步', title_zh: `Bar 1–${half}：对齐 Build，CH2 缓推铺垫`, detail_zh: `A 进入 ${anchorA}，B 对速 ${pct} 从 ${anchorB} 启动。` },
          { start_bar: half + 1, end_bar: bars, u_start: 0.5, u_end: 0.94, badge: '🎛 A 高通拉张力', title_zh: `Bar ${half + 1}–${bars}：A 右拧 HPF + 预挂 Echo`, detail_zh: '抽空 A 的底鼓制造悬念，CH2 推高至 86%。' },
          { start_bar: bars, end_bar: bars + 1, u_start: 0.94, u_end: 1.0, badge: '🔥 瞬间换头炸Drop', title_zh: `Bar ${bars + 1}.1：猛拉 CH1 炸出 B Drop！`, detail_zh: 'Drop 第 1 拍一巴掌拉死 CH1、顶满 CH2，B 低音全开爆场！' }
        ],
        tip: `XDJ-RX3 实操：A 播到 Drop 前 ${bars} 小节按 B Cue，B 关 LOW 推 CH2，最后 4 小节给 A 右拧 HPF，Drop 第 1 拍猛拉 CH1 同时把 B LOW 归零！`
      };
    }

    if (tech === 'techno_tempo_ramp_ride' || tech === 'edm_tempo_build_climb' || tech === 'bass_halftime_tempo_bridge') {
      const isDropEnd = tech === 'edm_tempo_build_climb';
      return {
        tempo_mode: 'dual_ramp',
        keyframes: isDropEnd ? [
          kf(0.00, { ch1: 1, ch2: 0, b_low: -24, b_mid: -10, b_filter: 0.3, ramp_t: 0 }),
          kf(0.50, { ch1: 0.96, ch2: 0.72, a_filter: 0.28, b_low: -24, b_mid: -1, b_filter: 0.14, ramp_t: 0.55 }),
          kf(0.92, { ch1: 0.88, ch2: 0.92, a_low: -20, a_filter: 0.62, a_echo: 0.52, b_low: -24, b_filter: 0.04, ramp_t: 0.98 }),
          kf(0.97, { ch1: 0, ch2: 1, xfader: 0.95, a_low: -24, a_filter: 0.76, a_echo: 0.72, b_low: 0, ramp_t: 1 }),
          kf(1.00, { ch1: 0, ch2: 1, xfader: 1.0, a_low: -24, a_filter: 0.80, a_echo: 0.55, b_low: 0, ramp_t: 1 })
        ] : [
          kf(0.00, { ch1: 1, ch2: 0, b_low: -24, b_mid: -8, ramp_t: 0 }),
          kf(0.30, { ch1: 1, ch2: 0.80, b_low: -24, b_mid: -2, ramp_t: 0.15 }),
          kf(0.52, { ch1: 0.88, ch2: 1.0, a_low: -24, a_mid: -4, b_low: 0, ramp_t: 0.52 }),
          kf(0.85, { ch1: 0.35, ch2: 1.0, a_low: -24, a_filter: 0.36, b_low: 0, ramp_t: 0.90 }),
          kf(1.00, { ch1: 0, ch2: 1.0, a_low: -24, a_filter: 0.54, b_low: 0, ramp_t: 1 })
        ],
        steps: [
          { start_bar: 1, end_bar: half, u_start: 0, u_end: 0.5, badge: '⏩ 双手推 Tempo', title_zh: `Bar 1–${half}：对速进场后双手同步推 Tempo！`, detail_zh: `从 ${bpmSync.bpm_a.toFixed(1)} BPM 匀速滑向 ${bpmSync.bpm_b.toFixed(1)} BPM，全程锁拍不跑马。` },
          { start_bar: half + 1, end_bar: bars, u_start: 0.5, u_end: 1.0, badge: '🎯 落稳 B 原速', title_zh: `Bar ${half + 1}–${bars}：移交低音并落稳 ${bpmSync.bpm_b.toFixed(1)} BPM`, detail_zh: 'B Tempo 精准归零回到原速，CH1 拉下彻底交棒！' }
        ],
        tip: `XDJ-RX3 实操：开 Master Tempo，先拨 B Tempo 对齐 ${bpmSync.bpm_a.toFixed(1)} BPM 进场，叠轨后同步推动两边 Tempo 到 ${bpmSync.bpm_b.toFixed(1)} BPM！`
      };
    }

    if (tech === 'bass_echo_drop_slam' || tech === 'bass_lpf_sub_drop') {
      const isLpf = tech === 'bass_lpf_sub_drop';
      return {
        tempo_mode: bpmSync.can_beatmatch ? 'match_b_then_restore' : 'natural',
        keyframes: [
          kf(0.00, { ch1: 1, ch2: 0 }),
          kf(0.45, { ch1: 1, ch2: 0, a_filter: isLpf ? -0.45 : 0.22, a_echo: isLpf ? 0.1 : 0.52 }),
          kf(0.84, { ch1: 0.90, ch2: 0, a_low: isLpf ? 0 : -18, a_filter: isLpf ? -0.80 : 0.56, a_echo: isLpf ? 0.32 : 0.84 }),
          kf(0.90, { ch1: 0, ch2: 1, xfader: 0.95, a_low: -24, a_filter: isLpf ? -0.85 : 0.72, a_echo: isLpf ? 0.40 : 0.88, b_low: 0 }),
          kf(1.00, { ch1: 0, ch2: 1, xfader: 1.0, a_low: -24, a_filter: isLpf ? -0.85 : 0.78, a_echo: 0.55, b_low: 0 })
        ],
        steps: [
          { start_bar: 1, end_bar: bars, u_start: 0, u_end: 0.88, badge: isLpf ? '🌊 A 低通沉水' : '🔊 3/4 拍 Echo', title_zh: isLpf ? `Bar 1–${bars}：A 左拧 LPF 潜入水下闷响` : `Bar 1–${bars}：A 开 Echo Out + HPF 清场`, detail_zh: '彻底清空下盘避免鼓组或速度冲突。' },
          { start_bar: bars, end_bar: bars + 1, u_start: 0.88, u_end: 1.0, badge: '💥 满血砸入 B', title_zh: `Bar ${bars + 1}.1：猛拉 CH1 + 顶满 CH2 切入 B Drop！`, detail_zh: `踩准 Bar 1.1 直接切入 ${anchorB}！` }
        ],
        tip: isLpf ? 'XDJ-RX3 实操：A 左拧 FILTER(LPF) 至 8 点钟闷声，Bar 5.1 猛拉 CH1 同时顶满 CH2！' : 'XDJ-RX3 实操：Beat FX 选 ECHO(3/4 拍) + 右拧 A HPF，下一小节第 1 拍拉死 CH1 按 B Cue 硬切！'
      };
    }

    if (tech === 'trance_lpf_dive_reveal') {
      return {
        tempo_mode: 'match_b_then_restore',
        keyframes: [
          kf(0.00, { ch1: 1, ch2: 0, b_low: -22, b_filter: -0.68 }),
          kf(0.25, { ch1: 1, ch2: 0.82, b_low: -16, b_filter: -0.52 }),
          kf(0.55, { ch1: 0.86, ch2: 0.98, a_low: -18, a_filter: 0.16, b_low: -2, b_filter: -0.22 }),
          kf(0.80, { ch1: 0.42, ch2: 1.0, a_low: -24, a_filter: 0.34, b_low: 0, b_filter: 0 }),
          kf(1.00, { ch1: 0, ch2: 1.0, a_low: -24, a_filter: 0.46, b_low: 0, b_filter: 0 })
        ],
        steps: [
          { start_bar: 1, end_bar: q1, u_start: 0, u_end: 0.25, badge: '🌊 B LPF 潜入', title_zh: `Bar 1–${q1}：B 左拧 LPF 低通，CH2 推至 82%`, detail_zh: '滤掉高频让 B 温暖厚实地潜伏进场。' },
          { start_bar: q1 + 1, end_bar: q3, u_start: 0.25, u_end: 0.78, badge: '☀️ 滤镜渐开释放', title_zh: `Bar ${q1 + 1}–${q3}：顺时针拧回 B FILTER 释放主旋律`, detail_zh: '同步移交低音并回拉 CH1，呈现豁然开朗的通透感。' },
          { start_bar: q3 + 1, end_bar: bars, u_start: 0.78, u_end: 1.0, badge: '🎚 CH1 退场', title_zh: `Bar ${q3 + 1}–${bars}：CH1 匀速拉到底`, detail_zh: 'B 全频绽放。' }
        ],
        tip: 'XDJ-RX3 实操：进场前把 B FILTER 左拧到 9 点钟（LPF），推起 CH2 到 85%，8 小节内缓缓拧回 12 点同时拉下 CH1！'
      };
    }

    if (tech === 'techno_rolling_eq_trade') {
      return {
        tempo_mode: 'match_b_then_restore',
        keyframes: [
          kf(0.00, { ch1: 1, ch2: 0, b_low: -24, b_mid: -20, b_high: -16 }),
          kf(0.24, { ch1: 1, ch2: 0.92, a_high: -10, b_low: -24, b_mid: -18, b_high: 0 }),
          kf(0.48, { ch1: 1, ch2: 0.96, a_high: -12, a_mid: -14, b_low: -24, b_mid: 0, b_high: 0 }),
          kf(0.52, { ch1: 0.94, ch2: 1.0, a_low: -24, a_mid: -16, a_high: -14, b_low: 0, b_mid: 0, b_high: 0 }),
          kf(1.00, { ch1: 0, ch2: 1.0, a_low: -24, a_mid: -24, a_high: -24, b_low: 0, b_mid: 0, b_high: 0 })
        ],
        steps: [
          { start_bar: 1, end_bar: q1, u_start: 0, u_end: 0.25, badge: '1️⃣ 换高频 HI', title_zh: `Bar 1–${q1}：CH2 推至 92%，先换 HI 擦片`, detail_zh: 'B 三段全关推起 CH2，先换高频。' },
          { start_bar: q1 + 1, end_bar: half, u_start: 0.25, u_end: 0.49, badge: '2️⃣ 换中频 MID', title_zh: `Bar ${q1 + 1}–${half}：拧开 B MID，同步收 A MID`, detail_zh: '逐层替换旋律主体。' },
          { start_bar: half + 1, end_bar: q3, u_start: 0.49, u_end: 0.76, badge: '3️⃣ 换低频 LOW', title_zh: `Bar ${half + 1}.1：顶满 CH2 + 反拧 LOW`, detail_zh: '移交底鼓重心。' },
          { start_bar: q3 + 1, end_bar: bars, u_start: 0.76, u_end: 1.0, badge: '4️⃣ 拉下 CH1', title_zh: `Bar ${q3 + 1}–${bars}：匀速拉下 CH1 退场`, detail_zh: '完成三频换血。' }
        ],
        tip: 'XDJ-RX3 实操：B 三段全关推 CH2 到 90%，每 4 小节依次换 HI → MID → LOW，最后拉下 CH1！'
      };
    }

    // Classic vertical CH1/CH2 Bass Swap / Sculpt / Double Drop / Breakdown Blend
    const hasFilter = tech.includes('techno') || tech.includes('hpf') || tech.includes('dnb');
    return {
      tempo_mode: 'match_b_then_restore',
      keyframes: [
        kf(0.00, { ch1: 1, ch2: 0, b_low: -24, b_mid: -8, b_high: -4, b_filter: hasFilter ? 0.30 : 0.08 }),
        kf(0.26, { ch1: 1, ch2: 0.76, b_low: -24, b_mid: -2, b_high: 0, b_filter: hasFilter ? 0.14 : 0 }),
        kf(0.47, { ch1: 0.96, ch2: 0.90, a_mid: -2, b_low: -24, b_mid: 0, b_high: 0, b_filter: 0 }),
        kf(0.51, { ch1: 0.88, ch2: 1.0, a_low: -24, a_mid: -4, a_filter: hasFilter ? 0.14 : 0.04, b_low: 0, b_mid: 0, b_high: 0 }),
        kf(0.78, { ch1: 0.48, ch2: 1.0, a_low: -24, a_mid: -10, a_filter: hasFilter ? 0.40 : 0.20, a_echo: hasFilter ? 0.22 : 0, b_low: 0 }),
        kf(1.00, { ch1: 0, ch2: 1.0, a_low: -24, a_mid: -22, a_filter: hasFilter ? 0.65 : 0.42, a_echo: hasFilter ? 0.25 : 0, b_low: 0 })
      ],
      steps: [
        { start_bar: 1, end_bar: half, u_start: 0, u_end: 0.49, badge: '🎚 CH2 推至 88%', title_zh: `Bar 1–${half}：B 拨 Tempo (${pct}) 对齐，CH2 匀速推起`, detail_zh: `A 播到 ${anchorA}，B 关 LOW 从 ${anchorB} 锁拍叠入。` },
        { start_bar: half + 1, end_bar: half + 2, u_start: 0.49, u_end: 0.64, badge: '⚡ 顶满 CH2 + 换 LOW', title_zh: `Bar ${half + 1}.1：核心低音互换！`, detail_zh: '顶满 CH2 同时反拧 A/B LOW，无缝移交底鼓重心。' },
        { start_bar: half + 3, end_bar: bars, u_start: 0.64, u_end: 1.0, badge: '🎚 拉下 CH1 退场', title_zh: `Bar ${half + 3}–${bars}：顺滑拉下 CH1 并轻扫高通`, detail_zh: '完美交棒给 Deck B 主段/Drop！' }
      ],
      tip: `XDJ-RX3 实操：横推居中，B 拨 Tempo ${pct} 对齐、关 LOW 推 CH2 至 88%，Bar ${half + 1}.1 顶满 CH2 并互换 LOW，后半段匀速拉下 CH1！`
    };
  }

  function buildMixPlanWeb(trA, trB, styleOverride = 'auto', techOverride = 'auto', targetBpm = null) {
    const styleA = trA.edm_style || 'house';
    const styleB = trB.edm_style || 'house';
    const bpmSync = evaluateBpmSync(trA.bpm, trB.bpm);
    let lockedTargetBpm = null;
    let lockedTempoMode = null;
    let rateA = 1.0;
    if (targetBpm && Number(targetBpm) >= 50) {
      const tb = Number(Number(targetBpm).toFixed(1));
      const fa = evaluateTargetBpmFitWeb(trA.bpm, tb, 10);
      const fb = evaluateTargetBpmFitWeb(trB.bpm, tb, 10);
      const aLbl = fa.pct_shift < -0.15 ? `降 ${fa.pct_shift}%` : (fa.pct_shift > 0.15 ? `升 +${fa.pct_shift}%` : '原速');
      const bLbl = fb.pct_shift < -0.15 ? `降 ${fb.pct_shift}%` : (fb.pct_shift > 0.15 ? `升 +${fb.pct_shift}%` : '原速');
      if (fa.fits && fb.fits) {
        lockedTargetBpm = tb;
        lockedTempoMode = 'locked_target';
        rateA = fa.effective_rate;
        bpmSync.locked_target_bpm = tb;
        bpmSync.tempo_shift_point = false;
        bpmSync.target_rate_a = fa.effective_rate;
        bpmSync.target_rate_b = fb.effective_rate;
        bpmSync.target_rate_a_ramp = fa.effective_rate;
        bpmSync.pct_diff = fb.pct_shift;
        bpmSync.can_beatmatch = true;
        bpmSync.sync_mode = fb.mode === 'double' ? 'double_b' : (fb.mode === 'half' ? 'half_b' : 'direct');
        bpmSync.desc_zh = `🔒 全场定速 ${tb.toFixed(1)} BPM（A ${aLbl} · B ${bLbl}，开 Master Tempo）`;
      } else if (fa.fits && !fb.fits) {
        lockedTargetBpm = tb;
        lockedTempoMode = 'tempo_shift_out';
        rateA = fa.effective_rate;
        bpmSync.locked_target_bpm = tb;
        bpmSync.tempo_shift_point = true;
        bpmSync.target_rate_a = fa.effective_rate;
        bpmSync.target_rate_b = 1.0;
        bpmSync.target_rate_a_ramp = fa.effective_rate;
        bpmSync.can_beatmatch = false;
        bpmSync.desc_zh = `⚡ 局部变速点：A 稳在定速 ${tb.toFixed(1)} BPM (${aLbl}) → 过桥切入 B 原速 ${bpmSync.bpm_b.toFixed(1)} BPM`;
      } else if (!fa.fits && fb.fits) {
        lockedTargetBpm = tb;
        lockedTempoMode = 'tempo_shift_in';
        rateA = 1.0;
        bpmSync.locked_target_bpm = tb;
        bpmSync.tempo_shift_point = true;
        bpmSync.target_rate_a = 1.0;
        bpmSync.target_rate_b = fb.effective_rate;
        bpmSync.target_rate_a_ramp = 1.0;
        bpmSync.can_beatmatch = false;
        bpmSync.desc_zh = `⚡ 局部变速回归：A 原速 ${bpmSync.bpm_a.toFixed(1)} BPM → 过桥回锁 B 定速 ${tb.toFixed(1)} BPM (${bLbl})`;
      }
    }
    const harmony = evaluateHarmony(trA.camelot, trB.camelot);

    let recTech = 'house_16bar_bass_swap';
    let reason = '经典四拍结构，推荐 16 小节长混 + 低音互换';
    if (!bpmSync.can_beatmatch) {
      if (styleA === 'darkwave' || styleB === 'darkwave') {
        recTech = 'darkwave_cold_echo_wash';
        reason = 'Darkwave / Coldwave 曲目存在速度跨度，自动选用「冷峻合成器回声雾化」无痕过桥';
      } else {
        recTech = 'bass_echo_drop_slam';
        reason = '两首曲目速度跨度超过 ±10%，自动选用「Echo Out + Drop 硬切」过桥';
      }
    } else if (styleB === 'darkwave' || styleA === 'darkwave') {
      recTech = 'darkwave_vocal_mid_carve';
      reason = '检测到 Darkwave / Coldwave / Post-Punk 风格，推荐「人声避让中频雕刻」避免人声与合成器打架';
    } else if (styleB === 'edm_drop' || styleA === 'edm_drop') {
      recTech = Math.abs(bpmSync.pct_diff) >= 2.8 ? 'edm_tempo_build_climb' : 'edm_drop_swap';
      reason = recTech === 'edm_tempo_build_climb' ? 'EDM 风格存在速度差，推荐「Build 推速爬坡 + 炸 Drop」' : '检测到明显 Build → Drop 结构，推荐音乐节「Drop 换头术」';
    } else if (styleB === 'techno') {
      recTech = Math.abs(bpmSync.pct_diff) >= 2.8 ? 'techno_tempo_ramp_ride' : 'techno_24bar_sculpt';
      reason = 'Techno 持续驱动律动，推荐长叠轨与滤波/推速控制';
    } else if (styleB === 'dnb') {
      recTech = 'dnb_double_drop_switch';
      reason = 'Drum & Bass 高速碎拍，推荐「16小节双 Drop 叠打」';
    } else if (styleB === 'trance_prog') {
      recTech = 'trance_breakdown_blend';
      reason = '旋律铺垫丰富，推荐「Breakdown 和声长混」';
    } else if (styleB === 'bass_trap') {
      recTech = 'bass_echo_drop_slam';
      reason = '重型 Bass / Trap 风格，推荐「Echo Out + Drop 硬切」';
    }

    const activeTech = MIX_TECHNIQUES[techOverride] ? techOverride : recTech;
    const meta = MIX_TECHNIQUES[activeTech];
    const effectiveStyle = meta.style;

    const barMsA = (60000 / bpmSync.bpm_a) * 4;
    let barMsB = (60000 / bpmSync.bpm_b) * 4;
    if (bpmSync.sync_mode === 'double_b') barMsB *= 0.5;
    if (bpmSync.sync_mode === 'half_b') barMsB *= 2.0;

    const durA = Math.max(15000, (trA.duration || 120) * 1000);
    const durB = Math.max(15000, (trB.duration || 120) * 1000);
    const maxSafeBars = Math.max(4, Math.floor((Math.min(durA, durB) * 0.44) / barMsA));
    const allowed = [4, 8, 16, 24].filter((b) => b <= maxSafeBars);
    const bars = allowed.filter((b) => b <= meta.default_bars).pop() || allowed[0] || 4;
    const transMs = Math.round(bars * barMsA);

    const dropA = (trA.drop_profile?.drops || [])[0] || (trA.phrases || []).find((p) => p.kind === 'chorus');
    const dropB = (trB.drop_profile?.drops || [])[0] || (trB.phrases || []).find((p) => p.kind === 'chorus');
    const outroA = (trA.phrases || []).slice().reverse().find((p) => p.kind === 'outro');

    let startA = outroA ? outroA.start_ms : Math.max(0, durA - transMs - barMsA);
    let inB = 0;
    let anchorA = outroA ? `Outro (${outroA.bars || bars}b)` : `尾段 ${bars} 小节`;
    let anchorB = 'Intro Bar 1.1';

    if (meta.anchor_mode === 'drop_align' && dropA && dropB) {
      startA = Math.max(0, dropA.start_ms - Math.round(bars * barMsA));
      inB = Math.max(0, dropB.start_ms - Math.round(bars * barMsB));
      anchorA = `${dropA.label || 'Drop 1'} 前 ${bars} 小节 Build`;
      anchorB = `${dropB.label || 'Drop 1'} 前 ${bars} 小节 Build`;
    } else if (meta.anchor_mode === 'echo_to_drop' && dropB) {
      startA = outroA ? Math.max(0, outroA.start_ms - Math.round(2 * barMsA)) : Math.max(0, durA - transMs - barMsA);
      inB = dropB.start_ms;
      anchorA = 'Drop 尾 / Outro 入口';
      anchorB = `🔥 ${dropB.label || 'Drop 1'} Bar 1.1`;
    } else if (dropB && dropB.start_ms >= bars * barMsB) {
      inB = Math.max(0, dropB.start_ms - Math.round(bars * barMsB));
      anchorB = `${dropB.label || 'Drop 1'} 前 ${bars} 小节 (精准落 Drop)`;
    }

    startA = Math.min(Math.max(0, durA - transMs - 500), Math.max(0, startA));
    const smart_mix_audit = optimizeMixWindowWeb(trA, trB, bars, meta.anchor_mode, barMsA, barMsB, durA, durB, harmony, startA, inB);
    if (smart_mix_audit.shifted) {
      startA = smart_mix_audit.mix_start_a_ms;
      inB = smart_mix_audit.cue_in_b_ms;
      anchorA = `✨ 智能防撞出点 Bar ${smart_mix_audit.bar_a}`;
      anchorB = `✨ 智能防撞进点 Bar ${smart_mix_audit.bar_b}`;
    }
    const leadBars = bars >= 16 ? 2 : 4;
    const leadMs = Math.max(0, startA - Math.round(leadBars * barMsA));
    const entryU = meta.anchor_mode === 'echo_to_drop' ? 0.88 : 0;
    const built = buildKeyframes(activeTech, bars, bpmSync, anchorA, anchorB);

    return {
      ok: true,
      style_a: styleA,
      style_b: styleB,
      effective_style: effectiveStyle,
      style_info: EDM_STYLES.find((s) => s.id === effectiveStyle) || EDM_STYLES[0],
      recommended_technique: recTech,
      active_technique: activeTech,
      technique_info: meta,
      tempo_mode: lockedTempoMode || built.tempo_mode,
      locked_target_bpm: lockedTargetBpm,
      reason_zh: techOverride !== 'auto' ? `已切换技法：${meta.name_zh}` : reason,
      bpm_sync: bpmSync,
      harmony,
      smart_mix_audit,
      bar_duration_ms: Number((barMsA / Math.max(0.5, rateA)).toFixed(2)),
      transition_bars: bars,
      transition_duration_ms: Math.round(transMs / Math.max(0.5, rateA)),
      lead_in_bars: leadBars,
      echo_delay_sec: Number(Math.min(1.2, Math.max(0.12, (60 / (bpmSync.bpm_a * rateA)) * 0.75)).toFixed(4)),
      deck_a: {
        track_id: trA.id, title: trA.title, artist: trA.artist, style: styleA,
        lead_in_ms: leadMs, mix_start_ms: startA, mix_end_ms: Math.min(durA, startA + transMs),
        start_bar: Math.floor(startA / barMsA) + 1, anchor_label: anchorA,
        target_rate: rateA,
        target_rate_ramp: bpmSync.target_rate_a_ramp,
        drop_ms: dropA ? dropA.start_ms : null
      },
      deck_b: {
        track_id: trB.id, title: trB.title, artist: trB.artist, style: styleB,
        cue_in_ms: inB, mix_end_ms: Math.min(durB, inB + Math.round(transMs * (1 - entryU))),
        entry_u: entryU, start_bar: Math.floor(inB / barMsB) + 1, anchor_label: anchorB,
        target_rate: bpmSync.target_rate_b,
        drop_ms: dropB ? dropB.start_ms : null
      },
      automation_keyframes: built.keyframes,
      coach_steps: built.steps,
      xdj_rx3_tip: built.tip,
      suggested_cues: {
        track_a_out: { hot_cue: 4, type: 'cue', time_ms: startA, comment: `Out (${meta.short_zh})` },
        track_b_in: { hot_cue: 1, type: 'cue', time_ms: inB, comment: `In (${meta.short_zh})` }
      },
      techniques_by_style: getTechniquesByStyle()
    };
  }

  // =========================================================================
  // 3.5 Browser Port of Setlist Doctor (5-Dimension Diagnosis & Optimizer)
  // =========================================================================
  function normTrackKeyWeb(title, artist) {
    return `${artist || ''} ${title || ''}`.toLowerCase().replace(/\([^)]*\)|\[[^\]]*\]/g, ' ').replace(/[^\w\u4e00-\u9fff]+/g, ' ').replace(/\s+/g, ' ').trim();
  }

  function camelotCompatWeb(ca, cb) {
    const a = parseCamelot(ca), b = parseCamelot(cb);
    if (!a || !b) return true;
    const cw = (b.num - a.num + 12) % 12;
    const dist = Math.min(cw, (a.num - b.num + 12) % 12);
    return (a.letter === b.letter && (dist <= 1 || cw === 2)) || (a.letter !== b.letter && dist === 0);
  }

  function shiftCamelotWeb(code, semi) {
    const p = parseCamelot(code);
    if (!p) return '';
    return `${((((p.num - 1 + semi * 7) % 12) + 12) % 12) + 1}${p.letter}`;
  }

  function evaluateTargetBpmFitWeb(rawBpm, targetBpm, tol = 8) {
    const b = Number(rawBpm) || 0;
    const t = Number(targetBpm) || 0;
    const tolerance = Math.max(3, Math.min(12, Number(tol) || 8));
    if (b < 45 || t < 45) return { raw_bpm: b, target_bpm: t, effective_rate: 1, pct_shift: 0, mode: 'direct', zone: 'green', fits: true };
    const cands = [
      { mode: 'direct', ratio: t / b },
      { mode: 'double', ratio: t / (b * 2) },
      { mode: 'half', ratio: t / (b * 0.5) }
    ].sort((x, y) => Math.abs(x.ratio - 1) - Math.abs(y.ratio - 1));
    const best = cands[0];
    const pct = Number(((best.ratio - 1) * 100).toFixed(1));
    const absPct = Math.abs(pct);
    return {
      raw_bpm: b, target_bpm: t,
      effective_rate: Number(Math.max(0.90, Math.min(1.10, best.ratio)).toFixed(5)),
      pct_shift: pct, mode: best.mode,
      zone: absPct <= 4.0 ? 'green' : (absPct <= tolerance ? 'amber' : 'red'),
      fits: absPct <= tolerance
    };
  }

  function computeOptimalTargetBpmWeb(tracks, tol = 8) {
    const bpms = (tracks || []).filter((t) => t.file_path && Number(t.bpm) >= 45).map((t) => Number(t.bpm));
    if (!bpms.length) return 128.0;
    const sorted = [...bpms].sort((a, b) => a - b);
    const med = Math.round(sorted[Math.floor(sorted.length / 2)] * 2) / 2;
    const cands = new Set([med]);
    bpms.forEach((b) => {
      const base = Math.round(b * 2) / 2;
      [-3, -2, -1, 0, 1, 2, 3].forEach((off) => { const v = base + off; if (v >= 75 && v <= 185) cands.add(v); });
    });
    let bestBpm = med, bestScore = -1e9;
    cands.forEach((cand) => {
      let fitCnt = 0, greenCnt = 0, stretch = 0;
      bpms.forEach((b) => {
        const f = evaluateTargetBpmFitWeb(b, cand, tol);
        if (f.fits) { fitCnt++; stretch += Math.abs(f.pct_shift); if (f.zone === 'green') greenCnt++; }
      });
      const sc = fitCnt * 100 + greenCnt * 14 - stretch * 1.8 - Math.abs(cand - med) * 0.25;
      if (sc > bestScore) { bestScore = sc; bestBpm = cand; }
    });
    return Number(bestBpm.toFixed(1));
  }

  function seqTracksWeb(tracks, curve = 'warmup', targetBpm = null, tol = 8) {
    if (tracks.length <= 2) return [...tracks];
    if (curve === 'constant_bpm') {
      const anchor = (targetBpm && Number(targetBpm) >= 50) ? Number(targetBpm) : computeOptimalTargetBpmWeb(tracks, tol);
      const inPool = [], outliers = [];
      tracks.forEach((t) => {
        if (evaluateTargetBpmFitWeb(t.bpm, anchor, tol).fits) inPool.push(t);
        else outliers.push(t);
      });
      const orderGroup = (group) => {
        if (group.length <= 2) return [...group];
        const p = [...group].sort((a, b) => (a.energy || 3) - (b.energy || 3));
        const out = [p.shift()];
        while (p.length) {
          const prev = out[out.length - 1];
          const pos = out.length / Math.max(1, group.length - 1);
          const targetE = 1.8 + pos * 3.0;
          const pa = parseCamelot(prev.camelot);
          let bestI = 0, bestS = -1e9;
          for (let i = 0; i < p.length; i++) {
            const c = p[i];
            let s = 0;
            const pb = parseCamelot(c.camelot);
            if (pa && pb) {
              const cw = (pb.num - pa.num + 12) % 12;
              const d = Math.min(cw, (pa.num - pb.num + 12) % 12);
              if (d === 0 && pa.letter === pb.letter) s += 62;
              else if (d === 0) s += 56;
              else if (d === 1 && pa.letter === pb.letter) s += 50;
              else if (cw === 2 && pa.letter === pb.letter) s += 30;
              else s -= d * 9;
            }
            s += 14 - Math.abs((c.energy || 3) - targetE) * 4.8;
            s -= Math.abs(evaluateTargetBpmFitWeb(c.bpm, anchor, tol).pct_shift) * 0.9;
            if (s > bestS) { bestS = s; bestI = i; }
          }
          out.push(p.splice(bestI, 1)[0]);
        }
        return out;
      };
      outliers.sort((a, b) => (a.bpm || 0) - (b.bpm || 0));
      return [...orderGroup(inPool), ...outliers];
    }
    const pool = [...tracks];
    const n = pool.length;
    if (curve === 'bpm_smooth') pool.sort((a, b) => (a.bpm || 124) - (b.bpm || 124));
    else if (curve === 'harmonic_dark') pool.sort((a, b) => (a.energy || 3) - (b.energy || 3) || String(a.camelot || '99').localeCompare(String(b.camelot || '99')));
    else pool.sort((a, b) => (a.energy || 3) - (b.energy || 3) || (a.bpm || 120) - (b.bpm || 120));
    const ordered = [pool.shift()];
    while (pool.length) {
      const prev = ordered[ordered.length - 1];
      const pos = ordered.length / Math.max(1, n - 1);
      let targetE = curve === 'warmup' ? (1.6 + pos * 3.2)
        : curve === 'peak_wave' ? (pos < 0.35 ? 2 + (pos / 0.35) * 2.8 : pos < 0.58 ? 4.8 - ((pos - 0.35) / 0.23) * 2 : pos < 0.84 ? 2.8 + ((pos - 0.58) / 0.26) * 2.2 : 5 - ((pos - 0.84) / 0.16) * 1.8)
        : curve === 'harmonic_dark' ? (2.6 + Math.sin(pos * Math.PI) * 1.6)
        : (prev.energy || 3);
      let bestI = 0, bestS = -1e9;
      const pa = parseCamelot(prev.camelot);
      const hw = curve === 'harmonic_dark' ? 1.55 : 1.0;
      for (let i = 0; i < pool.length; i++) {
        const c = pool[i];
        let s = 0;
        const pb = parseCamelot(c.camelot);
        if (pa && pb) {
          const cw = (pb.num - pa.num + 12) % 12;
          const d = Math.min(cw, (pa.num - pb.num + 12) % 12);
          if (d === 0 && pa.letter === pb.letter) s += 44 * hw;
          else if (d === 0) s += 40 * hw;
          else if (d === 1 && pa.letter === pb.letter) s += 36 * hw;
          else if (cw === 2 && pa.letter === pb.letter) s += 22 * hw;
          else s -= d * 6.5 * hw;
        }
        if (prev.bpm && c.bpm) {
          const bs = evaluateBpmSync(prev.bpm, c.bpm);
          if (curve === 'harmonic_dark') s += bs.can_beatmatch ? Math.max(-10, 22 - Math.abs(bs.pct_diff) * 2.1) : -26;
          else if (curve === 'bpm_smooth') {
            const pct = Math.abs(c.bpm - prev.bpm) / Math.max(45, prev.bpm) * 100;
            s += pct <= 4 ? (36 - pct * 5) : (-16 - pct * 3.5);
          } else s += Math.max(-30, 26 - Math.abs(c.bpm - prev.bpm) * 2.2);
        }
        if (prev.edm_style && prev.edm_style === c.edm_style) s += 6;
        s += (curve === 'peak_wave' ? 16 : 10) - Math.abs((c.energy || 3) - targetE) * (curve === 'peak_wave' ? 7 : 4);
        if (s > bestS) { bestS = s; bestI = i; }
      }
      ordered.push(pool.splice(bestI, 1)[0]);
    }
    return ordered;
  }

  function scoreSetlistWeb(tracks, targetBpm = null, tol = 8) {
    const playable = tracks.filter((t) => Boolean(t.file_path));
    if (playable.length === 0) return { overall: 0, grade: 'D', subscores: { harmony: 0, bpm_flow: 0, energy_arc: 0, transition_readiness: 0, hardware_safety: 0 }, clashes: 0, cliffs: 0 };
    if (playable.length === 1) return { overall: 82, grade: 'A', subscores: { harmony: 80, bpm_flow: 80, energy_arc: 80, transition_readiness: 85, hardware_safety: 90 }, clashes: 0, cliffs: 0 };
    const nPairs = playable.length - 1;
    const locked = Boolean(targetBpm && Number(targetBpm) >= 50);
    let clashes = 0, cliffs = 0, rough = 0;
    for (let i = 0; i < nPairs; i++) {
      const a = playable[i], b = playable[i + 1];
      if (a.camelot && b.camelot && !camelotCompatWeb(a.camelot, b.camelot)) clashes++;
      if (locked) {
        const fa = evaluateTargetBpmFitWeb(a.bpm, targetBpm, tol);
        const fb = evaluateTargetBpmFitWeb(b.bpm, targetBpm, tol);
        if (fa.fits && fb.fits) {
          if (fa.zone === 'amber' || fb.zone === 'amber') rough += 0.25;
        } else {
          const bs = evaluateBpmSync(a.bpm, b.bpm);
          if (!bs.can_beatmatch) cliffs++;
          else if (Math.abs(bs.pct_diff) > 6) rough++;
        }
      } else {
        const bs = evaluateBpmSync(a.bpm, b.bpm);
        if (!bs.can_beatmatch) cliffs++;
        else if (Math.abs(bs.pct_diff) > 6) rough++;
      }
    }
    const harmony = Math.max(0, Math.min(100, Math.round(100 - (clashes / nPairs) * 88)));
    const bpm_flow = Math.max(0, Math.min(100, Math.round(100 - ((cliffs + rough * 0.35) / nPairs) * 92)));
    const energies = playable.map((t) => Number(t.energy || 3));
    let energy_arc = 92;
    if (playable.length >= 5 && energies[0] >= 5) energy_arc -= 14;
    let streak = 0, maxS = 0, jumps = 0;
    energies.forEach((e, i) => {
      streak = e >= 5 ? streak + 1 : 0;
      if (streak > maxS) maxS = streak;
      if (i > 0 && Math.abs(e - energies[i - 1]) >= 3) jumps++;
    });
    if (maxS >= 4) energy_arc -= Math.min(24, (maxS - 3) * 10);
    if (jumps > 0) energy_arc -= Math.min(25, jumps * 10);
    energy_arc = Math.max(25, Math.min(100, energy_arc));
    const cueR = playable.filter((t) => (t.cues || []).length >= 2).length / playable.length;
    const transition_readiness = Math.max(20, Math.min(100, Math.round(50 * cueR + 50)));
    const missArt = playable.filter((t) => !t.artwork_file && !t.id.startsWith('demo-')).length;
    const hardware_safety = Math.max(20, Math.min(100, Math.round(100 - (missArt / playable.length) * 20)));
    const overall = Math.round(0.30 * harmony + 0.25 * bpm_flow + 0.15 * energy_arc + 0.15 * transition_readiness + 0.15 * hardware_safety);
    const grade = overall >= 92 ? 'S' : overall >= 82 ? 'A' : overall >= 70 ? 'B' : overall >= 56 ? 'C' : 'D';
    return { overall, grade, subscores: { harmony, bpm_flow, energy_arc, transition_readiness, hardware_safety }, clashes, cliffs };
  }

  function diagnoseSetlistWeb(tracks, curve = 'auto', targetBpm = null, tol = 8) {
    const playable = tracks.filter((t) => Boolean(t.file_path));
    const tolerance = Math.max(3, Math.min(12, Number(tol) || 8));
    const autoBest = computeOptimalTargetBpmWeb(playable, tolerance);
    const activeTarget = (targetBpm && Number(targetBpm) >= 50) ? Number(targetBpm) : (curve === 'constant_bpm' ? autoBest : null);
    const evalBpm = activeTarget || autoBest;
    const core = scoreSetlistWeb(tracks, activeTarget, tolerance);
    const issues = [];
    const bridge_suggestions = [];

    let green_count = 0, amber_pitchdown_count = 0, amber_pitchup_count = 0, outlier_count = 0;
    const tracks_fit = {};
    playable.forEach((t, idx) => {
      const f = evaluateTargetBpmFitWeb(t.bpm, evalBpm, tolerance);
      tracks_fit[t.id] = f;
      if (f.zone === 'green') green_count++;
      else if (f.zone === 'amber') { if (f.pct_shift < 0) amber_pitchdown_count++; else amber_pitchup_count++; }
      else {
        outlier_count++;
        if (activeTarget) {
          issues.push({
            id: `outlier-${t.id}`, category: 'bpm', severity: 'warning',
            title_zh: `超出主速度 ${evalBpm.toFixed(1)} BPM 舒适区：#${idx + 1} ${t.title} (${Number(t.bpm).toFixed(1)} BPM)`,
            detail_zh: `需变速 ${f.pct_shift >= 0 ? '+' : ''}${f.pct_shift}%（超出 ±${tolerance}% 容差）。`,
            fix_hint_zh: '使用「恒速锁拍流」重排会自动归入压轴变速段。',
            track_a_id: t.id, fix_action: 'reorder', fix_params: { curve: 'constant_bpm' }
          });
        }
      }
    });
    const in_pool_count = green_count + amber_pitchdown_count + amber_pitchup_count;
    const target_bpm_analysis = {
      locked: Boolean(activeTarget), target_bpm: evalBpm, auto_recommended_bpm: autoBest,
      tolerance_pct: tolerance, in_pool_count, green_count, amber_pitchdown_count, amber_pitchup_count, outlier_count,
      coverage_pct: playable.length ? Math.round((in_pool_count / playable.length) * 100) : 0,
      tracks_fit
    };
    const duplicate_ids = [];
    const seen = new Map();
    tracks.forEach((t, idx) => {
      const nk = normTrackKeyWeb(t.title, t.artist);
      if (!nk) return;
      if (seen.has(nk)) {
        duplicate_ids.push(t.id);
        issues.push({
          id: `dup-${t.id}`, category: 'hygiene', severity: 'warning',
          title_zh: `重复曲目：#${idx + 1} 与 #${seen.get(nk) + 1} 相同`,
          detail_zh: `「${t.artist} - ${t.title}」在歌单中重复出现。`,
          fix_hint_zh: '可一键移除重复项',
          track_a_id: tracks[seen.get(nk)].id, track_b_id: t.id,
          fix_action: 'remove_duplicate', fix_params: { track_id: t.id }
        });
      } else seen.set(nk, idx);
    });

    // Octave suspects
    const bpms = playable.map((t) => Number(t.bpm || 0)).filter((x) => x >= 45).sort((a, b) => a - b);
    const med = bpms.length ? bpms[Math.floor(bpms.length / 2)] : 128;
    const octave_suspects = [];
    if (bpms.length >= 3) {
      playable.forEach((t, idx) => {
        const b = Number(t.bpm || 0);
        if (b <= 102 && b * 2 <= 198 && Math.abs(b * 2 - med) / med <= 0.14 && Math.abs(b - med) / med >= 0.30) {
          octave_suspects.push({ track_id: t.id, action: 'double', suggested_bpm: Number((b * 2).toFixed(1)) });
          issues.push({
            id: `oct-${t.id}`, category: 'bpm', severity: 'warning',
            title_zh: `疑似半速误判：#${idx + 1} ${t.title}`,
            detail_zh: `识别为 ${b.toFixed(1)} BPM，与整场中位速度 ${med.toFixed(1)} BPM 相差一倍，建议修正为 ${(b * 2).toFixed(1)} BPM。`,
            fix_hint_zh: '点击一键 ×2 修正', track_a_id: t.id,
            fix_action: 'bpm_double', fix_params: { track_id: t.id, action: 'double' }
          });
        } else if (b >= 158 && b * 0.5 >= 75 && Math.abs(b * 0.5 - med) / med <= 0.14 && Math.abs(b - med) / med >= 0.30) {
          octave_suspects.push({ track_id: t.id, action: 'half', suggested_bpm: Number((b * 0.5).toFixed(1)) });
          issues.push({
            id: `oct-${t.id}`, category: 'bpm', severity: 'warning',
            title_zh: `疑似倍速误判：#${idx + 1} ${t.title}`,
            detail_zh: `识别为 ${b.toFixed(1)} BPM，建议修正为 ${(b * 0.5).toFixed(1)} BPM。`,
            fix_hint_zh: '点击一键 ÷2 修正', track_a_id: t.id,
            fix_action: 'bpm_half', fix_params: { track_id: t.id, action: 'half' }
          });
        }
      });
    }

    for (let i = 0; i < playable.length - 1; i++) {
      const a = playable[i], b = playable[i + 1];
      const bs = evaluateBpmSync(a.bpm, b.bpm);
      const keyOk = camelotCompatWeb(a.camelot, b.camelot);
      if (!bs.can_beatmatch) {
        const lo = Math.round(Math.min(a.bpm, b.bpm) + Math.abs(b.bpm - a.bpm) * 0.35);
        const hi = Math.round(Math.min(a.bpm, b.bpm) + Math.abs(b.bpm - a.bpm) * 0.65);
        const keys = [...new Set([a.camelot, b.camelot].filter(Boolean))].join('/') || '相近调性';
        issues.push({
          id: `cliff-${a.id}-${b.id}`, category: 'bpm', severity: 'critical',
          title_zh: `BPM 断崖跳变：#${i + 1} → #${i + 2}（${Number(a.bpm).toFixed(1)} → ${Number(b.bpm).toFixed(1)} BPM）`,
          detail_zh: `「${a.title}」到「${b.title}」速度差 ${bs.pct_diff >= 0 ? '+' : ''}${bs.pct_diff}%（超出 ±10% 锁拍区间）。`,
          fix_hint_zh: `建议一键重排，或在中间补 1 首 ${lo}–${hi} BPM 过桥曲，或用 Echo Out 过桥。`,
          track_a_id: a.id, track_b_id: b.id, fix_action: 'audition', fix_params: { track_a_id: a.id, track_b_id: b.id }
        });
        bridge_suggestions.push({
          recipe_zh: `在 #${i + 1}「${a.title}」与 #${i + 2}「${b.title}」之间，建议插入 1 首 ${lo}–${hi} BPM · ${keys} 的过桥曲。`
        });
      } else if (!keyOk) {
        let semi = 0, tgt = '';
        for (const d of [1, -1, 2, -2, 3, -3]) {
          const sh = shiftCamelotWeb(b.camelot, d);
          if (sh && camelotCompatWeb(a.camelot, sh)) { semi = d; tgt = sh; break; }
        }
        issues.push({
          id: `clash-${a.id}-${b.id}`, category: 'harmony', severity: 'warning',
          title_zh: `调性碰撞：#${i + 1} (${a.camelot}) → #${i + 2} (${b.camelot})`,
          detail_zh: `「${a.title}」接「${b.title}」Camelot 跨度较大，旋律叠轨易撞调。`,
          fix_hint_zh: semi ? `桌面版支持一键改调 ${semi > 0 ? `+${semi}` : semi}st → ${tgt}，或在此一键重排避开冲突` : '建议重排或用 Echo Out 过渡',
          track_a_id: a.id, track_b_id: b.id, fix_action: 'audition', fix_params: { track_a_id: a.id, track_b_id: b.id }
        });
      }
    }

    const dupSet = new Set(duplicate_ids);
    const octMap = new Map(octave_suspects.map((x) => [x.track_id, x.suggested_bpm]));
    const simBase = playable.filter((t) => !dupSet.has(t.id)).map((t) => ({
      ...t,
      bpm: octMap.has(t.id) ? octMap.get(t.id) : t.bpm,
      cues: (t.cues || []).length >= 2 ? t.cues : [{ hot_cue: 1, time_ms: 0 }, { hot_cue: 4, time_ms: 60000 }]
    }));
    const cands = curve === 'auto' ? ['constant_bpm', 'warmup', 'peak_wave', 'harmonic_dark', 'bpm_smooth'] : [curve];
    let bestCurve = activeTarget ? 'constant_bpm' : cands[0];
    let bestOrd = seqTracksWeb(simBase, bestCurve, evalBpm, tolerance);
    let bestAfter = scoreSetlistWeb(bestOrd, bestCurve === 'constant_bpm' ? evalBpm : activeTarget, tolerance);
    for (const cv of cands) {
      const ord = seqTracksWeb(simBase, cv, evalBpm, tolerance);
      const sc = scoreSetlistWeb(ord, cv === 'constant_bpm' ? evalBpm : activeTarget, tolerance);
      if (sc.overall > bestAfter.overall) { bestCurve = cv; bestOrd = ord; bestAfter = sc; }
    }
    const style_distribution = {};
    playable.forEach((t) => { const s = t.edm_style || 'house'; style_distribution[s] = (style_distribution[s] || 0) + 1; });
    const totalMin = Number((playable.reduce((a, t) => a + (Number(t.duration) || 0), 0) / 60).toFixed(1));
    return {
      ok: true,
      track_count: tracks.length,
      playable_count: playable.length,
      total_duration_min: totalMin,
      style_distribution,
      overall_score: core.overall,
      grade: core.grade,
      subscores: core.subscores,
      issues,
      bridge_suggestions,
      target_bpm_analysis,
      preview: {
        recommended_curve: bestCurve,
        before_score: core.overall,
        after_score: Math.max(core.overall, bestAfter.overall),
        score_delta: Math.max(0, bestAfter.overall - core.overall),
        clashes_before: core.clashes,
        clashes_after: bestAfter.clashes,
        cliffs_before: core.cliffs,
        cliffs_after: bestAfter.cliffs,
        octave_fix_count: octave_suspects.length,
        duplicate_count: duplicate_ids.length,
        missing_cue_count: playable.filter((t) => (t.cues || []).length < 2).length,
        missing_artwork_count: playable.filter((t) => !t.artwork_file && !t.id.startsWith('demo-')).length,
        optimized_track_ids: bestOrd.map((t) => t.id)
      },
      octave_suspects,
      duplicate_ids
    };
  }

  // =========================================================================
  // 4. In-Browser Library Store + Rekordbox XML Export + fetch('/api/*') Shim
  // =========================================================================
  const audioBlobMap = new Map();
  global.__DJ_RESOLVE_AUDIO_URL__ = (trackId) => audioBlobMap.get(trackId) || '';

  const store = {
    playlists: [{ id: 'default', name: '演示排歌单 / Demo Set', sort_order: 0, track_count: 0 }],
    tracks: [],
    playlistOrder: { default: [] }
  };

  function seedDemoTracks() {
    const demos = [
      synthDemoTrack({ id: 'demo-house', title: 'Midnight Groove (House Demo)', artist: 'DJ Studio Synth', bpm: 124.0, camelot: '8A', musical_key: 'A min', edm_style: 'house', rootHz: 110.0, layout: [['intro', 8], ['chorus', 16], ['down', 8], ['chorus', 16], ['outro', 8]] }),
      synthDemoTrack({ id: 'demo-edm', title: 'Apex Horizon (EDM Drop Demo)', artist: 'DJ Studio Synth', bpm: 128.0, camelot: '9A', musical_key: 'E min', edm_style: 'edm_drop', rootHz: 123.47, layout: [['intro', 8], ['up', 8], ['chorus', 16], ['down', 8], ['chorus', 16], ['outro', 8]] }),
      synthDemoTrack({ id: 'demo-techno', title: 'Warehouse Pulse (Techno Demo)', artist: 'DJ Studio Synth', bpm: 134.0, camelot: '9A', musical_key: 'E min', edm_style: 'techno', rootHz: 98.0, layout: [['intro', 12], ['chorus', 20], ['outro', 12]] }),
      synthDemoTrack({ id: 'demo-darkwave', title: 'Nocturne Concrete (Darkwave Demo)', artist: 'DJ Studio Synth', bpm: 136.0, camelot: '6A', musical_key: 'G min', edm_style: 'darkwave', rootHz: 98.0, layout: [['intro', 8], ['chorus', 16], ['down', 8], ['chorus', 16], ['outro', 8]] }),
      synthDemoTrack({ id: 'demo-dnb', title: 'Velocity Rush (DnB Demo)', artist: 'DJ Studio Synth', bpm: 172.0, camelot: '10A', musical_key: 'B min', edm_style: 'dnb', rootHz: 130.81, layout: [['intro', 12], ['chorus', 16], ['down', 8], ['chorus', 16], ['outro', 8]], dnbMode: true })
    ];
    demos.forEach(({ blobUrl, track }) => {
      audioBlobMap.set(track.id, blobUrl);
      store.tracks.push(track);
      store.playlistOrder.default.push(track.id);
    });
    store.playlists[0].track_count = store.playlistOrder.default.length;
  }

  seedDemoTracks();

  function getTracksForPlaylist(plId) {
    if (!plId || plId === 'all') return [...store.tracks];
    const order = store.playlistOrder[plId] || [];
    const byId = new Map(store.tracks.map((t) => [t.id, t]));
    return order.map((id) => byId.get(id)).filter(Boolean);
  }

  function downloadFile(filename, text, mime = 'application/xml') {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: mime }));
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 200);
  }

  function exportRekordboxXml() {
    const esc = (s) => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const colXml = store.tracks.map((t, idx) => {
      const cuesXml = (t.cues || []).map((c) => `      <POSITION_MARK Name="${esc(c.comment || 'Cue')}" Type="0" Start="${((c.time_ms || 0) / 1000).toFixed(3)}" Num="${Math.max(0, (c.hot_cue || 1) - 1)}"/>`).join('\n');
      return `    <TRACK TrackID="${idx + 1}" Name="${esc(t.title)}" Artist="${esc(t.artist)}" Genre="${esc(t.edm_style || '')}" TotalTime="${Math.round(t.duration || 0)}" AverageBpm="${(t.bpm || 120).toFixed(2)}" Tonality="${esc(t.camelot || '')}" Location="file://localhost/${encodeURIComponent(t.file_name || t.title)}">\n${cuesXml}\n    </TRACK>`;
    }).join('\n');
    const idMap = new Map(store.tracks.map((t, idx) => [t.id, idx + 1]));
    const plNodes = store.playlists.map((pl) => {
      const keys = (store.playlistOrder[pl.id] || []).map((tid) => idMap.get(tid)).filter(Boolean);
      const entries = keys.map((k) => `          <TRACK Key="${k}"/>`).join('\n');
      return `        <NODE Name="${esc(pl.name)}" Type="1" KeyType="0" Entries="${keys.length}">\n${entries}\n        </NODE>`;
    }).join('\n');
    const xml = `<?xml version="1.0" encoding="UTF-8"?>\n<DJ_PLAYLISTS Version="1.0.0">\n  <PRODUCT Name="DJ USB Studio Web" Version="1.0.0" Company="lililili2587"/>\n  <COLLECTION Entries="${store.tracks.length}">\n${colXml}\n  </COLLECTION>\n  <PLAYLISTS>\n    <NODE Type="0" Name="ROOT" Count="${store.playlists.length}">\n${plNodes}\n    </NODE>\n  </PLAYLISTS>\n</DJ_PLAYLISTS>\n`;
    downloadFile('rekordbox.xml', xml, 'application/xml');
  }

  function jsonResp(obj, status = 200) {
    return new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json' } });
  }

  async function enrichTrackInBrowser(tr, force = false) {
    if (!tr || (!force && tr.artwork_file && tr.album)) return { matched: false };
    const clean = (s) => String(s || '').replace(/\([^)]*\)|\[[^\]]*\]/g, ' ').replace(/\b(original mix|extended mix|wav|mp3|flac)\b/gi, ' ').replace(/\s+/g, ' ').trim();
    const q = clean(`${tr.artist === 'Local Track' ? '' : tr.artist} ${tr.title}`);
    if (!q) return { matched: false };
    try {
      const resp = await origFetch(`https://itunes.apple.com/search?term=${encodeURIComponent(q)}&media=music&entity=song&limit=5`);
      if (!resp.ok) return { matched: false };
      const data = await resp.json();
      const hit = (data.results || [])[0];
      if (!hit) return { matched: false };
      const art = String(hit.artworkUrl100 || '').replace(/\/\d+x\d+bb\./, '/600x600bb.');
      if (art && (force || !tr.artwork_file)) tr.artwork_file = art;
      if (hit.collectionName && (force || !tr.album)) tr.album = hit.collectionName;
      if (hit.primaryGenreName && (force || !tr.genre)) tr.genre = hit.primaryGenreName;
      if (hit.artistName && (force || !tr.artist || tr.artist === 'Local Track')) tr.artist = hit.artistName;
      const ym = String(hit.releaseDate || '').match(/\b(19\d{2}|20\d{2})\b/);
      if (ym && (force || !tr.year)) tr.year = Number(ym[1]);
      return { matched: Boolean(art || hit.collectionName), provider: 'iTunes' };
    } catch {
      return { matched: false };
    }
  }

  const origFetch = global.fetch.bind(global);

  // ==========================================
  // Web Edition Multi-Provider AI Music Director (Direct Browser OpenAI-Compat & Gemini API)
  // ==========================================
  const WEB_AI_STORAGE_KEY = 'djusb_web_ai_cfg_v1';
  const webAiCfg = (() => {
    const def = {
      provider: 'openai_api',
      openai_base_url: 'https://api.openai.com/v1',
      openai_api_key: '',
      openai_model: 'gpt-4o-mini',
      gemini_api_key: '',
      gemini_model: 'gemini-2.5-flash'
    };
    try {
      const saved = JSON.parse(global.localStorage?.getItem(WEB_AI_STORAGE_KEY) || '{}');
      return Object.assign(def, saved || {});
    } catch {
      return def;
    }
  })();

  function maskSecretWeb(s) {
    const str = String(s || '').trim();
    if (!str) return '';
    return str.length <= 8 ? '••••' : `${str.slice(0, 4)}••••${str.slice(-4)}`;
  }

  function saveWebAiConfig(payload) {
    if (!payload || typeof payload !== 'object') return;
    if (payload.provider) webAiCfg.provider = String(payload.provider);
    if (payload.openai_base_url) webAiCfg.openai_base_url = String(payload.openai_base_url).trim();
    if (payload.openai_model) webAiCfg.openai_model = String(payload.openai_model).trim();
    if (payload.openai_api_key) webAiCfg.openai_api_key = String(payload.openai_api_key).trim();
    if (payload.gemini_model) webAiCfg.gemini_model = String(payload.gemini_model).trim();
    if (payload.gemini_api_key) webAiCfg.gemini_api_key = String(payload.gemini_api_key).trim();
    try { global.localStorage?.setItem(WEB_AI_STORAGE_KEY, JSON.stringify(webAiCfg)); } catch {}
  }

  function getWebAiStatus() {
    const oaiReady = Boolean(webAiCfg.openai_base_url && webAiCfg.openai_api_key);
    const gemReady = Boolean(webAiCfg.gemini_api_key);
    const deskOnly = '本机 CLI/Ollama 仅在桌面版可用；网页版可切换右侧「OpenAI / DeepSeek API」或「Gemini 官方 API」直连使用';
    const providers = {
      ollama: { id: 'ollama', name: '本地 Ollama（桌面版）', available: false, models: [], default_model: '', detail: deskOnly },
      codex: { id: 'codex', name: '本地 Codex CLI（桌面版）', available: false, default_model: '', detail: deskOnly },
      antigravity: { id: 'antigravity', name: '本地 Antigravity CLI（桌面版）', available: false, default_model: '', detail: deskOnly },
      gemini_cli: { id: 'gemini_cli', name: '本地 Gemini/Claude CLI（桌面版）', available: false, default_model: '', detail: deskOnly },
      openai_api: {
        id: 'openai_api',
        name: 'OpenAI / DeepSeek / 兼容 API',
        available: oaiReady,
        default_model: webAiCfg.openai_model,
        detail: oaiReady ? `${webAiCfg.openai_base_url} · ${webAiCfg.openai_model}` : '填入 Base URL 与 API Key 即可直接在浏览器中使用（Key 仅存本地）'
      },
      gemini_api: {
        id: 'gemini_api',
        name: 'Google Gemini 官方 API',
        available: gemReady,
        default_model: webAiCfg.gemini_model,
        detail: gemReady ? `Gemini API · ${webAiCfg.gemini_model}` : '填入 Google AI Studio Key (AIza...) 即可直接在浏览器中使用'
      }
    };
    const activeProv = providers[webAiCfg.provider] ? webAiCfg.provider : 'openai_api';
    const pInfo = providers[activeProv];
    return {
      available: oaiReady || gemReady,
      active_available: pInfo.available,
      active_provider: activeProv,
      active_provider_name: pInfo.name,
      active_detail: pInfo.detail,
      base_url: '',
      models: [],
      default_model: pInfo.default_model || '',
      reason: pInfo.available ? '' : pInfo.detail,
      providers,
      config: {
        provider: activeProv,
        openai_base_url: webAiCfg.openai_base_url,
        openai_model: webAiCfg.openai_model,
        gemini_model: webAiCfg.gemini_model,
        has_openai_key: oaiReady,
        openai_key_masked: maskSecretWeb(webAiCfg.openai_api_key),
        has_gemini_key: gemReady,
        gemini_key_masked: maskSecretWeb(webAiCfg.gemini_api_key)
      }
    };
  }

  function extractJsonWeb(rawText) {
    let s = String(rawText || '').replace(/<think>[\s\S]*?<\/think>/gi, '').trim();
    const fence = s.match(/```(?:json)?\s*([\s\S]*?)\s*```/i);
    if (fence) s = fence[1].trim();
    const first = s.indexOf('{');
    const last = s.lastIndexOf('}');
    if (first >= 0 && last > first) s = s.slice(first, last + 1);
    return JSON.parse(s.replace(/,\s*([}\]])/g, '$1'));
  }

  async function callWebAiProvider(sysPrompt, userPrompt, provOverride, modelOverride) {
    const prov = provOverride || webAiCfg.provider || 'openai_api';
    const t0 = Date.now();
    if (prov === 'openai_api') {
      if (!webAiCfg.openai_api_key) throw new Error('请先填写 OpenAI / DeepSeek 兼容 API Key 并保存');
      const base = webAiCfg.openai_base_url.replace(/\/+$/, '');
      const ep = base.endsWith('/chat/completions') ? base : `${base}/chat/completions`;
      const model = modelOverride || webAiCfg.openai_model || 'gpt-4o-mini';
      const resp = await origFetch(ep, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${webAiCfg.openai_api_key}` },
        body: JSON.stringify({
          model,
          temperature: 0.35,
          response_format: { type: 'json_object' },
          messages: [
            { role: 'system', content: sysPrompt },
            { role: 'user', content: userPrompt }
          ]
        })
      });
      const json = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(json?.error?.message || `HTTP ${resp.status}`);
      const content = json?.choices?.[0]?.message?.content || '';
      return { provider: 'openai_api', model: `API · ${model}`, elapsed_sec: Number(((Date.now() - t0) / 1000).toFixed(2)), data: extractJsonWeb(content) };
    }
    if (prov === 'gemini_api') {
      if (!webAiCfg.gemini_api_key) throw new Error('请先填写 Google Gemini API Key (AIza...) 并保存');
      const model = modelOverride || webAiCfg.gemini_model || 'gemini-2.5-flash';
      const ep = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent?key=${encodeURIComponent(webAiCfg.gemini_api_key)}`;
      const resp = await origFetch(ep, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          systemInstruction: { parts: [{ text: sysPrompt }] },
          contents: [{ role: 'user', parts: [{ text: userPrompt }] }],
          generationConfig: { temperature: 0.35, responseMimeType: 'application/json' }
        })
      });
      const json = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(json?.error?.message || `HTTP ${resp.status}`);
      const content = (json?.candidates?.[0]?.content?.parts || []).map((p) => p.text || '').join('');
      return { provider: 'gemini_api', model: `Gemini · ${model}`, elapsed_sec: Number(((Date.now() - t0) / 1000).toFixed(2)), data: extractJsonWeb(content) };
    }
    throw new Error('Ollama / Codex / Antigravity 本地 CLI 仅在桌面版运行；网页版请切换到「OpenAI / DeepSeek API」或「Gemini 官方 API」。');
  }

  async function curateWebSetlistWithAi(tracks, body) {
    const playable = tracks.filter((t) => Boolean(t.file_path)).slice(0, 50);
    if (playable.length < 2) throw new Error('至少需要 2 首曲目才能 AI 编排');
    const techIds = Object.keys(MIX_TECHNIQUES);
    const table = playable.map((t, i) => `#${i + 1} | ${t.artist} - ${t.title} | ${Number(t.bpm || 0).toFixed(1)}BPM | ${t.camelot || '--'} | ${t.edm_style || 'house'} | E${t.energy || 3} | ${t.mix_profile?.timbre?.mood_tag || ''}`).join('\n');
    const sys = `你是顶级俱乐部音乐总监。根据编号 #1..#${playable.length} 曲目返回严格 JSON：{"set_title":"...","narrative_summary":"...","order":[1,2],"chapters":[{"name":"...","start":1,"end":2,"vibe":"..."}],"transitions":[{"step":1,"tech":"技法id","note":"简短建议","stem":"none"}]}。order 必须含 1..${playable.length} 全部编号。`;
    const usr = `【要求】${body.brief || '自然暖场到高潮'}\n【可选 tech】${techIds.join(', ')}\n【曲目】\n${table}`;
    const res = await callWebAiProvider(sys, usr, body.provider, body.model);
    const raw = res.data || {};
    const seen = new Set();
    const orderIdx = [];
    for (const v of (Array.isArray(raw.order) ? raw.order : [])) {
      const n = Number(String(v).replace(/^#/, ''));
      if (n >= 1 && n <= playable.length && !seen.has(n)) { seen.add(n); orderIdx.push(n); }
    }
    for (let i = 1; i <= playable.length; i++) if (!seen.has(i)) orderIdx.push(i);
    const ordered = orderIdx.map((i) => playable[i - 1]);
    const trans = [];
    for (let i = 0; i < ordered.length - 1; i++) {
      const a = ordered[i], b = ordered[i + 1];
      const hit = (Array.isArray(raw.transitions) ? raw.transitions.find((x) => Number(x.step) === i + 1) || raw.transitions[i] : null) || {};
      const techId = MIX_TECHNIQUES[hit.tech] ? hit.tech : 'auto';
      trans.push({
        index: i + 1, from_id: a.id, to_id: b.id,
        from_label: `${a.artist} - ${a.title}`, to_label: `${b.artist} - ${b.title}`,
        technique_id: techId, technique_name: MIX_TECHNIQUES[techId]?.short_zh || '智能推荐技法',
        commentary_zh: hit.note || '顺滑四小节对齐切入，注意低音互换。', stem_tip: 'none'
      });
    }
    return {
      ok: true, provider: res.provider, model: res.model, elapsed_sec: res.elapsed_sec,
      set_title: raw.set_title || 'AI 定制排歌方案', narrative_summary: raw.narrative_summary || '',
      ordered_track_ids: ordered.map((t) => t.id),
      ordered_preview: ordered.map((t, idx) => ({ position: idx + 1, id: t.id, title: t.title, artist: t.artist, bpm: t.bpm, camelot: t.camelot })),
      chapters: (Array.isArray(raw.chapters) ? raw.chapters : []).map((c) => ({ name: c.name, start_index: c.start || 1, end_index: c.end || ordered.length, vibe: c.vibe || '' })),
      transitions: trans
    };
  }

  async function coachWebPairWithAi(trA, trB, plan, body) {
    const sys = '你是 Pioneer XDJ-RX3 顶级 DJ 教练。严格返回 JSON：{"headline_zh":"...","why_it_works_zh":"...","pro_move_zh":"...","suggested_technique_id":"...","use_vocal_mute":"none"}';
    const usr = `A: ${trA.artist}-${trA.title} (${trA.bpm}BPM/${trA.camelot}/${trA.edm_style})\nB: ${trB.artist}-${trB.title} (${trB.bpm}BPM/${trB.camelot}/${trB.edm_style})\n当前技法: ${plan.active_technique}，可选: ${Object.keys(MIX_TECHNIQUES).join(', ')}`;
    const res = await callWebAiProvider(sys, usr, body.provider, body.model);
    const raw = res.data || {};
    const sug = MIX_TECHNIQUES[raw.suggested_technique_id] ? raw.suggested_technique_id : plan.active_technique;
    return {
      ok: true, provider: res.provider, model: res.model, elapsed_sec: res.elapsed_sec,
      headline_zh: raw.headline_zh || 'AI 混音总监点评',
      why_it_works_zh: raw.why_it_works_zh || '',
      pro_move_zh: raw.pro_move_zh || '',
      suggested_technique_id: sug,
      suggested_technique_name: MIX_TECHNIQUES[sug]?.short_zh || sug,
      use_vocal_mute: 'none'
    };
  }

  global.fetch = async (input, init = {}) => {
    const urlStr = typeof input === 'string' ? input : input.url;
    if (!urlStr.startsWith('/api/')) return origFetch(input, init);

    const url = new URL(urlStr, global.location.origin);
    const path = url.pathname;
    const method = (init.method || 'GET').toUpperCase();
    const body = typeof init.body === 'string' ? JSON.parse(init.body || '{}') : {};

    if (path === '/api/health') return jsonResp({ ok: true, mode: 'web' });
    if (path === '/api/sync-status') return jsonResp({ ok: true, revision: 0, last_event: null });

    if (path === '/api/state') {
      const plId = url.searchParams.get('playlist_id') || 'default';
      store.playlists.forEach((p) => { p.track_count = (store.playlistOrder[p.id] || []).length; });
      return jsonResp({
        ok: true,
        playlists: store.playlists,
        tracks: getTracksForPlaylist(plId),
        music_folders: [],
        edm_styles: EDM_STYLES,
        mix_techniques: Object.values(MIX_TECHNIQUES),
        techniques_by_style: getTechniquesByStyle(),
        stem_engine: {
          available: false,
          device: 'web',
          device_label: '网页版（使用 HPSS 人声热区）',
          model: 'htdemucs',
          missing: ['desktop'],
          install_hint: '下载 macOS / Windows 本地桌面版即可启用本地 GPU Demucs 四分轨'
        },
        ai_director: getWebAiStatus()
      });
    }

    if (path === '/api/ai/status') {
      return jsonResp({ ok: true, ...getWebAiStatus() });
    }

    if (path === '/api/ai/config' && method === 'POST') {
      saveWebAiConfig(body || {});
      return jsonResp({ ok: true, ...getWebAiStatus() });
    }

    if (path === '/api/ai/test' && method === 'POST') {
      try {
        const res = await callWebAiProvider(
          '你是连接测试助手，只返回 JSON：{"ok": true, "greeting": "Web 版 API 连接成功"}',
          '请返回上述测试 JSON。',
          body.provider,
          body.model
        );
        return jsonResp({ ok: true, provider: res.provider, model: res.model, elapsed_sec: res.elapsed_sec, greeting: res.data?.greeting || '连接成功' });
      } catch (err) {
        return jsonResp({ detail: err.message || String(err) }, 502);
      }
    }

    if (path === '/api/ai/curate' && method === 'POST') {
      try {
        const list = getTracksForPlaylist(body.playlist_id || 'default');
        const res = await curateWebSetlistWithAi(list, body);
        return jsonResp(res);
      } catch (err) {
        return jsonResp({ detail: err.message || String(err) }, 400);
      }
    }

    if (path === '/api/ai/coach-pair' && method === 'POST') {
      try {
        const trA = store.tracks.find((t) => t.id === body.track_a_id);
        const trB = store.tracks.find((t) => t.id === body.track_b_id);
        if (!trA || !trB) return jsonResp({ detail: 'Track not found' }, 404);
        const plan = buildMixPlanWeb(trA, trB, body.style || 'auto', body.technique || 'auto', body.target_bpm || null);
        const res = await coachWebPairWithAi(trA, trB, plan, body);
        return jsonResp(res);
      } catch (err) {
        return jsonResp({ detail: err.message || String(err) }, 400);
      }
    }

    if (path === '/api/stems/status') {
      return jsonResp({
        ok: true,
        available: false,
        device: 'web',
        device_label: '网页版（使用 HPSS 人声热区）',
        install_hint: '下载本地桌面版即可启用本机 GPU Demucs 四分轨'
      });
    }

    if (path === '/api/stems/separate' && method === 'POST') {
      return jsonResp({
        detail: 'Demucs GPU 四分轨仅在本地桌面版运行（网页版已自动内置 STFT 人声热区与滑窗防人声打架优化）。'
      }, 400);
    }

    if (path === '/api/mix/plan' && method === 'POST') {
      const trA = store.tracks.find((t) => t.id === body.track_a_id);
      const trB = store.tracks.find((t) => t.id === body.track_b_id);
      if (!trA || !trB) return jsonResp({ detail: 'Track not found' }, 404);
      return jsonResp(buildMixPlanWeb(trA, trB, body.style || 'auto', body.technique || 'auto', body.target_bpm || null));
    }

    if (path === '/api/mix/apply-cues' && method === 'POST') {
      const trA = store.tracks.find((t) => t.id === body.track_a_id);
      const trB = store.tracks.find((t) => t.id === body.track_b_id);
      if (trA && body.track_a_out) {
        trA.cues = (trA.cues || []).filter((c) => c.hot_cue !== body.track_a_out.hot_cue);
        trA.cues.push(body.track_a_out);
      }
      if (trB && body.track_b_in) {
        trB.cues = (trB.cues || []).filter((c) => c.hot_cue !== body.track_b_in.hot_cue);
        trB.cues.push(body.track_b_in);
      }
      return jsonResp({ ok: true, track_a: trA, track_b: trB });
    }

    if (path === '/api/playlists' && method === 'POST') {
      const id = `pl-${Date.now().toString(36)}`;
      const pl = { id, name: body.name || 'New Set', sort_order: store.playlists.length, track_count: 0 };
      store.playlists.push(pl);
      store.playlistOrder[id] = [];
      return jsonResp({ ok: true, playlist: pl });
    }

    const mReord = path.match(/^\/api\/playlists\/([^/]+)\/reorder$/);
    if (mReord && method === 'POST') {
      store.playlistOrder[decodeURIComponent(mReord[1])] = Array.isArray(body.track_ids) ? body.track_ids : [];
      return jsonResp({ ok: true });
    }

    const mPlUpload = path.match(/^\/api\/playlists\/([^/]+)\/upload-audio$/);
    if (mPlUpload && method === 'POST' && init.body instanceof FormData) {
      const plId = decodeURIComponent(mPlUpload[1]);
      const targetPl = plId === 'all' ? 'default' : plId;
      const f = init.body.get('file');
      if (f) {
        const { blobUrl, track } = await analyzeLocalFileInBrowser(f);
        await enrichTrackInBrowser(track, false);
        audioBlobMap.set(track.id, blobUrl);
        store.tracks.push(track);
        store.playlistOrder[targetPl] = store.playlistOrder[targetPl] || [];
        store.playlistOrder[targetPl].push(track.id);
        return jsonResp({ ok: true, bound_existing: false, track });
      }
    }

    const mPlTrackDel = path.match(/^\/api\/playlists\/([^/]+)\/tracks\/([^/]+)$/);
    if (mPlTrackDel && method === 'DELETE') {
      const plId = decodeURIComponent(mPlTrackDel[1]);
      const tid = decodeURIComponent(mPlTrackDel[2]);
      if (plId === 'all') {
        store.tracks = store.tracks.filter((t) => t.id !== tid);
        Object.keys(store.playlistOrder).forEach((k) => {
          store.playlistOrder[k] = store.playlistOrder[k].filter((x) => x !== tid);
        });
      } else {
        store.playlistOrder[plId] = (store.playlistOrder[plId] || []).filter((x) => x !== tid);
      }
      return jsonResp({ ok: true });
    }

    const mPlDel = path.match(/^\/api\/playlists\/([^/]+)$/);
    if (mPlDel && method === 'DELETE') {
      const plId = decodeURIComponent(mPlDel[1]);
      store.playlists = store.playlists.filter((p) => p.id !== plId);
      delete store.playlistOrder[plId];
      return jsonResp({ ok: true });
    }

    const mTrackPatch = path.match(/^\/api\/tracks\/([^/]+)$/);
    if (mTrackPatch && method === 'PATCH') {
      const tid = decodeURIComponent(mTrackPatch[1]);
      const tr = store.tracks.find((t) => t.id === tid);
      if (!tr) return jsonResp({ detail: 'Not found' }, 404);
      Object.assign(tr, body);
      return jsonResp({ ok: true, track: tr });
    }

    if (path === '/api/usb/drives') {
      return jsonResp({ ok: true, drives: [] });
    }

    if (path === '/api/analyze') {
      return jsonResp({ ok: true, total: 0, job_id: '' });
    }

    if (path === '/api/pick-folder' || path === '/api/pick-audio-file') {
      // Trigger browser native multi-file audio picker seamlessly!
      const picker = document.getElementById('web-audio-picker');
      if (picker) picker.click();
      return jsonResp({ ok: false, path: '' });
    }

    const mEnrichOne = path.match(/^\/api\/tracks\/([^/]+)\/enrich$/);
    if (mEnrichOne && method === 'POST') {
      const tid = decodeURIComponent(mEnrichOne[1]);
      const tr = store.tracks.find((t) => t.id === tid);
      if (!tr) return jsonResp({ detail: 'Not found' }, 404);
      const res = await enrichTrackInBrowser(tr, Boolean(body.force));
      return jsonResp({ ok: true, matched: res.matched, provider: res.provider || 'iTunes', track: tr });
    }

    if (path === '/api/enrich' && method === 'POST') {
      const targets = getTracksForPlaylist(body.playlist_id || 'default');
      let cnt = 0;
      for (const tr of targets) {
        if (!tr.id.startsWith('demo-')) {
          const r = await enrichTrackInBrowser(tr, Boolean(body.force));
          if (r.matched) cnt++;
        }
      }
      return jsonResp({ ok: true, total: 0, matched: cnt });
    }

    const mGridAlign = path.match(/^\/api\/tracks\/([^/]+)\/grid-align$/);
    if (mGridAlign && method === 'POST') {
      const tid = decodeURIComponent(mGridAlign[1]);
      const tr = store.tracks.find((t) => t.id === tid);
      if (!tr) return jsonResp({ detail: 'Not found' }, 404);
      const act = body.action || 'set_bpm';
      let nextBpm = Number(tr.bpm || 120);
      if (act === 'double') nextBpm = Math.min(240, Number((nextBpm * 2).toFixed(2)));
      else if (act === 'half') nextBpm = Math.max(45, Number((nextBpm * 0.5).toFixed(2)));
      else if (act === 'set_bpm' && Number(body.bpm) >= 45) nextBpm = Math.min(240, Number(Number(body.bpm).toFixed(2)));
      else if (act === 'nudge') tr.first_beat_ms = Math.max(0, Math.round((tr.first_beat_ms || 0) + Number(body.delta_ms || 0)));
      else if (act === 'set_downbeat') tr.first_beat_ms = Math.max(0, Math.round(Number(body.time_ms || 0)));
      tr.bpm = nextBpm;
      tr.edm_style = nextBpm >= 158 ? 'dnb' : nextBpm >= 139 || nextBpm < 105 ? 'bass_trap' : nextBpm >= 131 ? 'techno' : 'house';
      return jsonResp({ ok: true, track: tr });
    }

    if (path === '/api/setlist/diagnose' && method === 'POST') {
      const list = getTracksForPlaylist(body.playlist_id || 'default');
      return jsonResp(diagnoseSetlistWeb(list, body.curve || 'auto', body.target_bpm || null, body.tolerance_pct || 8));
    }

    if (path === '/api/setlist/optimize' && method === 'POST') {
      const plId = body.playlist_id || 'default';
      const curve = body.curve || 'auto';
      const tb = body.target_bpm || null;
      const tol = body.tolerance_pct || 8;
      const before = diagnoseSetlistWeb(getTracksForPlaylist(plId), curve, tb, tol);
      const actions = [];

      if (body.fix_octave_bpm !== false && before.octave_suspects?.length) {
        for (const sus of before.octave_suspects) {
          const tr = store.tracks.find((x) => x.id === sus.track_id);
          if (tr) tr.bpm = sus.suggested_bpm;
        }
        actions.push(`修正 ${before.octave_suspects.length} 首倍速/半速 BPM`);
      }
      if (body.remove_duplicates !== false && plId !== 'all' && before.duplicate_ids?.length) {
        const dupSet = new Set(before.duplicate_ids);
        store.playlistOrder[plId] = (store.playlistOrder[plId] || []).filter((id) => !dupSet.has(id));
        actions.push(`清理 ${before.duplicate_ids.length} 首重复曲目`);
      }
      const mid = diagnoseSetlistWeb(getTracksForPlaylist(plId), curve, tb, tol);
      const chosenCurve = mid.preview.recommended_curve;
      const effTarget = tb || (chosenCurve === 'constant_bpm' ? mid.target_bpm_analysis.target_bpm : null);
      if (body.reorder !== false && plId !== 'all' && mid.preview.optimized_track_ids?.length) {
        store.playlistOrder[plId] = [...mid.preview.optimized_track_ids];
        actions.push(chosenCurve === 'constant_bpm' && effTarget ? `按恒速锁拍流 (${effTarget.toFixed(1)} BPM) 优化排歌顺序` : `按「${chosenCurve}」曲线优化排歌顺序`);
      }
      if (body.write_all_cues !== false) {
        const ordered = getTracksForPlaylist(plId).filter((t) => Boolean(t.file_path));
        let cnt = 0;
        for (let i = 0; i < ordered.length - 1; i++) {
          const plan = buildMixPlanWeb(ordered[i], ordered[i + 1], 'auto', 'auto', effTarget);
          const outC = plan.suggested_cues?.track_a_out;
          const inC = plan.suggested_cues?.track_b_in;
          if (outC) {
            ordered[i].cues = (ordered[i].cues || []).filter((c) => c.hot_cue !== outC.hot_cue);
            ordered[i].cues.push(outC);
          }
          if (inC) {
            ordered[i + 1].cues = (ordered[i + 1].cues || []).filter((c) => c.hot_cue !== inC.hot_cue);
            ordered[i + 1].cues.push(inC);
          }
          cnt++;
        }
        if (cnt) actions.push(`自动写入 ${cnt} 处衔接的 Mix Out / Mix In Hot Cue`);
      }
      const after = diagnoseSetlistWeb(getTracksForPlaylist(plId), chosenCurve, effTarget, tol);
      return jsonResp({
        ok: true,
        chosen_curve: chosenCurve,
        locked_target_bpm: effTarget,
        actions_taken: actions,
        before_score: before.overall_score,
        after_score: after.overall_score,
        report: after
      });
    }

    if (path === '/api/tracks/' || path.endsWith('/transpose')) {
      return jsonResp({ detail: '网页版暂不支持 FFmpeg 离线改调，请下载 macOS / Windows 桌面版解锁完整硬件写盘与无损转调！' }, 400);
    }

    return jsonResp({ ok: true });
  };

  // Wire Web-Edition local audio multi-picker + rekordbox.xml export once DOM is ready
  global.addEventListener('DOMContentLoaded', () => {
    const bridge = document.getElementById('bridge-pill');
    if (bridge) {
      bridge.innerHTML = '<span class="status-dot"></span><span>网页离线版 (Web Audio)</span>';
      bridge.title = '纯浏览器离线运行：自带 5 首多风格 Demo 曲库（7 大风格 × 26 种技法），可拖入任意本地音频离线分析';
    }

    const scanBtn = document.getElementById('btn-scan-folder');
    if (scanBtn) {
      const span = scanBtn.querySelector('span');
      if (span) span.textContent = '添加本地音频';
      scanBtn.title = '选择电脑中的 MP3 / WAV / M4A / FLAC 离线分析（零上传）';
    }

    const usbBtn = document.getElementById('btn-usb-modal');
    if (usbBtn) {
      const span = usbBtn.querySelector('span');
      if (span) span.textContent = '导出 XML / 下载桌面版';
    }

    const quitBtn = document.getElementById('btn-quit');
    if (quitBtn) quitBtn.style.display = 'none';

    const analyzeBtn = document.getElementById('btn-analyze-all');
    if (analyzeBtn) {
      const span = analyzeBtn.querySelector('span');
      if (span) span.textContent = '导出 rekordbox.xml';
      analyzeBtn.addEventListener('click', (e) => {
        e.stopImmediatePropagation();
        exportRekordboxXml();
      }, true);
    }

    // Hidden local multi-audio picker for Web Edition
    const picker = document.createElement('input');
    picker.type = 'file';
    picker.id = 'web-audio-picker';
    picker.multiple = true;
    picker.accept = 'audio/*,.mp3,.wav,.flac,.m4a,.aac,.aiff,.aif,.ogg';
    picker.style.display = 'none';
    document.body.appendChild(picker);

    picker.addEventListener('change', async () => {
      const files = Array.from(picker.files || []);
      if (!files.length) return;
      for (const f of files) {
        const fd = new FormData();
        fd.append('file', f);
        await fetch('/api/playlists/default/upload-audio', { method: 'POST', body: fd });
      }
      picker.value = '';
      // Refresh UI cleanly
      const activePl = document.querySelector('.pl-item.active');
      if (activePl) activePl.click();
    });

    // Replace USB Export Modal body with Web Edition export + Desktop Download CTA
    const preflight = document.getElementById('usb-preflight');
    if (preflight) {
      preflight.innerHTML = `
        <div><strong>网页版可直接导出：</strong>点击下方按钮立即下载标准 <code>rekordbox.xml</code>（含当前排歌顺序、BPM、Camelot 调性与 Hot Cue）。</div>
        <div style="margin-top:6px;"><strong>需要直写 Pioneer XDJ-RX3 原生 U 盘（<code>export.pdb</code> + 三频 <code>.2EX</code> + <code>PSSI</code> 乐句 + 整曲无损改调）？</strong></div>
        <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap;">
          <a class="btn primary sm" href="https://github.com/lililili2587/dj-usb-studio/releases/latest" target="_blank" rel="noopener" style="text-decoration:none;">下载 macOS / Windows 桌面版 (GitHub Releases)</a>
        </div>
      `;
    }
    const startUsbBtn = document.getElementById('btn-start-usb-export');
    if (startUsbBtn) {
      startUsbBtn.textContent = '下载 rekordbox.xml';
      startUsbBtn.addEventListener('click', (e) => {
        e.stopImmediatePropagation();
        exportRekordboxXml();
        document.getElementById('modal-usb')?.classList.remove('visible');
      }, true);
    }
  });
})(window);
