// DJ USB Studio — Main Desktop Workbench Controller
(() => {
  const { DjMixer, drawThreeBandWaveform, renderPhraseRibbonHtml, formatTime } = window.DjUsbMixer;

  let state = {
    lang: localStorage.getItem('djusb_lang') || 'zh',
    playlists: [],
    tracks: [],
    musicFolders: [],
    activePlaylistId: localStorage.getItem('djusb_pl') || 'default',
    filterMode: 'all', // 'all' | 'matched' | 'unmatched'
    gridCols: Number(localStorage.getItem('djusb_cols')) || 2,
    wheelKey: null,
    dragTrackId: null,
    usbDrives: [],
    selectedUsbPath: '',
    lastSyncRevision: -1,
    transposeTrackId: null,
    gridTrackId: null,
    edmStyles: [],
    mixTechniques: [],
    techniquesByStyle: {},
    coachBrowseStyle: 'house',
    selectedTechnique: 'auto',
    currentMixPlan: null,
    targetBpmLocked: true,
    targetBpm: 0,
    targetBpmUserPinned: false,
    targetBpmTolerance: 8,
    stemEngine: { available: false, device: 'none', device_label: '', install_hint: '' },
    aiDirector: { available: false, models: [], default_model: '', reason: '' },
    aiCurateResult: null
  };

  const STYLE_META_MAP = {
    house: { short: 'House', name: 'House / Tech House', icon: '🏠' },
    techno: { short: 'Techno', name: 'Techno / Melodic Techno', icon: '⚡' },
    edm_drop: { short: 'EDM Drop', name: 'EDM / Big Room / Bass House', icon: '🔥' },
    trance_prog: { short: 'Trance/Prog', name: 'Trance / Progressive', icon: '🌊' },
    dnb: { short: 'DnB', name: 'Drum & Bass / Jungle', icon: '🥁' },
    bass_trap: { short: 'Bass/Trap', name: 'Dubstep / Trap / Bass', icon: '💥' },
    darkwave: { short: 'Darkwave', name: 'Darkwave / Coldwave / Synth', icon: '🖤' }
  };
  const STYLE_CYCLE_ORDER = ['house', 'techno', 'edm_drop', 'trance_prog', 'dnb', 'bass_trap', 'darkwave'];

  const CAMELOT_KEY_NAMES = {
    '1A': 'Ab min', '2A': 'Eb min', '3A': 'Bb min', '4A': 'F min',
    '5A': 'C min', '6A': 'G min', '7A': 'D min', '8A': 'A min',
    '9A': 'E min', '10A': 'B min', '11A': 'F# min', '12A': 'C# min',
    '1B': 'B maj', '2B': 'F# maj', '3B': 'C# maj', '4B': 'Ab maj',
    '5B': 'Eb maj', '6B': 'Bb maj', '7B': 'F maj', '8B': 'C maj',
    '9B': 'G maj', '10B': 'D maj', '11B': 'A maj', '12B': 'E maj'
  };

  function shiftCamelotLocal(code, semitones) {
    const p = parseCamelot(code);
    if (!p) return '';
    const semi = Math.round(Number(semitones) || 0);
    const nextNum = (((p.num - 1 + semi * 7) % 12) + 12) % 12 + 1;
    return `${nextNum}${p.letter}`;
  }

  const I18N = {
    zh: {
      brandSub: 'XDJ-RX3 本地整曲排歌 · 混音预听 · 原生 U 盘写入',
      scanFolder: '扫描本地音乐',
      importOnline: '导入在线歌单 / CSV',
      analyzeAll: '整曲深度分析',
      exportUsb: '导出到 XDJ-RX3 U 盘',
      quit: '退出',
      mixNow: '预听 A→B 衔接',
      autoMixSet: '整单连播混音',
      bassSwap: '低音切频',
      bpmSync: '自动对速',
      playlistsTitle: '排歌歌单 (Crates)',
      newCrate: '新建',
      camelotWheel: 'Camelot 调性轮盘',
      clear: '清除',
      localFolders: '已关联本机目录',
      filterAll: '全部',
      filterMatched: '已匹配',
      filterUnmatched: '缺文件',
      enrichCovers: '补全封面',
      smartOrder: '智能排歌',
      dragHint: '💡 提示：直接拖动任意曲目卡片即可自由调整 XDJ-RX3 U 盘上的最终排歌顺序；点击「🎧 听衔接」可立即用整曲预听上首 Outro → 本首 Intro 的真实混音手感。'
    },
    en: {
      brandSub: 'XDJ-RX3 Full-Track Sequencer · Dual-Deck Audition · Native USB Export',
      scanFolder: 'Scan Local Folder',
      importOnline: 'Import Tracklist / CSV',
      analyzeAll: 'Analyze Full Tracks',
      exportUsb: 'Export XDJ-RX3 USB',
      quit: 'Quit',
      mixNow: 'Audition A→B Mix',
      autoMixSet: 'Auto-Mix Full Set',
      bassSwap: 'Bass Swap',
      bpmSync: 'Auto BPM',
      playlistsTitle: 'Crates / Sets',
      newCrate: 'New',
      camelotWheel: 'Camelot Key Wheel',
      clear: 'Clear',
      localFolders: 'Indexed Music Folders',
      filterAll: 'All',
      filterMatched: 'Matched',
      filterUnmatched: 'Missing File',
      enrichCovers: 'Auto Artwork',
      smartOrder: 'Smart Sequence',
      dragHint: '💡 Tip: Drag any card to reorder your XDJ-RX3 USB setlist. Click "🎧 Hear Mix" to audition the full-track Outro → Intro transition.'
    }
  };

  function showToast(msg, ms = 2800) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('visible');
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.remove('visible'), ms);
  }

  function escapeHtml(s) {
    return String(s || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
      ...opts
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || data.message || `HTTP ${res.status}`);
    return data;
  }

  // Camelot harmony helpers
  function parseCamelot(code) {
    const m = String(code || '').trim().toUpperCase().match(/^(\d{1,2})([AB])$/);
    if (!m) return null;
    const num = Number(m[1]);
    if (num < 1 || num > 12) return null;
    return { num, letter: m[2] };
  }

  function camelotCompatible(refCode, targetCode) {
    const a = parseCamelot(refCode);
    const b = parseCamelot(targetCode);
    if (!a || !b) return false;
    const diff = Math.min((b.num - a.num + 12) % 12, (a.num - b.num + 12) % 12);
    if (a.letter === b.letter && diff <= 1) return true;
    if (a.letter !== b.letter && diff === 0) return true;
    if (a.letter === b.letter && ((b.num - a.num + 12) % 12 === 2)) return true;
    return false;
  }

  function bestBpmRatio(bpmA, bpmB) {
    const a = Number(bpmA) || 0;
    const b = Number(bpmB) || 0;
    if (a < 45 || b < 45) return { pct: 0, mode: 'direct', canMatch: true };
    const cands = [
      { mode: 'direct', ratio: a / b },
      { mode: 'double', ratio: a / (b * 2) },
      { mode: 'half', ratio: a / (b * 0.5) }
    ].sort((x, y) => Math.abs(x.ratio - 1) - Math.abs(y.ratio - 1));
    const best = cands[0];
    const pct = (best.ratio - 1) * 100;
    return { pct, mode: best.mode, canMatch: Math.abs(pct) <= 10.0 };
  }

  function suggestTransposeSemitones(refCamelot, targetCamelot) {
    if (!parseCamelot(refCamelot) || !parseCamelot(targetCamelot)) return 0;
    if (camelotCompatible(refCamelot, targetCamelot)) return 0;
    for (const delta of [1, -1, 2, -2, 3, -3]) {
      const shifted = shiftCamelotLocal(targetCamelot, delta);
      if (shifted && camelotCompatible(refCamelot, shifted)) return delta;
    }
    return 0;
  }

  function evaluateTargetBpmFitLocal(rawBpm, targetBpm, tol = 8) {
    const b = Number(rawBpm) || 0;
    const t = Number(targetBpm) || 0;
    const tolerance = Math.max(3, Math.min(12, Number(tol) || 8));
    if (b < 45 || t < 45) return { raw_bpm: b, target_bpm: t, pct_shift: 0, mode: 'direct', zone: 'green', fits: true };
    const cands = [
      { mode: 'direct', ratio: t / b },
      { mode: 'double', ratio: t / (b * 2) },
      { mode: 'half', ratio: t / (b * 0.5) }
    ].sort((x, y) => Math.abs(x.ratio - 1) - Math.abs(y.ratio - 1));
    const best = cands[0];
    const pct = Number(((best.ratio - 1) * 100).toFixed(1));
    const absPct = Math.abs(pct);
    const zone = absPct <= 4.0 ? 'green' : (absPct <= tolerance ? 'amber' : 'red');
    return { raw_bpm: b, target_bpm: t, pct_shift: pct, mode: best.mode, zone, fits: absPct <= tolerance };
  }

  function computeOptimalTargetBpmLocal(tracks, tol = 8) {
    const bpms = (tracks || []).filter((t) => t.file_path && Number(t.bpm) >= 45).map((t) => Number(t.bpm));
    if (!bpms.length) return 128.0;
    if (bpms.length === 1) return Math.round(bpms[0] * 2) / 2;
    const sorted = [...bpms].sort((a, b) => a - b);
    const med = Math.round(sorted[Math.floor(sorted.length / 2)] * 2) / 2;
    const cands = new Set([med]);
    bpms.forEach((b) => {
      const base = Math.round(b * 2) / 2;
      [-3, -2, -1, 0, 1, 2, 3].forEach((off) => {
        const v = base + off;
        if (v >= 75 && v <= 185) cands.add(v);
      });
    });
    let bestBpm = med, bestScore = -1e9;
    cands.forEach((cand) => {
      let fitCnt = 0, greenCnt = 0, stretch = 0;
      bpms.forEach((b) => {
        const f = evaluateTargetBpmFitLocal(b, cand, tol);
        if (f.fits) {
          fitCnt++;
          stretch += Math.abs(f.pct_shift);
          if (f.zone === 'green') greenCnt++;
        }
      });
      const sc = fitCnt * 100 + greenCnt * 14 - stretch * 1.8 - Math.abs(cand - med) * 0.25;
      if (sc > bestScore) { bestScore = sc; bestBpm = cand; }
    });
    return Number(bestBpm.toFixed(1));
  }

  function smartSequenceTracks(tracks, preset = 'warmup') {
    if (tracks.length <= 2) return [...tracks];
    if (preset === 'constant_bpm') {
      const tol = state.targetBpmTolerance || 8;
      const anchor = (state.targetBpmLocked && state.targetBpm >= 50) ? state.targetBpm : computeOptimalTargetBpmLocal(tracks, tol);
      const inPool = [];
      const outliers = [];
      tracks.forEach((t) => {
        const f = evaluateTargetBpmFitLocal(t.bpm, anchor, tol);
        if (f.fits) inPool.push(t);
        else outliers.push(t);
      });
      const orderPool = (group) => {
        if (group.length <= 2) return [...group];
        const p = [...group].sort((a, b) => (a.energy || 3) - (b.energy || 3) || Math.abs(evaluateTargetBpmFitLocal(a.bpm, anchor, tol).pct_shift) - Math.abs(evaluateTargetBpmFitLocal(b.bpm, anchor, tol).pct_shift));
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
            s -= Math.abs(evaluateTargetBpmFitLocal(c.bpm, anchor, tol).pct_shift) * 0.9;
            if (prev.edm_style && prev.edm_style === c.edm_style) s += 8;
            if (s > bestS) { bestS = s; bestI = i; }
          }
          out.push(p.splice(bestI, 1)[0]);
        }
        return out;
      };
      outliers.sort((a, b) => (a.bpm || 0) - (b.bpm || 0));
      return [...orderPool(inPool), ...outliers];
    }

    const pool = [...tracks];
    const n = pool.length;

    // Choose opening track according to performance curve preset
    if (preset === 'bpm_smooth') {
      pool.sort((a, b) => (a.bpm || 124) - (b.bpm || 124));
    } else if (preset === 'harmonic_dark') {
      pool.sort((a, b) => (a.energy || 3) - (b.energy || 3) || String(a.camelot || '99').localeCompare(String(b.camelot || '99')));
    } else {
      pool.sort((a, b) => (a.energy || 3) - (b.energy || 3) || (a.bpm || 120) - (b.bpm || 120));
    }

    const ordered = [pool.shift()];
    while (pool.length > 0) {
      const prev = ordered[ordered.length - 1];
      const posFrac = ordered.length / Math.max(1, n - 1);
      // Target energy profile per preset
      let targetEnergy = 3;
      if (preset === 'warmup') {
        targetEnergy = 1.5 + posFrac * 3.3; // Smooth climb 1.5 -> 4.8
      } else if (preset === 'peak_wave') {
        // Double peak: build -> peak 1 (~0.35) -> breather (~0.58) -> peak 2 (~0.82) -> cool down
        targetEnergy = posFrac < 0.35
          ? 2.0 + (posFrac / 0.35) * 2.8
          : posFrac < 0.58
          ? 4.8 - ((posFrac - 0.35) / 0.23) * 2.0
          : posFrac < 0.84
          ? 2.8 + ((posFrac - 0.58) / 0.26) * 2.2
          : 5.0 - ((posFrac - 0.84) / 0.16) * 1.8;
      } else if (preset === 'harmonic_dark') {
        targetEnergy = 2.6 + Math.sin(posFrac * Math.PI) * 1.6;
      } else {
        targetEnergy = prev.energy || 3;
      }

      let bestIdx = 0;
      let bestScore = -1e9;
      for (let i = 0; i < pool.length; i++) {
        const cand = pool[i];
        let score = 0;
        const a = parseCamelot(prev.camelot);
        const b = parseCamelot(cand.camelot);
        const harmWeight = preset === 'harmonic_dark' ? 1.55 : 1.0;
        if (a && b) {
          const d = Math.min((b.num - a.num + 12) % 12, (a.num - b.num + 12) % 12);
          if (d === 0 && a.letter === b.letter) score += 42 * harmWeight;
          else if (d === 0 && a.letter !== b.letter) score += 38 * harmWeight;
          else if (d === 1 && a.letter === b.letter) score += 34 * harmWeight;
          else if (((b.num - a.num + 12) % 12) === 2 && a.letter === b.letter) score += 22 * harmWeight;
          else score -= d * 6 * harmWeight;
        }

        if (prev.bpm && cand.bpm) {
          if (preset === 'harmonic_dark') {
            const br = bestBpmRatio(prev.bpm, cand.bpm);
            score += br.canMatch ? Math.max(-10, 20 - Math.abs(br.pct) * 2.0) : -24;
          } else if (preset === 'bpm_smooth') {
            const pctDiff = Math.abs((cand.bpm - prev.bpm) / Math.max(45, prev.bpm)) * 100;
            score += pctDiff <= 4 ? (34 - pctDiff * 5) : (-16 - pctDiff * 3.5);
          } else {
            const bDiff = Math.abs(cand.bpm - prev.bpm);
            score += Math.max(-28, 24 - bDiff * 2.1);
          }
        }

        const candE = Number(cand.energy || 3);
        const eGap = Math.abs(candE - targetEnergy);
        score += preset === 'peak_wave' ? (16 - eGap * 7.5) : (10 - eGap * 4.0);

        if (score > bestScore) {
          bestScore = score;
          bestIdx = i;
        }
      }
      ordered.push(pool.splice(bestIdx, 1)[0]);
    }
    return ordered;
  }

  function renderSetArc(list) {
    const strip = document.getElementById('set-arc-strip');
    const metaEl = document.getElementById('set-arc-meta');
    const wrap = document.getElementById('set-arc-svg-wrap');
    if (!strip || !wrap) return;

    const playable = list.filter((t) => Boolean(t.file_path));
    if (playable.length < 2) {
      strip.style.display = 'none';
      return;
    }
    strip.style.display = 'block';

    const totalSec = playable.reduce((s, t) => s + (Number(t.duration) || 0), 0);
    const bpms = playable.map((t) => Number(t.bpm) || 124);
    const minBpm = Math.min(...bpms);
    const maxBpm = Math.max(...bpms);
    const bpmSpan = Math.max(12, maxBpm - minBpm);

    let okTransitions = 0;
    const totalTrans = playable.length - 1;
    const transMeta = [];
    const lockedOn = state.targetBpmLocked && state.targetBpm >= 50;
    for (let i = 0; i < totalTrans; i++) {
      const a = playable[i];
      const b = playable[i + 1];
      const keyOk = !a.camelot || !b.camelot || camelotCompatible(a.camelot, b.camelot);
      const br = bestBpmRatio(a.bpm, b.bpm);
      const lockedBothOk = lockedOn
        && evaluateTargetBpmFitLocal(a.bpm, state.targetBpm, state.targetBpmTolerance).fits
        && evaluateTargetBpmFitLocal(b.bpm, state.targetBpm, state.targetBpmTolerance).fits;
      let status = 'ok';
      if (!lockedBothOk && !br.canMatch) status = 'jump';
      else if (!keyOk) status = 'warn';
      if (status === 'ok') okTransitions += 1;
      transMeta.push({ a, b, status, keyOk, br });
    }

    const smoothPct = Math.round((okTransitions / Math.max(1, totalTrans)) * 100);
    const mins = Math.round(totalSec / 60);
    if (metaEl) {
      const lockTxt = lockedOn ? ` · 🔒 恒速 ${state.targetBpm.toFixed(1)} BPM (±${state.targetBpmTolerance}%)` : '';
      metaEl.textContent = `SET ARC · ${playable.length} 首 · 约 ${mins} 分钟 · ${minBpm.toFixed(0)}–${maxBpm.toFixed(0)} BPM · 平顺度 ${smoothPct}%${lockTxt}`;
    }

    // Render at exact 1:1 native CSS pixel aspect ratio (ZERO horizontal stretching of circles or text!)
    const wrapW = Math.round(wrap.clientWidth || 780);
    const W = Math.max(wrapW, playable.length * 76, 520);
    const H = 96;
    const padX = 34;
    const plotW = W - padX * 2;
    const stepX = playable.length > 1 ? plotW / (playable.length - 1) : 0;

    const pts = playable.map((t, i) => {
      const x = padX + i * stepX;
      const bpm = Number(t.bpm) || 124;
      const y = 62 - ((bpm - minBpm) / bpmSpan) * 38; // y in [24..62]
      const eH = Math.max(8, Math.min(34, (Number(t.energy) || 3) * 6.5));
      return { x, y, eH, t, i };
    });

    const areaPath = pts.length >= 2
      ? `M ${pts[0].x.toFixed(1)} 72 ` + pts.map((p) => `L ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ') + ` L ${pts[pts.length - 1].x.toFixed(1)} 72 Z`
      : '';

    let svg = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">`;
    svg += `<defs>
      <linearGradient id="arcAreaGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#3cd3fe" stop-opacity="0.16" />
        <stop offset="100%" stop-color="#3cd3fe" stop-opacity="0.0" />
      </linearGradient>
      <linearGradient id="arcBarGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#3cd3fe" stop-opacity="0.26" />
        <stop offset="100%" stop-color="#3cd3fe" stop-opacity="0.05" />
      </linearGradient>
    </defs>`;

    // Subtle crisp horizontal guide lines (Apple Chart style)
    [24, 43, 62].forEach((gy) => {
      svg += `<line x1="12" y1="${gy}" x2="${W - 12}" y2="${gy}" stroke="rgba(235,235,245,0.07)" stroke-width="1" stroke-dasharray="2 4" />`;
    });
    svg += `<line x1="12" y1="72" x2="${W - 12}" y2="72" stroke="rgba(235,235,245,0.1)" stroke-width="1" />`;

    // Soft area fill under BPM curve
    if (areaPath) {
      svg += `<path d="${areaPath}" fill="url(#arcAreaGrad)" />`;
    }

    // Crisp rounded energy bars behind each track node
    pts.forEach((p) => {
      const barY = 72 - p.eH;
      svg += `<rect x="${(p.x - 10).toFixed(1)}" y="${barY.toFixed(1)}" width="20" height="${p.eH.toFixed(1)}" rx="4" fill="url(#arcBarGrad)" />`;
      svg += `<rect x="${(p.x - 10).toFixed(1)}" y="${barY.toFixed(1)}" width="20" height="2" rx="1" fill="rgba(60,211,254,0.45)" />`;
    });

    // Colored transition segments (clickable to audition A->B)
    transMeta.forEach((tm, idx) => {
      const p1 = pts[idx];
      const p2 = pts[idx + 1];
      const stroke = tm.status === 'ok' ? '#00dac3' : tm.status === 'warn' ? '#ff9f0a' : '#ff4245';
      const dash = tm.status === 'jump' ? 'stroke-dasharray="5 4"' : '';
      const midX = (p1.x + p2.x) / 2;
      const midY = (p1.y + p2.y) / 2;
      const tip = `#${idx + 1} ${tm.a.title} (${tm.a.bpm ? Number(tm.a.bpm).toFixed(0) : '--'}/${tm.a.camelot || '--'}) → #${idx + 2} ${tm.b.title} (${tm.b.bpm ? Number(tm.b.bpm).toFixed(0) : '--'}/${tm.b.camelot || '--'})`;
      svg += `<g class="arc-trans-hit" data-arc-a="${escapeHtml(tm.a.id)}" data-arc-b="${escapeHtml(tm.b.id)}" style="cursor:pointer;">`;
      svg += `<title>点击试听衔接：${escapeHtml(tip)}</title>`;
      svg += `<line x1="${p1.x.toFixed(1)}" y1="${p1.y.toFixed(1)}" x2="${p2.x.toFixed(1)}" y2="${p2.y.toFixed(1)}" stroke="transparent" stroke-width="18" />`;
      svg += `<line x1="${p1.x.toFixed(1)}" y1="${p1.y.toFixed(1)}" x2="${p2.x.toFixed(1)}" y2="${p2.y.toFixed(1)}" stroke="${stroke}" stroke-width="2.4" stroke-linecap="round" ${dash} />`;
      if (tm.status !== 'ok') {
        svg += `<circle cx="${midX.toFixed(1)}" cy="${midY.toFixed(1)}" r="4" fill="#09090b" stroke="${stroke}" stroke-width="2" />`;
      }
      svg += `</g>`;
    });

    // Crisp 1:1 circular track nodes + unstretched SF Pro labels (BPM top, # + Camelot bottom)
    pts.forEach((p) => {
      const cam = p.t.camelot ? ` · ${p.t.camelot}` : '';
      svg += `<g class="arc-node-hit" data-arc-track="${escapeHtml(p.t.id)}" style="cursor:pointer;">`;
      svg += `<title>#${p.i + 1} ${escapeHtml(p.t.artist)} - ${escapeHtml(p.t.title)} (${p.t.bpm ? Number(p.t.bpm).toFixed(1) : '--'} BPM · ${escapeHtml(p.t.camelot || '--')} · E${p.t.energy || 3})</title>`;
      svg += `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.8" fill="#09090b" stroke="#3cd3fe" stroke-width="2.2" />`;
      svg += `<text x="${p.x.toFixed(1)}" y="${(p.y - 9).toFixed(1)}" text-anchor="middle" fill="rgba(255,255,255,0.88)" font-size="11" font-weight="600" font-family="-apple-system, BlinkMacSystemFont, sans-serif">${p.t.bpm ? Math.round(p.t.bpm) : ''}</text>`;
      svg += `<text x="${p.x.toFixed(1)}" y="88" text-anchor="middle" fill="rgba(235,235,245,0.55)" font-size="10.5" font-weight="600" font-family="-apple-system, BlinkMacSystemFont, sans-serif">${String(p.i + 1).padStart(2, '0')}${escapeHtml(cam)}</text>`;
      svg += `</g>`;
    });

    svg += `</svg>`;
    wrap.innerHTML = svg;

    wrap.querySelectorAll('.arc-trans-hit').forEach((g) => {
      g.addEventListener('click', async () => {
        const trA = state.tracks.find((x) => x.id === g.getAttribute('data-arc-a'));
        const trB = state.tracks.find((x) => x.id === g.getAttribute('data-arc-b'));
        if (!trA || !trB) return;
        state.selectedTechnique = 'auto';
        const card = document.querySelector(`.track-card[data-track-id="${CSS.escape(trB.id)}"]`);
        if (card) card.scrollIntoView({ behavior: 'smooth', block: 'center' });
        try {
          const plan = await mixer.auditionPairTransition(trA, trB, { technique: 'auto' });
          showToast(`🎧 正在演示「${plan.technique_info?.short_zh || 'DJ 混音'}」：${trA.title} → ${trB.title}`);
        } catch (err) {
          showToast(`预听衔接失败：${err.message}`);
        }
      });
    });

    wrap.querySelectorAll('.arc-node-hit').forEach((g) => {
      g.addEventListener('click', () => {
        const tid = g.getAttribute('data-arc-track');
        const card = document.querySelector(`.track-card[data-track-id="${CSS.escape(tid)}"]`);
        if (card) card.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    });
  }

  async function openHarmonyAuditModal(curveOverride = null) {
    const modal = document.getElementById('modal-harmony-audit');
    const summaryEl = document.getElementById('audit-summary');
    const listEl = document.getElementById('audit-list');
    const scoreNumEl = document.getElementById('doctor-score-num');
    const gradeEl = document.getElementById('doctor-grade-pill');
    const deltaEl = document.getElementById('doctor-delta-pill');
    const barsEl = document.getElementById('doctor-bars');
    const bridgeEl = document.getElementById('doctor-bridge-box');
    const applyAllBtn = document.getElementById('btn-doctor-apply-all');
    const enrichBtn = document.getElementById('btn-doctor-enrich-covers');
    const curveSel = document.getElementById('doctor-curve-select');
    if (!modal || !summaryEl || !listEl) return;

    const curve = curveOverride || curveSel?.value || 'auto';
    modal.classList.add('visible');
    summaryEl.textContent = '正在执行 5 维度整单深度诊断…';
    listEl.innerHTML = '';

    let report;
    try {
      report = await api('/api/setlist/diagnose', {
        method: 'POST',
        body: JSON.stringify({
          playlist_id: state.activePlaylistId,
          curve,
          target_bpm: state.targetBpmLocked && state.targetBpm >= 50 ? state.targetBpm : null,
          tolerance_pct: state.targetBpmTolerance || 8
        })
      });
    } catch (err) {
      summaryEl.textContent = `诊断失败：${err.message}`;
      return;
    }

    const score = Number(report.overall_score || 0);
    const grade = String(report.grade || 'B');
    const preview = report.preview || {};
    const sub = report.subscores || {};

    if (scoreNumEl) {
      scoreNumEl.textContent = String(score);
      scoreNumEl.className = `doctor-score-num grade-${grade.toLowerCase()}`;
    }
    if (gradeEl) {
      const gradeMap = { S: 'S 级 · 演出现场就绪', A: 'A 级 · 流畅高质', B: 'B 级 · 可进一步打磨', C: 'C 级 · 存在多处隐患', D: 'D 级 · 强烈建议优化' };
      gradeEl.textContent = gradeMap[grade] || `${grade} 级`;
    }
    if (deltaEl) {
      if (preview.score_delta > 0) {
        deltaEl.style.display = 'inline-block';
        deltaEl.textContent = `一键完善预计 ${preview.before_score} → ${preview.after_score} 分 (+${preview.score_delta})`;
      } else {
        deltaEl.style.display = 'none';
      }
    }

    const styleSummary = Object.entries(report.style_distribution || {})
      .sort((a, b) => b[1] - a[1])
      .slice(0, 3)
      .map(([sid, cnt]) => `${(STYLE_META_MAP[sid]?.short || sid)}×${cnt}`)
      .join(' · ');
    summaryEl.textContent = `共 ${report.playable_count || 0}/${report.track_count || 0} 首本地音频 · 约 ${report.total_duration_min || 0} 分钟${styleSummary ? ` · ${styleSummary}` : ''}`;

    if (barsEl) {
      const dims = [
        ['和声流畅', sub.harmony ?? 0],
        ['速度平顺', sub.bpm_flow ?? 0],
        ['能量弧线', sub.energy_arc ?? 0],
        ['混音锚点', sub.transition_readiness ?? 0],
        ['RX3 安全', sub.hardware_safety ?? 0]
      ];
      barsEl.innerHTML = dims
        .map(([lbl, val]) => {
          const cls = val >= 80 ? '' : val >= 60 ? 'mid' : 'low';
          return `
            <div class="doc-bar-row">
              <span>${lbl}</span>
              <div class="doc-bar-track"><div class="doc-bar-fill ${cls}" style="width:${Math.max(4, Math.min(100, val))}%"></div></div>
              <span class="doc-bar-val">${val}</span>
            </div>
          `;
        })
        .join('');
    }

    if (applyAllBtn) {
      const canOpt = (report.playable_count || 0) >= 2;
      applyAllBtn.disabled = !canOpt;
      applyAllBtn.textContent = preview.score_delta > 0
        ? `✨ 一键完善当前歌单（${preview.before_score} → ${preview.after_score} 分）`
        : '✨ 一键重排并补齐全部 Hot Cue';
    }
    if (enrichBtn) {
      const missArt = Number(preview.missing_artwork_count || 0);
      enrichBtn.style.display = missArt > 0 ? 'inline-flex' : 'none';
      enrichBtn.textContent = `补全 ${missArt} 首缺失封面`;
    }

    const bpmLockEl = document.getElementById('doctor-bpm-lock-box');
    const tba = report.target_bpm_analysis;
    if (bpmLockEl && tba && (report.playable_count || 0) >= 2) {
      bpmLockEl.style.display = 'flex';
      const recBpm = Number(tba.target_bpm || tba.auto_recommended_bpm || 128).toFixed(1);
      bpmLockEl.innerHTML = `
        <div>
          <strong>🔒 恒定主速度评估（${recBpm} BPM · ±${tba.tolerance_pct || 8}%）：</strong>
          覆盖 <strong>${tba.in_pool_count}/${report.playable_count} 首 (${tba.coverage_pct}%)</strong>
          · 🟢 无损区 ${tba.green_count} 首 · 🟡 降速厚重 ${tba.amber_pitchdown_count} 首 / 提速 ${tba.amber_pitchup_count} 首${tba.outlier_count ? ` · 🔴 超速 ${tba.outlier_count} 首` : ''}
        </div>
        <button class="btn sm" id="btn-doctor-lock-bpm" type="button">${state.targetBpmLocked ? `按 ${recBpm} BPM 恒速重排` : `🔒 锁定 ${recBpm} BPM 并排歌`}</button>
      `;
      document.getElementById('btn-doctor-lock-bpm')?.addEventListener('click', async () => {
        setTargetBpmLock(true, Number(recBpm));
        if (curveSel) curveSel.value = 'constant_bpm';
        document.getElementById('btn-doctor-apply-all')?.click();
      });
    } else if (bpmLockEl) {
      bpmLockEl.style.display = 'none';
    }

    if (bridgeEl) {
      const bridges = report.bridge_suggestions || [];
      if (bridges.length > 0) {
        bridgeEl.style.display = 'block';
        bridgeEl.innerHTML = `
          <div><strong>🌉 过桥曲补歌建议（解决大跨速断崖）：</strong></div>
          ${bridges.map((b) => `<div style="margin-top:4px;">• ${escapeHtml(b.recipe_zh)}</div>`).join('')}
        `;
      } else {
        bridgeEl.style.display = 'none';
      }
    }

    const issues = report.issues || [];
    if (issues.length === 0) {
      listEl.innerHTML = `
        <div class="audit-row" style="border-color:rgba(16,185,129,0.45);background:rgba(16,185,129,0.08);">
          <div class="audit-row-info">
            <div class="audit-row-title">🎉 太棒了！当前歌单没有任何严重冲突或格式隐患</div>
            <div class="audit-row-sub">和声路径、BPM 过渡、能量曲线、Hot Cue 与 XDJ-RX3 兼容性都已达到直接上机水准！</div>
          </div>
        </div>
      `;
      return;
    }

    const sevLabel = { critical: '严重', warning: '建议优化', tip: '提示' };
    listEl.innerHTML = issues
      .map((iss) => {
        const rowCls = iss.severity === 'critical' ? 'jump' : iss.severity === 'warning' ? 'warn' : '';
        const fp = iss.fix_params || {};
        let actionBtns = '';
        if (iss.fix_action === 'transpose' && fp.track_id && fp.semitones) {
          actionBtns += `<button class="btn primary sm" data-doc-tp="${escapeHtml(fp.track_id)}" data-doc-semi="${fp.semitones}" type="button">改调 ${fp.semitones > 0 ? `+${fp.semitones}` : fp.semitones}st → ${escapeHtml(fp.target_camelot || '')}</button>`;
        } else if ((iss.fix_action === 'bpm_double' || iss.fix_action === 'bpm_half') && fp.track_id) {
          const act = fp.action || (iss.fix_action === 'bpm_double' ? 'double' : 'half');
          actionBtns += `<button class="btn primary sm" data-doc-bpm="${escapeHtml(fp.track_id)}" data-doc-act="${act}" type="button">修正 BPM ${act === 'double' ? '×2' : '÷2'}</button>`;
        } else if (iss.fix_action === 'remove_duplicate' && fp.track_id && state.activePlaylistId !== 'all') {
          actionBtns += `<button class="btn sm" data-doc-dedup="${escapeHtml(fp.track_id)}" type="button">移除重复</button>`;
        }
        if (iss.track_a_id && iss.track_b_id && iss.fix_action !== 'remove_duplicate') {
          actionBtns += `<button class="btn sm" data-doc-play-a="${escapeHtml(iss.track_a_id)}" data-doc-play-b="${escapeHtml(iss.track_b_id)}" type="button">▶ 试听衔接</button>`;
        }
        return `
          <div class="audit-row ${rowCls}">
            <div class="audit-row-info">
              <div class="audit-row-title"><span class="sev-pill ${iss.severity}">${sevLabel[iss.severity] || '提示'}</span>${escapeHtml(iss.title_zh)}</div>
              <div class="audit-row-sub">${escapeHtml(iss.detail_zh)} <span style="color:#99f6e4;">→ ${escapeHtml(iss.fix_hint_zh)}</span></div>
            </div>
            ${actionBtns ? `<div class="audit-row-actions">${actionBtns}</div>` : ''}
          </div>
        `;
      })
      .join('');

    // Wire inline quick-fix buttons
    listEl.querySelectorAll('[data-doc-tp]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tid = btn.getAttribute('data-doc-tp');
        const semi = Number(btn.getAttribute('data-doc-semi') || 0);
        btn.disabled = true;
        btn.textContent = '改调中…';
        try {
          const curTr = state.tracks.find((x) => x.id === tid);
          const nextSemi = Math.max(-6, Math.min(6, (Number(curTr?.transpose_semitones) || 0) + semi));
          await api(`/api/tracks/${encodeURIComponent(tid)}/transpose`, {
            method: 'POST',
            body: JSON.stringify({ semitones: nextSemi, mode: 'preserve_tempo' })
          });
          await refreshState();
          await openHarmonyAuditModal();
          showToast(`🎹 已完成单曲改调并刷新歌单评分！`);
        } catch (err) {
          btn.disabled = false;
          showToast(`改调失败：${err.message}`);
        }
      });
    });

    listEl.querySelectorAll('[data-doc-bpm]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tid = btn.getAttribute('data-doc-bpm');
        const action = btn.getAttribute('data-doc-act');
        btn.disabled = true;
        btn.textContent = '修正中…';
        try {
          await api(`/api/tracks/${encodeURIComponent(tid)}/grid-align`, {
            method: 'POST',
            body: JSON.stringify({ action, update_cues: true })
          });
          await refreshState();
          await openHarmonyAuditModal();
          showToast(`✅ 已修正异常倍速 BPM 并同步刷新诊断！`);
        } catch (err) {
          btn.disabled = false;
          showToast(`修正失败：${err.message}`);
        }
      });
    });

    listEl.querySelectorAll('[data-doc-dedup]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tid = btn.getAttribute('data-doc-dedup');
        btn.disabled = true;
        try {
          await api(`/api/playlists/${encodeURIComponent(state.activePlaylistId)}/tracks/${encodeURIComponent(tid)}`, { method: 'DELETE' });
          await refreshState();
          await openHarmonyAuditModal();
          showToast('🧹 已清理重复曲目！');
        } catch (err) {
          btn.disabled = false;
          showToast(`清理失败：${err.message}`);
        }
      });
    });

    listEl.querySelectorAll('[data-doc-play-a]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const trA = state.tracks.find((x) => x.id === btn.getAttribute('data-doc-play-a'));
        const trB = state.tracks.find((x) => x.id === btn.getAttribute('data-doc-play-b'));
        if (!trA || !trB) return;
        modal.classList.remove('visible');
        state.selectedTechnique = 'auto';
        try {
          await mixer.auditionPairTransition(trA, trB, { technique: 'auto' });
        } catch (err) {
          showToast(`试听失败：${err.message}`);
        }
      });
    });
  }

  async function exportPrintableCueSheet() {
    const playable = getVisibleTracks().filter((t) => Boolean(t.file_path));
    if (playable.length === 0) {
      showToast('当前歌单没有已匹配曲目可导出演出单');
      return;
    }
    const activePlName = document.getElementById('active-playlist-title')?.textContent?.trim() || 'DJ Setlist';
    showToast('正在生成上机演出备忘单 (Cue Sheet)…');

    const lockedOn = state.targetBpmLocked && state.targetBpm >= 50;
    const plans = [];
    for (let i = 0; i < playable.length - 1; i++) {
      try {
        const p = await api('/api/mix/plan', {
          method: 'POST',
          body: JSON.stringify({
            track_a_id: playable[i].id,
            track_b_id: playable[i + 1].id,
            style: 'auto',
            technique: 'auto',
            target_bpm: lockedOn ? state.targetBpm : null
          })
        });
        plans.push(p);
      } catch {
        plans.push(null);
      }
    }

    const totalMins = Math.round(playable.reduce((s, t) => s + (Number(t.duration) || 0), 0) / 60);
    const rowsHtml = playable
      .map((t, i) => {
        const plan = i > 0 ? plans[i - 1] : null;
        const sm = STYLE_META_MAP[t.edm_style] || { short: t.edm_style || '--' };
        let bpmCell = t.bpm ? Number(t.bpm).toFixed(1) : '--';
        if (lockedOn && t.bpm) {
          const fit = evaluateTargetBpmFitLocal(t.bpm, state.targetBpm, state.targetBpmTolerance);
          const sign = fit.pct_shift >= 0 ? '+' : '';
          const pColor = fit.zone === 'green' ? '#6ee7b7' : fit.zone === 'amber' ? '#fcd34d' : '#fda4af';
          bpmCell = `${Number(t.bpm).toFixed(1)}<div style="font-size:10.5px;color:${pColor};">${fit.fits ? `→ ${state.targetBpm.toFixed(1)} (${sign}${fit.pct_shift}%)` : `超速 ${sign}${fit.pct_shift}%`}</div>`;
        }
        const mixCell = plan
          ? `<div><strong>${escapeHtml(plan.technique_info?.short_zh || plan.active_technique)}</strong> (${plan.transition_bars}b)</div>
             <div class="sub">A 出: Bar ${plan.deck_a?.start_bar || 1} (${formatTime((plan.deck_a?.mix_start_ms || 0) / 1000)}) → B 进: Bar ${plan.deck_b?.start_bar || 1} (${formatTime((plan.deck_b?.cue_in_ms || 0) / 1000)})</div>
             <div class="tip">${escapeHtml(plan.xdj_rx3_tip || '')}</div>`
          : `<div class="sub">开场曲 (Intro / Bar 1.1)</div>`;
        return `
          <tr>
            <td class="num">${String(i + 1).padStart(2, '0')}</td>
            <td><div class="title">${escapeHtml(t.title)}</div><div class="sub">${escapeHtml(t.artist)}${t.album ? ` · ${escapeHtml(t.album)}` : ''}</div></td>
            <td class="mono">${bpmCell}</td>
            <td class="key">${escapeHtml(t.camelot || '--')}</td>
            <td><span class="tag">${escapeHtml(sm.short)}</span></td>
            <td>${mixCell}</td>
          </tr>
        `;
      })
      .join('');

    const html = `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width,initial-scale=1.0" />
<title>${escapeHtml(activePlName)} — DJ USB Studio 演出备忘单</title>
<style>
  body { margin:0; padding:24px; background:#0a0b0d; color:#f3f4f6; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }
  .wrap { max-width:980px; margin:0 auto; }
  header { display:flex; justify-content:space-between; align-items:flex-end; border-bottom:1px solid #262a33; padding-bottom:14px; margin-bottom:18px; flex-wrap:wrap; gap:10px; }
  h1 { margin:0; font-size:20px; letter-spacing:-0.01em; }
  .meta { color:#9ca3af; font-size:12.5px; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th { text-align:left; font-size:11px; text-transform:uppercase; letter-spacing:0.06em; color:#9ca3af; padding:8px 10px; border-bottom:1px solid #262a33; }
  td { padding:10px; border-bottom:1px solid #1b1e26; vertical-align:top; }
  .num { font-weight:800; color:#f97316; font-variant-numeric:tabular-nums; }
  .title { font-weight:700; color:#fff; }
  .sub { font-size:11.5px; color:#9ca3af; margin-top:2px; }
  .tip { font-size:11px; color:#6ee7b7; margin-top:4px; line-height:1.45; }
  .mono { font-weight:700; font-variant-numeric:tabular-nums; white-space:nowrap; }
  .key { font-weight:800; color:#2dd4bf; white-space:nowrap; }
  .tag { display:inline-block; padding:2px 7px; border-radius:4px; background:#191d24; border:1px solid #2b303b; font-size:11px; color:#d1d5db; white-space:nowrap; }
  @media print {
    body { background:#fff; color:#111; padding:10px; }
    .title { color:#000; }
    .sub { color:#444; }
    .tip { color:#0f766e; }
    th, td { border-color:#ddd; }
    .tag { background:#f3f4f6; border-color:#d1d5db; color:#111; }
  }
</style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>🎧 ${escapeHtml(activePlName)} — Setlist Cue Sheet</h1>
        <div class="meta">DJ USB Studio (XDJ-RX3) · 共 ${playable.length} 首 · 约 ${totalMins} 分钟 · 导出时间 ${new Date().toLocaleString()}</div>
      </div>
      <button onclick="window.print()" style="background:#f97316;color:#fff;border:none;padding:7px 14px;border-radius:6px;font-weight:700;cursor:pointer;">🖨 打印 / 存 PDF</button>
    </header>
    <table>
      <thead>
        <tr><th>#</th><th>曲目 / 歌手</th><th>BPM</th><th>Key</th><th>风格</th><th>推荐接歌技法 · 出入点 & XDJ-RX3 提示</th></tr>
      </thead>
      <tbody>${rowsHtml}</tbody>
    </table>
  </div>
</body>
</html>`;

    const safeName = activePlName.replace(/[\\/:*?"<>|]+/g, '_').slice(0, 48) || 'setlist';
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([html], { type: 'text/html;charset=utf-8' }));
    a.download = `${safeName}-cue-sheet.html`;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 250);
    showToast(`✅ 已导出演出备忘单「${safeName}-cue-sheet.html」（手机打开或打印即可上机！）`, 3600);
  }

  function renderStyleTechniquePicker(activeStyleId, activeTechId, recommendedTechId) {
    const tabsEl = document.getElementById('coach-style-tabs');
    const cardsEl = document.getElementById('coach-tech-cards');
    const grouped = state.techniquesByStyle || {};
    const styleKey = grouped[activeStyleId] ? activeStyleId : (Object.keys(grouped)[0] || 'house');
    state.coachBrowseStyle = styleKey;

    if (tabsEl) {
      tabsEl.innerHTML = STYLE_CYCLE_ORDER.map((sid) => {
        const sm = STYLE_META_MAP[sid] || { icon: '🎵', short: sid };
        const cnt = (grouped[sid] || []).length;
        const isAct = sid === styleKey;
        const isAutoRec = recommendedTechId && (grouped[sid] || []).some((t) => t.id === recommendedTechId);
        return `<button class="coach-style-tab ${isAct ? 'active' : ''}" data-coach-style="${sid}" type="button">${sm.icon} ${escapeHtml(sm.short)} <span class="tab-cnt">(${cnt})${isAutoRec ? ' ⭐' : ''}</span></button>`;
      }).join('');

      tabsEl.querySelectorAll('[data-coach-style]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const nextSid = btn.getAttribute('data-coach-style');
          renderStyleTechniquePicker(nextSid, state.currentMixPlan?.active_technique || state.selectedTechnique, state.currentMixPlan?.recommended_technique || null);
        });
      });
    }

    if (cardsEl) {
      const list = grouped[styleKey] || [];
      cardsEl.innerHTML = list
        .map((tech) => {
          const isAct = tech.id === activeTechId;
          const isRec = tech.id === recommendedTechId;
          return `
            <button class="tech-pick-card ${isAct ? 'active' : ''}" data-pick-tech="${escapeHtml(tech.id)}" type="button">
              <div class="tech-pick-top">
                <span class="tech-pick-name">${isRec ? '⭐ ' : ''}${escapeHtml(tech.short_zh || tech.name_zh)}</span>
                <span class="tech-pick-tag">${escapeHtml(tech.tag || `${tech.default_bars}小节`)} · ${tech.default_bars}b</span>
              </div>
              <div class="tech-pick-desc">${escapeHtml(tech.summary_zh || '')}</div>
            </button>
          `;
        })
        .join('');

      cardsEl.querySelectorAll('[data-pick-tech]').forEach((card) => {
        card.addEventListener('click', async () => {
          const techId = card.getAttribute('data-pick-tech');
          state.selectedTechnique = techId;
          if (mixer.decks.a.track && mixer.decks.b.track) {
            try {
              const plan = await mixer.auditionPairTransition(mixer.decks.a.track, mixer.decks.b.track, { technique: techId });
              showToast(`🎚 已切换技法「${plan.technique_info?.short_zh || techId}」并重新演示！`);
            } catch (err) {
              showToast(`切换技法失败：${err.message}`);
            }
          } else {
            renderStyleTechniquePicker(styleKey, techId, state.currentMixPlan?.recommended_technique || null);
            showToast('已选定技法；请载入 Deck A & B 或点击下方曲目「🎧 听衔接」立即演示！');
          }
        });
      });
    }
  }

  function renderMixCoach(plan) {
    state.currentMixPlan = plan;
    if (plan.techniques_by_style) state.techniquesByStyle = plan.techniques_by_style;
    const strip = document.getElementById('mix-coach-strip');
    if (!strip || !plan) return;
    setCoachDrawerOpen(true);

    const styleMeta = STYLE_META_MAP[plan.effective_style] || { icon: '🎛', name: plan.effective_style || 'EDM' };
    const styleBadge = document.getElementById('coach-style-badge');
    const techTitle = document.getElementById('coach-tech-title');
    const bpmBadge = document.getElementById('coach-bpm-badge');
    const harmBadge = document.getElementById('coach-harmony-badge');
    const liveBar = document.getElementById('coach-live-bar');
    const anchorsEl = document.getElementById('coach-anchors-row');
    const stepsEl = document.getElementById('coach-steps-row');
    const tipEl = document.getElementById('coach-rx3-tip');

    if (styleBadge) styleBadge.textContent = `${styleMeta.icon} ${styleMeta.name}`;
    if (techTitle) techTitle.textContent = `${plan.technique_info?.name_zh || plan.active_technique}（${plan.transition_bars} 小节）`;
    if (bpmBadge) bpmBadge.textContent = `🎚 ${plan.bpm_sync?.desc_zh || ''}`;
    if (harmBadge) {
      harmBadge.textContent = `🎹 ${plan.harmony?.label_zh || ''}`;
      harmBadge.classList.toggle('ok', Boolean(plan.harmony?.compatible));
      harmBadge.classList.toggle('warn', !plan.harmony?.compatible);
    }
    if (liveBar) {
      liveBar.classList.add('lead');
      liveBar.textContent = `⏳ 准备切入 (${plan.lead_in_bars || 2} 小节前奏)`;
    }

    renderStyleTechniquePicker(plan.effective_style, plan.active_technique, plan.recommended_technique);

    if (anchorsEl) {
      const dA = plan.deck_a || {};
      const dB = plan.deck_b || {};
      const audit = plan.smart_mix_audit || null;
      const dropATxt = dA.drop_ms != null ? ` · 🔥 Drop @ ${formatTime(dA.drop_ms / 1000)}` : '';
      const dropBTxt = dB.drop_ms != null ? ` · 🔥 Drop @ ${formatTime(dB.drop_ms / 1000)}` : '';
      const vocalPill = audit
        ? `<span class="coach-anchor-pill vocal-${escapeHtml(audit.vocal_level || 'ok')}">🎤 <strong>人声：</strong>${escapeHtml(audit.vocal_status_zh || '')}</span>`
        : '';
      const timbrePill = audit
        ? `<span class="coach-anchor-pill">🎨 <strong>音色：</strong>${escapeHtml(audit.mood_a || '')}→${escapeHtml(audit.mood_b || '')} (${audit.timbre_similarity_pct ?? 85}%)</span>`
        : '';
      const srcBadge = audit?.demucs_verified
        ? `<span class="coach-anchor-pill vocal-ok">🎙️ <strong>Demucs 真四分轨</strong></span>`
        : '';
      const needPairSplit = audit && state.stemEngine?.available && (!audit.stems_ready_a || !audit.stems_ready_b);
      const splitPairBtn = needPairSplit
        ? `<button class="coach-stem-action" id="btn-coach-demucs-pair" type="button" title="用本机 GPU 对当前 A+B 两首歌做 Demucs 四分轨，升级人声精准度并解锁去人声混音">🎛️ Demucs 精测 A+B</button>`
        : '';
      const clashHigh = (audit?.vocal_clash_pct || 0) >= 18;
      const muteABtn = audit?.stems_ready_a
        ? `<button class="coach-stem-action ${clashHigh ? 'highlight' : ''}" id="btn-coach-mute-a" type="button" title="切换 Deck A 为去人声伴奏并立即重演衔接">${mixer.decks.a.stemMode === 'instrumental' ? '🔊 A恢复原曲' : '🔇 A去人声混'}</button>`
        : '';
      const muteBBtn = audit?.stems_ready_b
        ? `<button class="coach-stem-action ${clashHigh && !audit.stems_ready_a ? 'highlight' : ''}" id="btn-coach-mute-b" type="button" title="切换 Deck B 为去人声伴奏并立即重演衔接">${mixer.decks.b.stemMode === 'instrumental' ? '🔊 B恢复原曲' : '🔇 B去人声混'}</button>`
        : '';
      const aiCoachBtn = state.aiDirector?.available
        ? `<button class="coach-stem-action ai-btn" id="btn-coach-ai-pair" type="button" title="调用当前 AI 音乐总监（${escapeHtml(state.aiDirector.active_provider_name || 'AI')}）为 A→B 输出定制化实战衔接点评">🧠 AI 总监点评</button>`
        : '';
      const summaryTxt = audit?.summary_zh ? audit.summary_zh : (plan.reason_zh || '');
      anchorsEl.innerHTML = `
        <span class="coach-anchor-pill">🅰 <strong>A 切出：</strong>${escapeHtml(dA.anchor_label || 'Outro')} · Bar ${dA.start_bar || 1} (${formatTime((dA.mix_start_ms || 0) / 1000)})${dropATxt}</span>
        <span class="coach-anchor-pill">🅱 <strong>B 切入：</strong>${escapeHtml(dB.anchor_label || 'Intro')} · Bar ${dB.start_bar || 1} (${formatTime((dB.cue_in_ms || 0) / 1000)})${dropBTxt}</span>
        ${vocalPill}
        ${timbrePill}
        ${srcBadge}
        ${splitPairBtn}
        ${muteABtn}
        ${muteBBtn}
        ${aiCoachBtn}
        <span style="color:var(--label-2);">💡 ${escapeHtml(summaryTxt)}</span>
      `;
      const aiCardEl = document.getElementById('coach-ai-card');
      if (aiCardEl) aiCardEl.style.display = 'none';
      document.getElementById('btn-coach-ai-pair')?.addEventListener('click', async () => {
        const btn = document.getElementById('btn-coach-ai-pair');
        if (!aiCardEl || !dA.track_id || !dB.track_id) return;
        const orig = btn?.textContent || '';
        if (btn) { btn.disabled = true; btn.textContent = '🧠 思考中…'; }
        aiCardEl.style.display = 'flex';
        aiCardEl.innerHTML = `<div class="coach-ai-meta">⏳ 正在调用 <strong>${escapeHtml(state.aiDirector?.active_provider_name || 'AI 音乐总监')}</strong> 分析这两首歌的衔接策略…</div>`;
        try {
          const activeProv = state.aiDirector?.active_provider || 'ollama';
          const res = await api('/api/ai/coach-pair', {
            method: 'POST',
            body: JSON.stringify({
              track_a_id: dA.track_id,
              track_b_id: dB.track_id,
              technique: plan.active_technique || 'auto',
              target_bpm: state.targetBpmLocked && state.targetBpm >= 50 ? state.targetBpm : null,
              provider: activeProv,
              model: getSelectedAiModelForProvider(activeProv)
            })
          });
          const canApplyTech = res.suggested_technique_id && res.suggested_technique_id !== plan.active_technique;
          const canApplyMute = (res.use_vocal_mute === 'a' && audit?.stems_ready_a) || (res.use_vocal_mute === 'b' && audit?.stems_ready_b);
          const applyBtnHtml = (canApplyTech || canApplyMute)
            ? `<button class="coach-stem-action highlight" id="btn-coach-ai-apply" type="button">✨ 采纳 AI 建议重演（${escapeHtml(res.suggested_technique_name)}${canApplyMute ? ` + Deck ${res.use_vocal_mute.toUpperCase()} 去人声` : ''}）</button>`
            : '';
          aiCardEl.innerHTML = `
            <div class="coach-ai-head">
              <span class="coach-ai-title">🧠 ${escapeHtml(res.headline_zh)}</span>
              <div style="display:flex;align-items:center;gap:6px;">
                ${applyBtnHtml}
                <span class="coach-ai-meta">${escapeHtml(res.model)} · ${res.elapsed_sec}s</span>
              </div>
            </div>
            <div class="coach-ai-body">${escapeHtml(res.why_it_works_zh)}</div>
            <div class="coach-ai-move">🎛 <strong>实操要点：</strong>${escapeHtml(res.pro_move_zh)}</div>
          `;
          document.getElementById('btn-coach-ai-apply')?.addEventListener('click', async () => {
            if (canApplyMute) await mixer.setDeckStemMode(res.use_vocal_mute, 'instrumental');
            state.selectedTechnique = res.suggested_technique_id;
            if (mixer.decks.a.track && mixer.decks.b.track) {
              await mixer.auditionPairTransition(mixer.decks.a.track, mixer.decks.b.track, { technique: res.suggested_technique_id });
            }
          });
        } catch (err) {
          aiCardEl.innerHTML = `<div class="coach-ai-meta" style="color:#fda4af;">AI 点评失败：${escapeHtml(err.message)}</div>`;
        } finally {
          if (btn) { btn.disabled = false; btn.textContent = orig; }
        }
      });
      document.getElementById('btn-coach-demucs-pair')?.addEventListener('click', () => {
        const ids = [dA.track_id, dB.track_id].filter(Boolean);
        runDemucsStemJob({
          trackIds: ids,
          onAfter: async () => {
            const freshA = state.tracks.find((x) => x.id === dA.track_id) || mixer.decks.a.track;
            const freshB = state.tracks.find((x) => x.id === dB.track_id) || mixer.decks.b.track;
            if (freshA && freshB) {
              try {
                await mixer.auditionPairTransition(freshA, freshB, { technique: plan.active_technique || 'auto' });
              } catch {}
            }
          }
        });
      });
      document.getElementById('btn-coach-mute-a')?.addEventListener('click', async () => {
        const nextMode = mixer.decks.a.stemMode === 'instrumental' ? 'full' : 'instrumental';
        await mixer.setDeckStemMode('a', nextMode);
        showToast(nextMode === 'instrumental' ? '🔇 Deck A 已切换为 Demucs 去人声伴奏，正在重演…' : '🔊 Deck A 已恢复原曲，正在重演…');
        if (mixer.decks.a.track && mixer.decks.b.track) {
          await mixer.auditionPairTransition(mixer.decks.a.track, mixer.decks.b.track, { technique: plan.active_technique || 'auto' });
        }
      });
      document.getElementById('btn-coach-mute-b')?.addEventListener('click', async () => {
        const nextMode = mixer.decks.b.stemMode === 'instrumental' ? 'full' : 'instrumental';
        await mixer.setDeckStemMode('b', nextMode);
        showToast(nextMode === 'instrumental' ? '🔇 Deck B 已切换为 Demucs 去人声伴奏，正在重演…' : '🔊 Deck B 已恢复原曲，正在重演…');
        if (mixer.decks.a.track && mixer.decks.b.track) {
          await mixer.auditionPairTransition(mixer.decks.a.track, mixer.decks.b.track, { technique: plan.active_technique || 'auto' });
        }
      });
    }

    if (stepsEl) {
      const steps = plan.coach_steps || [];
      stepsEl.innerHTML = steps
        .map(
          (st, idx) => `
          <div class="coach-step-card" data-coach-step="${idx}">
            <div class="coach-step-head">
              <span class="coach-step-title">${escapeHtml(st.title_zh)}</span>
              <span class="coach-step-badge">${escapeHtml(st.badge)}</span>
            </div>
            <div class="coach-step-detail">${escapeHtml(st.detail_zh)}</div>
          </div>
        `
        )
        .join('');
    }

    if (tipEl) {
      tipEl.textContent = `🎛 ${plan.xdj_rx3_tip || ''}`;
    }
  }

  function updateMixCoachProgress(prog) {
    const liveBar = document.getElementById('coach-live-bar');
    const stepsEl = document.getElementById('coach-steps-row');
    if (!prog) return;

    if (liveBar) {
      if (prog.phase === 'lead_in') {
        liveBar.classList.add('lead');
        const tempoHint = prog.tempoRidingNow ? '🎚 拨动 B Tempo 推钮对速中 · ' : '';
        liveBar.textContent = `${tempoHint}⏳ ${Math.max(1, Math.ceil(prog.remainBeats || 0))} 拍后锁拍切入`;
      } else if (prog.phase === 'mixing') {
        liveBar.classList.remove('lead');
        const fxHints = [];
        if (prog.frame) {
          fxHints.push(`CH1 ${Math.round((prog.frame.ch1 ?? 1) * 100)}% / CH2 ${Math.round((prog.frame.ch2 ?? 0) * 100)}%`);
          if (prog.activeTempoLabel) fxHints.push(prog.activeTempoLabel);
          if (prog.frame.a_filter > 0.12) fxHints.push(`A HPF ${Math.round(prog.frame.a_filter * 100)}%`);
          if (prog.frame.a_filter < -0.12) fxHints.push(`A LPF ${Math.round(Math.abs(prog.frame.a_filter) * 100)}%`);
          if (prog.frame.b_filter < -0.12) fxHints.push(`B LPF ${Math.round(Math.abs(prog.frame.b_filter) * 100)}%`);
          if (prog.frame.a_echo > 0.15) fxHints.push(`ECHO ${Math.round(prog.frame.a_echo * 100)}%`);
        }
        const fxStr = fxHints.length ? ` · ${fxHints.join(' · ')}` : '';
        liveBar.textContent = `🎛 Bar ${prog.currentBar}/${prog.totalBars}${fxStr}`;
      } else if (prog.phase === 'done') {
        liveBar.classList.remove('lead');
        liveBar.textContent = `✅ 衔接完成（CH2 100% 接管）`;
      } else {
        liveBar.classList.remove('lead');
        liveBar.textContent = `⏸ 已停止`;
      }
    }

    if (stepsEl) {
      stepsEl.querySelectorAll('.coach-step-card').forEach((card) => {
        const idx = Number(card.getAttribute('data-coach-step'));
        card.classList.toggle('active', prog.phase === 'mixing' && idx === prog.activeStepIndex);
        card.classList.toggle('done', (prog.phase === 'mixing' && idx < prog.activeStepIndex) || prog.phase === 'done');
      });
    }
  }

  function syncLoadedDeckTracks() {
    ['a', 'b'].forEach((k) => {
      const cur = mixer.decks[k]?.track;
      if (!cur) return;
      const fresh = state.tracks.find((x) => x.id === cur.id);
      if (fresh) {
        mixer.decks[k].track = fresh;
        mixer._renderDeckFull(k);
      }
    });
  }

  async function runDemucsStemJob({ trackIds = null, playlistId = null, force = false, onAfter = null } = {}) {
    if (!state.stemEngine?.available) {
      const hint = state.stemEngine?.install_hint || 'pip install demucs';
      showToast(`🎛️ 当前环境未启用 Demucs GPU 分轨（${hint}）`, 4400);
      return;
    }
    try {
      const payload = { force };
      if (Array.isArray(trackIds) && trackIds.length > 0) payload.track_ids = trackIds;
      else payload.playlist_id = playlistId || state.activePlaylistId;

      const res = await api('/api/stems/separate', {
        method: 'POST',
        body: JSON.stringify(payload)
      });
      if (!res.total) {
        showToast('所选曲目均已完成 Demucs 四分轨，可直接在 Deck 上点击「去人声 / 纯人声」切换！', 3400);
        if (onAfter) await onAfter({ status: 'done', total: 0 });
        return;
      }
      showToast(`🎛️ 已启动本机 Demucs 四分轨（${state.stemEngine.device_label}，共 ${res.total} 首）…`, 3200);
      pollJob(res.job_id, async (job) => {
        await refreshState();
        syncLoadedDeckTracks();
        showToast(job.message || '✅ Demucs 四分轨分离完成！', 4200);
        if (onAfter) await onAfter(job);
      });
    } catch (err) {
      showToast(`Demucs 分轨启动失败：${err.message}`, 4200);
    }
  }

  const mixer = new DjMixer({
    onDeckChange: () => renderTrackGrid(),
    onMixPlanChange: (plan) => renderMixCoach(plan),
    onMixProgress: (prog) => updateMixCoachProgress(prog),
    getSelectedTechnique: () => state.selectedTechnique || 'auto',
    getTargetBpm: () => (state.targetBpmLocked && state.targetBpm >= 50 ? state.targetBpm : null),
    onRequestStemSplit: (track, deckKey, targetMode) => {
      if (!state.stemEngine?.available) {
        showToast(`🎛️ ${state.stemEngine?.install_hint || '本地未安装 Demucs（pip install demucs）'}`, 4200);
        return;
      }
      runDemucsStemJob({
        trackIds: [track.id],
        onAfter: async () => {
          const fresh = state.tracks.find((x) => x.id === track.id);
          if (fresh && fresh.stems_ready && mixer.decks[deckKey]?.track?.id === track.id) {
            await mixer.setDeckStemMode(deckKey, targetMode);
          }
        }
      });
    },
    onCuesUpdated: async (trackId, cues) => {
      try {
        await api(`/api/tracks/${encodeURIComponent(trackId)}`, {
          method: 'PATCH',
          body: JSON.stringify({ cues })
        });
        const hit = state.tracks.find((t) => t.id === trackId);
        if (hit) hit.cues = cues;
        showToast('✅ Hot Cue 已保存（导出 XDJ-RX3 U 盘时自动写入）');
      } catch (e) {
        showToast(`保存 Cue 失败：${e.message}`);
      }
    }
  });

  function applyLang() {
    const dict = I18N[state.lang] || I18N.zh;
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const k = el.getAttribute('data-i18n');
      if (dict[k]) el.textContent = dict[k];
    });
    const langBtn = document.getElementById('btn-lang');
    if (langBtn) langBtn.textContent = state.lang === 'zh' ? 'EN' : '中';
  }

  function applyCols(n) {
    state.gridCols = [1, 2, 3].includes(Number(n)) ? Number(n) : 2;
    localStorage.setItem('djusb_cols', String(state.gridCols));
    const grid = document.getElementById('track-grid');
    if (grid) {
      grid.classList.remove('cols-1', 'cols-2', 'cols-3');
      grid.classList.add(`cols-${state.gridCols}`);
    }
    document.querySelectorAll('#col-switcher .seg-btn').forEach((b) => {
      b.classList.toggle('active', Number(b.getAttribute('data-cols')) === state.gridCols);
    });
  }

  async function refreshState() {
    const data = await api(`/api/state?playlist_id=${encodeURIComponent(state.activePlaylistId)}`);
    state.playlists = data.playlists || [];
    state.tracks = data.tracks || [];
    state.musicFolders = data.music_folders || [];
    state.edmStyles = data.edm_styles || [];
    state.mixTechniques = data.mix_techniques || [];
    state.techniquesByStyle = data.techniques_by_style || {};
    state.stemEngine = data.stem_engine || state.stemEngine;
    state.aiDirector = data.ai_director || state.aiDirector;
    const stemBatchBtn = document.getElementById('btn-stems-batch');
    if (stemBatchBtn) {
      stemBatchBtn.title = state.stemEngine?.available
        ? `使用本机 Demucs v4 (${state.stemEngine.device_label}) 批量四分轨当前歌单：升级真声源人声热区并解锁实时「去人声 / 纯人声」混音`
        : `${state.stemEngine?.install_hint || '本地未安装 Demucs（pip install demucs）'}`;
    }
    const aiDirBtn = document.getElementById('btn-ai-director');
    if (aiDirBtn) {
      aiDirBtn.title = state.aiDirector?.available
        ? `当前 AI 引擎：${state.aiDirector.active_provider_name || 'AI'}（点击切换 Ollama / Codex / Antigravity / Gemini·Claude CLI / API）`
        : '点击配置本地 Ollama / Codex CLI / Antigravity CLI 或 OpenAI / DeepSeek / Gemini API';
    }
    if (state.activePlaylistId !== 'all' && !state.playlists.some((p) => p.id === state.activePlaylistId)) {
      state.activePlaylistId = 'default';
    }
    // Automatically compute and lock the optimal Master Set BPM for the current playlist unless user pinned or unlocked it
    if (state.targetBpmLocked && !state.targetBpmUserPinned) {
      const autoOpt = computeOptimalTargetBpmLocal(state.tracks, state.targetBpmTolerance);
      if (autoOpt >= 50) state.targetBpm = autoOpt;
    }
    syncTargetBpmUi();
    renderPlaylists();
    renderFolders();
    renderCamelotWheel();
    renderTrackGrid();
    renderStyleTechniquePicker(state.coachBrowseStyle, state.currentMixPlan?.active_technique || state.selectedTechnique, state.currentMixPlan?.recommended_technique || null);
  }

  function renderPlaylists() {
    const el = document.getElementById('playlist-list');
    if (!el) return;
    const totalAll = state.playlists.reduce((acc, p) => acc + (p.track_count || 0), 0);
    const items = [
      { id: 'all', name: state.lang === 'en' ? 'All Library' : '全部曲库', track_count: totalAll, system: true },
      ...state.playlists
    ];
    el.innerHTML = items
      .map(
        (p) => `
      <div class="pl-item ${state.activePlaylistId === p.id ? 'active' : ''}" data-pl-id="${escapeHtml(p.id)}">
        <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(p.name)}</span>
        <span class="pl-count">${p.track_count || 0}</span>
        ${!p.system && p.id !== 'default' ? `<button class="pl-del" data-del-pl="${escapeHtml(p.id)}" type="button" title="删除歌单">×</button>` : ''}
      </div>
    `
      )
      .join('');

    el.querySelectorAll('.pl-item').forEach((row) => {
      row.addEventListener('click', (e) => {
        if (e.target.closest('.pl-del')) return;
        state.activePlaylistId = row.getAttribute('data-pl-id');
        state.targetBpmUserPinned = false;
        localStorage.setItem('djusb_pl', state.activePlaylistId);
        refreshState();
      });
    });

    el.querySelectorAll('.pl-del').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const pid = btn.getAttribute('data-del-pl');
        if (!confirm('确认删除此歌单？（本机音频文件不会被删除）')) return;
        await api(`/api/playlists/${encodeURIComponent(pid)}`, { method: 'DELETE' });
        if (state.activePlaylistId === pid) state.activePlaylistId = 'default';
        refreshState();
      });
    });

    const activePl = items.find((p) => p.id === state.activePlaylistId);
    const titleEl = document.getElementById('active-playlist-title');
    if (titleEl && activePl) titleEl.textContent = activePl.name;
  }

  function renderFolders() {
    const el = document.getElementById('folder-list');
    if (!el) return;
    if (!state.musicFolders.length) {
      el.innerHTML = `<div style="color:#64748b;">尚未扫描本地目录，点顶部「📂 扫描本地音乐」添加</div>`;
      return;
    }
    el.innerHTML = state.musicFolders
      .map(
        (f) => `<div class="folder-pill"><span>📂 ${escapeHtml(f)}</span><button class="pl-del" data-del-folder="${escapeHtml(f)}" type="button" title="移除目录">×</button></div>`
      )
      .join('');
    el.querySelectorAll('[data-del-folder]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const fp = btn.getAttribute('data-del-folder');
        await api('/api/folders/remove', { method: 'POST', body: JSON.stringify({ folder_path: fp }) });
        refreshState();
      });
    });
  }

  function renderCamelotWheel() {
    const mount = document.getElementById('camelot-wheel-mount');
    const clearBtn = document.getElementById('btn-clear-wheel');
    const statusEl = document.getElementById('wheel-status');
    if (!mount) return;

    const counts = {};
    for (const t of state.tracks) {
      if (t.camelot) counts[t.camelot] = (counts[t.camelot] || 0) + 1;
    }

    const cx = 120;
    const cy = 120;
    const rings = [
      { letter: 'B', rIn: 76, rOut: 112 },
      { letter: 'A', rIn: 38, rOut: 74 }
    ];

    function arcPath(r1, r2, a0, a1) {
      const p1 = [cx + r2 * Math.cos(a0), cy + r2 * Math.sin(a0)];
      const p2 = [cx + r2 * Math.cos(a1), cy + r2 * Math.sin(a1)];
      const p3 = [cx + r1 * Math.cos(a1), cy + r1 * Math.sin(a1)];
      const p4 = [cx + r1 * Math.cos(a0), cy + r1 * Math.sin(a0)];
      return `M ${p1[0].toFixed(1)} ${p1[1].toFixed(1)} A ${r2} ${r2} 0 0 1 ${p2[0].toFixed(1)} ${p2[1].toFixed(1)} L ${p3[0].toFixed(1)} ${p3[1].toFixed(1)} A ${r1} ${r1} 0 0 0 ${p4[0].toFixed(1)} ${p4[1].toFixed(1)} Z`;
    }

    let paths = '';
    for (const ring of rings) {
      for (let h = 1; h <= 12; h++) {
        const code = `${h}${ring.letter}`;
        const cnt = counts[code] || 0;
        const a0 = ((h - 1) * 30 - 105) * (Math.PI / 180);
        const a1 = (h * 30 - 105) * (Math.PI / 180);
        const mid = (a0 + a1) / 2;
        const rTxt = (ring.rIn + ring.rOut) / 2;
        const tx = cx + rTxt * Math.cos(mid);
        const ty = cy + rTxt * Math.sin(mid);

        let fill = cnt > 0 ? 'rgba(255, 255, 255, 0.08)' : 'rgba(255, 255, 255, 0.02)';
        let stroke = 'rgba(255, 255, 255, 0.1)';
        if (state.wheelKey === code) {
          fill = 'rgba(249, 115, 22, 0.5)';
          stroke = '#f97316';
        } else if (state.wheelKey && camelotCompatible(state.wheelKey, code)) {
          fill = 'rgba(45, 212, 191, 0.28)';
          stroke = '#2dd4bf';
        }

        paths += `
          <g class="cw-sector" data-key="${code}" style="cursor:pointer;">
            <path d="${arcPath(ring.rIn, ring.rOut, a0 + 0.015, a1 - 0.015)}" fill="${fill}" stroke="${stroke}" stroke-width="1.1" />
            <text x="${tx.toFixed(1)}" y="${(ty - (cnt ? 3 : 0)).toFixed(1)}" text-anchor="middle" dominant-baseline="middle" fill="${cnt > 0 || state.wheelKey === code ? '#f3f4f6' : '#52525b'}" font-size="9.5" font-weight="700">${code}</text>
            ${cnt > 0 ? `<text x="${tx.toFixed(1)}" y="${(ty + 8).toFixed(1)}" text-anchor="middle" dominant-baseline="middle" fill="#2dd4bf" font-size="8.5" font-weight="700">${cnt}</text>` : ''}
          </g>
        `;
      }
    }

    mount.innerHTML = `<svg viewBox="0 0 240 240" width="100%" style="max-width:214px;display:block;margin:0 auto;">${paths}<circle cx="${cx}" cy="${cy}" r="34" fill="#0a0b0d" stroke="rgba(255,255,255,0.1)" /><text x="${cx}" y="${cy}" text-anchor="middle" dominant-baseline="middle" fill="#e5e7eb" font-size="11.5" font-weight="800">${state.wheelKey || 'ALL'}</text></svg>`;

    mount.querySelectorAll('.cw-sector').forEach((g) => {
      g.addEventListener('click', () => {
        const k = g.getAttribute('data-key');
        state.wheelKey = state.wheelKey === k ? null : k;
        renderCamelotWheel();
        renderTrackGrid();
      });
    });

    if (clearBtn) clearBtn.style.display = state.wheelKey ? 'inline-block' : 'none';
    if (statusEl) {
      statusEl.textContent = state.wheelKey
        ? `已筛选与 ${state.wheelKey} 和谐兼容的曲目`
        : '点击扇区筛选和谐调性曲目';
    }
  }

  function getVisibleTracks() {
    return state.tracks.filter((t) => {
      const hasFile = Boolean(t.file_path);
      if (state.filterMode === 'matched' && !hasFile) return false;
      if (state.filterMode === 'unmatched' && hasFile) return false;
      if (state.wheelKey && !camelotCompatible(state.wheelKey, t.camelot)) return false;
      return true;
    });
  }

  // ==========================================
  // Independent In-Place Track Card Preview Player (100% Isolated from Deck A / B)
  // ==========================================
  const cardPreview = {
    audio: new Audio(),
    trackId: null,
    duration: 0,
    pendingSeekSec: null,
    rafId: null,
    lastTimeStr: ''
  };
  cardPreview.audio.preload = 'auto';

  function resolveCardPreviewUrl(trackId) {
    if (typeof window.__DJ_RESOLVE_AUDIO_URL__ === 'function') {
      return window.__DJ_RESOLVE_AUDIO_URL__(trackId, 'full');
    }
    return `/api/audio/${encodeURIComponent(trackId)}`;
  }

  function updateCardPreviewProgressOnly() {
    const tid = cardPreview.trackId;
    if (!tid) return;
    const esc = CSS.escape(tid);
    const dur = (Number.isFinite(cardPreview.audio.duration) && cardPreview.audio.duration > 0)
      ? cardPreview.audio.duration
      : (cardPreview.duration || 1);
    const cur = Math.max(0, Math.min(dur, cardPreview.audio.currentTime || 0));
    const pct = Math.max(0, Math.min(100, (cur / Math.max(0.01, dur)) * 100));

    const head = document.querySelector(`[data-card-playhead="${esc}"]`);
    const prog = document.querySelector(`[data-card-progress="${esc}"]`);
    const timeEl = document.querySelector(`[data-card-time="${esc}"]`);
    if (head) {
      head.style.left = `${pct.toFixed(2)}%`;
      head.classList.add('active');
    }
    if (prog) {
      prog.style.width = `${pct.toFixed(2)}%`;
      prog.classList.add('active');
    }
    if (timeEl) {
      const txt = `${formatTime(cur)} / ${formatTime(dur)}`;
      if (timeEl.textContent !== txt) timeEl.textContent = txt;
      timeEl.classList.add('active');
    }
  }

  function syncCardPreviewDom() {
    const tid = cardPreview.trackId;
    const isPlaying = Boolean(tid && !cardPreview.audio.paused && !cardPreview.audio.ended);

    document.querySelectorAll('.track-card').forEach((card) => {
      const cid = card.getAttribute('data-track-id');
      const active = Boolean(tid && cid === tid);
      card.classList.toggle('is-previewing', active);
      card.classList.toggle('is-preview-playing', active && isPlaying);
    });

    document.querySelectorAll('[data-card-play]').forEach((btn) => {
      const bid = btn.getAttribute('data-card-play');
      const playingThis = Boolean(tid && bid === tid && isPlaying);
      btn.classList.toggle('playing', playingThis);
      const want = playingThis ? '⏸' : '▶';
      if (btn.textContent !== want) btn.textContent = want;
    });

    document.querySelectorAll('[data-card-playhead]').forEach((el) => {
      const active = Boolean(tid && el.getAttribute('data-card-playhead') === tid);
      if (!active) {
        el.classList.remove('active');
        el.style.left = '0%';
      }
    });
    document.querySelectorAll('[data-card-progress]').forEach((el) => {
      const active = Boolean(tid && el.getAttribute('data-card-progress') === tid);
      if (!active) {
        el.classList.remove('active');
        el.style.width = '0%';
      }
    });
    document.querySelectorAll('[data-card-time]').forEach((el) => {
      const active = Boolean(tid && el.getAttribute('data-card-time') === tid);
      if (!active) {
        el.classList.remove('active');
        if (el.textContent) el.textContent = '';
      }
    });

    if (tid) updateCardPreviewProgressOnly();
  }

  function startCardPreviewRaf() {
    if (cardPreview.rafId) return;
    const tick = () => {
      if (!cardPreview.trackId || cardPreview.audio.paused || cardPreview.audio.ended) {
        cardPreview.rafId = null;
        return;
      }
      updateCardPreviewProgressOnly();
      cardPreview.rafId = requestAnimationFrame(tick);
    };
    cardPreview.rafId = requestAnimationFrame(tick);
  }

  function stopCardPreviewRaf() {
    if (cardPreview.rafId) {
      cancelAnimationFrame(cardPreview.rafId);
      cardPreview.rafId = null;
    }
  }

  function toggleCardPreview(track, seekSec = null) {
    if (!track || !track.file_path) return;
    const isSame = cardPreview.trackId === track.id && Boolean(cardPreview.audio.src);
    const estDur = Number(track.duration) || 0;

    if (seekSec !== null) {
      const clamped = Math.max(0, estDur > 1 ? Math.min(estDur - 0.5, seekSec) : seekSec);
      if (isSame) {
        cardPreview.pendingSeekSec = null;
        try {
          if (cardPreview.audio.readyState >= 1) {
            cardPreview.audio.currentTime = clamped;
          } else {
            cardPreview.pendingSeekSec = clamped;
          }
        } catch {}
        cardPreview.audio.play().catch(() => {});
        syncCardPreviewDom();
        startCardPreviewRaf();
      } else {
        stopCardPreviewRaf();
        cardPreview.audio.pause();
        cardPreview.trackId = track.id;
        cardPreview.duration = estDur;
        cardPreview.pendingSeekSec = clamped;
        cardPreview.audio.src = resolveCardPreviewUrl(track.id);
        cardPreview.audio.load();
        cardPreview.audio.play().catch(() => {});
        syncCardPreviewDom();
      }
      return;
    }

    // Play / Pause button toggle
    if (isSame) {
      if (!cardPreview.audio.paused) {
        cardPreview.audio.pause();
      } else {
        if (cardPreview.audio.ended) {
          try { cardPreview.audio.currentTime = 0; } catch {}
        }
        cardPreview.audio.play().catch(() => {});
      }
      syncCardPreviewDom();
      return;
    }

    // Start playing a new card from the beginning (never touches Deck A / Deck B!)
    stopCardPreviewRaf();
    cardPreview.audio.pause();
    cardPreview.trackId = track.id;
    cardPreview.duration = estDur;
    cardPreview.pendingSeekSec = null;
    cardPreview.audio.src = resolveCardPreviewUrl(track.id);
    cardPreview.audio.load();
    cardPreview.audio.play().catch(() => {});
    syncCardPreviewDom();
  }

  cardPreview.audio.addEventListener('loadedmetadata', () => {
    if (Number.isFinite(cardPreview.audio.duration) && cardPreview.audio.duration > 0) {
      cardPreview.duration = cardPreview.audio.duration;
    }
    if (cardPreview.pendingSeekSec !== null) {
      const target = Math.max(0, Math.min(Math.max(0, cardPreview.duration - 0.5), cardPreview.pendingSeekSec));
      cardPreview.pendingSeekSec = null;
      try { cardPreview.audio.currentTime = target; } catch {}
    }
    updateCardPreviewProgressOnly();
  });
  cardPreview.audio.addEventListener('play', () => {
    syncCardPreviewDom();
    startCardPreviewRaf();
  });
  cardPreview.audio.addEventListener('pause', () => {
    stopCardPreviewRaf();
    syncCardPreviewDom();
  });
  cardPreview.audio.addEventListener('seeked', () => {
    updateCardPreviewProgressOnly();
  });
  cardPreview.audio.addEventListener('ended', () => {
    stopCardPreviewRaf();
    syncCardPreviewDom();
  });

  function renderTrackGrid() {
    const grid = document.getElementById('track-grid');
    if (!grid) return;

    const matchedCnt = state.tracks.filter((t) => Boolean(t.file_path)).length;
    const unmatchedCnt = state.tracks.length - matchedCnt;
    const statM = document.getElementById('stat-matched');
    const statU = document.getElementById('stat-unmatched');
    const rematchBtn = document.getElementById('btn-rematch-missing');
    const copyMissBtn = document.getElementById('btn-copy-missing');
    if (statM) statM.textContent = `${matchedCnt} 首已匹配本机`;
    if (statU) {
      statU.style.display = unmatchedCnt > 0 ? 'inline-block' : 'none';
      statU.textContent = `${unmatchedCnt} 首缺本地文件`;
    }
    if (rematchBtn) rematchBtn.style.display = unmatchedCnt > 0 ? 'inline-block' : 'none';
    if (copyMissBtn) copyMissBtn.style.display = unmatchedCnt > 0 ? 'inline-block' : 'none';

    const list = getVisibleTracks();
    renderSetArc(list);
    if (list.length === 0) {
      grid.innerHTML = `
        <div class="empty-state">
          <strong>当前歌单暂无曲目</strong><br/>
          1. 点顶部 <strong>📂 扫描本地音乐</strong> 导入你电脑里的 WAV / AIFF / FLAC / MP3 曲库<br/>
          2. 或点 <strong>📥 导入在线歌单 / CSV</strong> 粘贴你在网上识别收藏的歌单，软件将自动配对本机文件！
        </div>
      `;
      return;
    }

    const deckIds = mixer.getActiveDeckTrackIds();

    grid.innerHTML = list
      .map((t, idx) => {
        const hasFile = Boolean(t.file_path);
        const isPreviewTrack = Boolean(cardPreview.trackId && cardPreview.trackId === t.id);
        const isPreviewPlaying = Boolean(isPreviewTrack && !cardPreview.audio.paused && !cardPreview.audio.ended);
        const cls = ['track-card'];
        if (!hasFile) cls.push('unmatched');
        if (deckIds.a === t.id) cls.push('on-deck-a');
        if (deckIds.b === t.id) cls.push('on-deck-b');
        if (isPreviewTrack) cls.push('is-previewing');
        if (isPreviewPlaying) cls.push('is-preview-playing');

        const extLabel = (t.file_name || '').split('.').pop().toUpperCase();
        const fmtPill = !hasFile
          ? `<span class="pill fmt-miss">缺本地文件</span>`
          : t.xdj_native
          ? `<span class="pill fmt-ok" title="${escapeHtml(t.xdj_note)}">${escapeHtml(extLabel)} ${t.sample_depth || 16}b</span>`
          : `<span class="pill fmt-conv" title="${escapeHtml(t.xdj_note)}">${escapeHtml(extLabel)}→WAV</span>`;

        const prevTrack = idx > 0 && list[idx - 1].file_path && hasFile ? list[idx - 1] : null;
        let mixCompatDot = '';
        let mixTooltip = '';
        let isTempoShiftPair = false;
        if (prevTrack) {
          const keyOk = !prevTrack.camelot || !t.camelot || camelotCompatible(prevTrack.camelot, t.camelot);
          const bpmDelta = prevTrack.bpm && t.bpm ? (t.bpm - prevTrack.bpm) : 0;
          const bpmTxt = prevTrack.bpm && t.bpm ? `${bpmDelta >= 0 ? '+' : ''}${bpmDelta.toFixed(1)} BPM` : '';
          if (state.targetBpmLocked && state.targetBpm >= 50 && prevTrack.bpm && t.bpm) {
            const fitA = evaluateTargetBpmFitLocal(prevTrack.bpm, state.targetBpm, state.targetBpmTolerance).fits;
            const fitB = evaluateTargetBpmFitLocal(t.bpm, state.targetBpm, state.targetBpmTolerance).fits;
            isTempoShiftPair = fitA !== fitB || (!fitA && !fitB);
          }
          mixCompatDot = `<span class="compat-dot ${isTempoShiftPair ? 'warn' : (keyOk ? 'ok' : 'warn')}"></span>`;
          mixTooltip = isTempoShiftPair
            ? `⚡ 局部变速过桥 #${idx} → #${idx + 1}（无法维持定速 ${state.targetBpm.toFixed(1)} BPM，自动用 Echo/滤波做局部变速切换）`
            : `听 #${idx} → #${idx + 1} 过渡（${state.targetBpmLocked ? `🔒 全场定速 ${state.targetBpm.toFixed(1)} BPM · ` : ''}${keyOk ? '调性和谐' : '调性跨度大，可改调或 Echo 切'}${bpmTxt ? ` · 原速差 ${bpmTxt}` : ''}）`;
        }

        return `
          <div class="${cls.join(' ')}" draggable="${state.activePlaylistId !== 'all'}" data-track-id="${escapeHtml(t.id)}">
            <div class="track-top">
              ${state.activePlaylistId !== 'all' ? '<span class="drag-handle" title="拖动调整排歌顺序">⋮⋮</span>' : ''}
              <span class="order-num">${String(idx + 1).padStart(2, '0')}</span>
              ${t.artwork_file
                ? `<img class="track-art" src="${t.artwork_file.startsWith('http') ? escapeHtml(t.artwork_file) : `/api/artwork/${encodeURIComponent(t.artwork_file)}`}" alt="" />`
                : `<div class="track-art">♪</div>`}
              <div class="track-head-text">
                <div class="track-title" title="${escapeHtml(t.title)}">${escapeHtml(t.title)}</div>
                <div class="track-artist" title="${escapeHtml(`${t.artist}${t.album ? ` · ${t.album}` : ''}${t.year ? ` (${t.year})` : ''}`)}">${escapeHtml(t.artist)}${t.album ? ` · ${escapeHtml(t.album)}` : ''}${t.year ? ` (${t.year})` : ''}${t.duration ? ` · ${formatTime(t.duration)}` : ''}</div>
              </div>
              <div class="track-core-stats">
                <div class="bpm-group" title="BPM（若出现倍速/半速误差，可直接点 ÷2 或 ×2 一键修正并重对齐网格）">
                  ${hasFile && t.bpm ? `<button class="bpm-scale-btn" data-bpm-scale="half" data-track-id="${escapeHtml(t.id)}" type="button" title="BPM 除以 2（如 180 → 90）">÷2</button>` : ''}
                  <span class="stat-bpm">${t.bpm ? Number(t.bpm).toFixed(1) : '--'}</span>
                  ${hasFile && t.bpm ? `<button class="bpm-scale-btn" data-bpm-scale="double" data-track-id="${escapeHtml(t.id)}" type="button" title="BPM 乘以 2（如 90 → 180）">×2</button>` : ''}
                </div>
                <span class="stat-key" title="${escapeHtml(t.musical_key || '')}">${escapeHtml(t.camelot || '--')}</span>
              </div>
            </div>

            <div class="track-badges">
              ${state.targetBpmLocked && state.targetBpm >= 50 && hasFile && t.bpm ? (() => {
                const fit = evaluateTargetBpmFitLocal(t.bpm, state.targetBpm, state.targetBpmTolerance);
                const sign = fit.pct_shift >= 0 ? '+' : '';
                if (!fit.fits) {
                  return `<span class="pill pitch-red" title="超出主速度 ${state.targetBpm.toFixed(1)} BPM ±${state.targetBpmTolerance}% 容差，建议移到压轴变速段或替换">⚠ 超主速 ${sign}${fit.pct_shift}%</span>`;
                }
                const dirTxt = Math.abs(fit.pct_shift) < 0.2 ? '原速锁拍' : (fit.pct_shift < 0 ? `降 ${fit.pct_shift}%` : `升 +${fit.pct_shift}%`);
                return `<span class="pill pitch-${fit.zone}" title="上机开 Master Tempo，拨 Tempo 推钮至 ${sign}${fit.pct_shift}% 即可锁定 ${state.targetBpm.toFixed(1)} BPM">🔒 ${state.targetBpm.toFixed(1)} (${dirTxt})</span>`;
              })() : ''}
              ${hasFile && t.edm_style ? (() => {
                const sm = STYLE_META_MAP[t.edm_style] || { short: t.edm_style, name: t.edm_style };
                return `<span class="pill style-pill" data-cycle-style="${escapeHtml(t.id)}" title="电音风格：${escapeHtml(sm.name)}（点击切换风格，自动匹配专属 DJ 技法）">${escapeHtml(sm.short)}</span>`;
              })() : ''}
              ${hasFile && t.mix_profile && t.mix_profile.timbre && t.mix_profile.timbre.mood_tag ? `<span class="pill timbre-pill" title="声学音色指纹：明亮度 ${Math.round((t.mix_profile.timbre.brightness || 0) * 100)}% · 温暖度 ${Math.round((t.mix_profile.timbre.warmth || 0) * 100)}% · 人声占比 ${Math.round((t.mix_profile.timbre.vocal_ratio || 0) * 100)}%${t.mix_profile.first_vocal_bar ? `（约 Bar ${t.mix_profile.first_vocal_bar} 起人声）` : '（纯器乐/极少人声）'}">${escapeHtml(t.mix_profile.timbre.mood_tag)}${(t.mix_profile.timbre.vocal_ratio || 0) >= 0.42 ? ' · 🎤' : ''}</span>` : ''}
              ${hasFile && (t.stems_ready || t.stem_source === 'demucs') ? `<span class="pill stem-ready-pill" title="已完成本地 Demucs v4 真四分轨（人声/鼓/贝斯/旋律），支持 Deck 一键去人声/纯人声混音">4-STEM</span>` : ''}
              ${hasFile && t.drop_profile && t.drop_profile.drop_count > 0 ? `<span class="pill drop-pill" title="检测到 ${t.drop_profile.drop_count} 个 Drop，主 Drop 位于 ${formatTime((t.drop_profile.main_drop_ms || 0) / 1000)}（冲击度 ${Math.round((t.drop_profile.drop_impact || 0) * 100)}%）">Drop ${formatTime((t.drop_profile.main_drop_ms || 0) / 1000)}</span>` : ''}
              ${Number(t.transpose_semitones) ? `<span class="pill shifted" title="已从原调 ${escapeHtml(t.original_camelot || '--')} 转调">${Number(t.transpose_semitones) > 0 ? `+${t.transpose_semitones}` : t.transpose_semitones}st${t.original_camelot ? ` (${escapeHtml(t.original_camelot)}→${escapeHtml(t.camelot)})` : ''}</span>` : ''}
              ${t.energy ? `<span class="pill energy">E${t.energy}</span>` : ''}
              ${fmtPill}
            </div>

            ${hasFile ? `
              <div class="card-wf-box" data-preview-wf="${escapeHtml(t.id)}">
                <div class="card-wf-stage" data-card-wf-stage="${escapeHtml(t.id)}" title="点击波形任意位置原位试听并显示实时进度（不影响上方 Deck A / B）">
                  <canvas class="card-wf-canvas" data-wf-id="${escapeHtml(t.id)}" width="360" height="32"></canvas>
                  <div class="card-wf-progress" data-card-progress="${escapeHtml(t.id)}"></div>
                  <div class="card-wf-playhead" data-card-playhead="${escapeHtml(t.id)}"></div>
                  <span class="card-wf-time" data-card-time="${escapeHtml(t.id)}"></span>
                </div>
                ${Array.isArray(t.phrases) && t.phrases.length > 0 ? `<div class="card-phrase-strip" data-card-phrases="${escapeHtml(t.id)}">${renderPhraseRibbonHtml(t.phrases, t.duration)}</div>` : ''}
              </div>
            ` : ''}

            <div class="track-actions">
              <div class="act-group-left">
                ${hasFile ? `<button class="act-btn card-play-btn ${isPreviewPlaying ? 'playing' : ''}" data-card-play="${escapeHtml(t.id)}" type="button" title="原位播放 / 暂停（独立试听通道，完全不影响上方 Deck A / B）">${isPreviewPlaying ? '⏸' : '▶'}</button>` : ''}
                ${hasFile ? `<button class="act-btn a" data-load-a="${escapeHtml(t.id)}" type="button" title="载入 Deck A">A</button>` : ''}
                ${hasFile ? `<button class="act-btn b" data-load-b="${escapeHtml(t.id)}" type="button" title="载入 Deck B">B</button>` : ''}
                ${prevTrack ? `<button class="act-btn mix" data-mix-prev="${escapeHtml(prevTrack.id)}" data-mix-cur="${escapeHtml(t.id)}" type="button" title="${escapeHtml(mixTooltip)}">${mixCompatDot}${isTempoShiftPair ? '⚡ 变速衔接' : '▶ 听衔接'}</button>` : ''}
                ${!hasFile ? `<button class="act-btn bind" data-bind-file="${escapeHtml(t.id)}" type="button">绑定本地文件</button>` : ''}
                ${!hasFile && t.source_url ? `<a class="act-btn" href="${escapeHtml(t.source_url)}" target="_blank" rel="noopener" style="text-decoration:none;" title="打开原试听/购买页面">原链接</a>` : ''}
              </div>
              <div class="act-group-right">
                ${hasFile ? `<button class="act-btn ${t.stems_ready ? 'stem-done' : ''}" data-split-stems="${escapeHtml(t.id)}" type="button" title="${t.stems_ready ? '已完成 Demucs 四分轨（点击载入 Deck A 并切换去人声试听）' : '使用本机 Demucs GPU 对此曲做真四分轨分离，解锁实时去人声/纯人声'}">${t.stems_ready ? '4轨✓' : '分轨'}</button>` : ''}
                ${hasFile ? `<button class="act-btn" data-enrich-track="${escapeHtml(t.id)}" type="button" title="联网匹配高清封面、专辑、流派与发行年份">${t.artwork_file ? '配图' : '补封面'}</button>` : ''}
                ${hasFile ? `<button class="act-btn" data-open-grid="${escapeHtml(t.id)}" type="button" title="Beatgrid 与乐段对齐">网格</button>` : ''}
                ${hasFile ? `<button class="act-btn" data-open-tp="${escapeHtml(t.id)}" type="button" title="整曲改调">${Number(t.transpose_semitones) ? `${Number(t.transpose_semitones) > 0 ? `+${t.transpose_semitones}` : t.transpose_semitones}st` : '改调'}</button>` : ''}
                ${hasFile ? `<button class="act-btn" data-bind-file="${escapeHtml(t.id)}" type="button" title="替换本地音频文件">换文件</button>` : ''}
                <button class="act-btn del" data-remove-track="${escapeHtml(t.id)}" type="button" title="从歌单移除">×</button>
              </div>
            </div>
          </div>
        `;
      })
      .join('');

    // Render 3-band waveforms + Beatgrid bar ticks + Drop markers on every card canvas
    grid.querySelectorAll('.card-wf-canvas').forEach((cv) => {
      const tid = cv.getAttribute('data-wf-id');
      const tr = list.find((x) => x.id === tid);
      if (tr) {
        drawThreeBandWaveform(cv, tr.waveform_ui || [], {
          trackId: tr.id,
          bpm: tr.bpm,
          first_beat_ms: tr.first_beat_ms,
          duration: tr.duration,
          phrases: tr.phrases || [],
          drops: tr.drop_profile?.drops || [],
          vocalWindows: tr.mix_profile?.vocal_windows_ms || []
        });
      }
    });

    // Independent in-place card Play / Pause button (zero impact on Deck A / B!)
    grid.querySelectorAll('[data-card-play]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const tid = btn.getAttribute('data-card-play');
        const tr = state.tracks.find((x) => x.id === tid);
        if (tr) toggleCardPreview(tr, null);
      });
    });

    // Click anywhere on card waveform stage to seek & play IN-PLACE without touching Deck A / B!
    grid.querySelectorAll('[data-card-wf-stage]').forEach((stage) => {
      stage.addEventListener('click', (e) => {
        e.stopPropagation();
        const tid = stage.getAttribute('data-card-wf-stage');
        const tr = state.tracks.find((x) => x.id === tid);
        if (!tr || !tr.file_path) return;
        const rect = stage.getBoundingClientRect();
        const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
        const dur = (cardPreview.trackId === tid && Number.isFinite(cardPreview.audio.duration) && cardPreview.audio.duration > 0)
          ? cardPreview.audio.duration
          : (Number(tr.duration) || 0);
        toggleCardPreview(tr, ratio * dur);
      });
    });

    // Click any phrase pill on a track card to jump & play that phrase IN-PLACE!
    grid.querySelectorAll('[data-card-phrases]').forEach((strip) => {
      const tid = strip.getAttribute('data-card-phrases');
      strip.querySelectorAll('.phrase-seg').forEach((seg) => {
        seg.addEventListener('click', (e) => {
          e.stopPropagation();
          const tr = state.tracks.find((x) => x.id === tid);
          if (!tr || !tr.file_path) return;
          const ms = Number(seg.getAttribute('data-phrase-ms') || 0);
          toggleCardPreview(tr, Math.max(0, ms / 1000));
        });
      });
    });

    // Restore live playhead & progress bar immediately if a card is currently previewing
    syncCardPreviewDom();

    // Click style pill to cycle EDM style (immediately updates auto-mix strategy)
    grid.querySelectorAll('[data-cycle-style]').forEach((pill) => {
      pill.addEventListener('click', async (e) => {
        e.stopPropagation();
        const tid = pill.getAttribute('data-cycle-style');
        const tr = state.tracks.find((x) => x.id === tid);
        if (!tr) return;
        const curIdx = STYLE_CYCLE_ORDER.indexOf(tr.edm_style || 'house');
        const nextStyle = STYLE_CYCLE_ORDER[(curIdx + 1) % STYLE_CYCLE_ORDER.length];
        try {
          await api(`/api/tracks/${encodeURIComponent(tid)}`, {
            method: 'PATCH',
            body: JSON.stringify({ edm_style: nextStyle })
          });
          tr.edm_style = nextStyle;
          renderTrackGrid();
          const sm = STYLE_META_MAP[nextStyle];
          showToast(`🎵 已将「${tr.title}」风格切换为 ${sm.icon} ${sm.name}`);
        } catch (err) {
          showToast(`切换风格失败：${err.message}`);
        }
      });
    });

    // Bind card buttons
    grid.querySelectorAll('[data-load-a]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const tr = state.tracks.find((x) => x.id === btn.getAttribute('data-load-a'));
        if (tr) mixer.loadTrack('a', tr, { autoPlay: true });
      });
    });
    grid.querySelectorAll('[data-load-b]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const tr = state.tracks.find((x) => x.id === btn.getAttribute('data-load-b'));
        if (tr) mixer.loadTrack('b', tr, { autoPlay: true });
      });
    });
    grid.querySelectorAll('[data-open-tp]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const tr = state.tracks.find((x) => x.id === btn.getAttribute('data-open-tp'));
        if (tr) openTransposeModal(tr);
      });
    });
    grid.querySelectorAll('[data-open-grid]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const tr = state.tracks.find((x) => x.id === btn.getAttribute('data-open-grid'));
        if (tr) openGridModal(tr);
      });
    });
    grid.querySelectorAll('[data-bpm-scale]').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const tid = btn.getAttribute('data-track-id');
        const action = btn.getAttribute('data-bpm-scale'); // 'half' | 'double'
        if (!tid || !action) return;
        btn.disabled = true;
        try {
          const res = await api(`/api/tracks/${encodeURIComponent(tid)}/grid-align`, {
            method: 'POST',
            body: JSON.stringify({ action, update_cues: true })
          });
          await refreshState();
          const deckIds = mixer.getActiveDeckTrackIds();
          if (deckIds.a === tid && res.track) { mixer.decks.a.track = res.track; mixer._renderDeckFull('a'); }
          if (deckIds.b === tid && res.track) { mixer.decks.b.track = res.track; mixer._renderDeckFull('b'); }
          showToast(`BPM 已修正为 ${Number(res.track?.bpm || 0).toFixed(1)}（网格与乐段已同步重对齐）`);
        } catch (err) {
          showToast(`调整速度失败：${err.message}`);
        } finally {
          btn.disabled = false;
        }
      });
    });
    grid.querySelectorAll('[data-split-stems]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tid = btn.getAttribute('data-split-stems');
        const tr = state.tracks.find((x) => x.id === tid);
        if (!tr) return;
        if (tr.stems_ready) {
          await mixer.loadTrack('a', tr, { autoPlay: true, stemMode: 'instrumental' });
          showToast(`🔇 已载入「${tr.title}」Demucs 去人声伴奏到 Deck A！`);
          return;
        }
        runDemucsStemJob({ trackIds: [tid] });
      });
    });
    grid.querySelectorAll('[data-enrich-track]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tid = btn.getAttribute('data-enrich-track');
        const tr = state.tracks.find((x) => x.id === tid);
        if (!tr) return;
        const origTxt = btn.textContent;
        btn.disabled = true;
        btn.textContent = '匹配中…';
        try {
          const res = await api(`/api/tracks/${encodeURIComponent(tid)}/enrich`, {
            method: 'POST',
            body: JSON.stringify({ force: Boolean(tr.artwork_file) })
          });
          if (res.matched && res.track) {
            await refreshState();
            const alb = res.track.album ? `《${res.track.album}》` : '';
            showToast(`已从 ${res.provider || '音乐库'} 补全封面与信息${alb}！`, 3400);
          } else {
            showToast('未找到高置信度匹配（可检查歌名/歌手格式后重试）');
          }
        } catch (err) {
          showToast(`匹配失败：${err.message}`);
        } finally {
          btn.disabled = false;
          btn.textContent = origTxt;
        }
      });
    });
    grid.querySelectorAll('[data-mix-prev]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const trA = state.tracks.find((x) => x.id === btn.getAttribute('data-mix-prev'));
        const trB = state.tracks.find((x) => x.id === btn.getAttribute('data-mix-cur'));
        if (trA && trB) {
          // Clicking a new track pair resets to smart auto-recommended technique for that pair's style
          state.selectedTechnique = 'auto';
          try {
            const plan = await mixer.auditionPairTransition(trA, trB, { technique: 'auto' });
            showToast(`🎧 正在演示「${plan.technique_info?.short_zh || 'DJ 混音'}」：${trA.title} → ${trB.title}`);
          } catch (e) {
            showToast(`预听衔接失败：${e.message}`);
          }
        }
      });
    });
    grid.querySelectorAll('[data-bind-file]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tid = btn.getAttribute('data-bind-file');
        const pick = await api('/api/pick-audio-file');
        if (!pick.ok || !pick.path) return;
        showToast('正在绑定并分析本地整首音频…');
        await api(`/api/tracks/${encodeURIComponent(tid)}/bind-file`, {
          method: 'POST',
          body: JSON.stringify({ file_path: pick.path, auto_analyze: true })
        });
        await refreshState();
        showToast('✅ 已绑定本机音频并完成整曲分析');
      });
    });
    grid.querySelectorAll('[data-remove-track]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tid = btn.getAttribute('data-remove-track');
        await api(`/api/playlists/${encodeURIComponent(state.activePlaylistId)}/tracks/${encodeURIComponent(tid)}`, {
          method: 'DELETE'
        });
        refreshState();
      });
    });

    // Drag & Drop: both card-to-card reorder AND OS audio-file drop directly onto a card!
    grid.querySelectorAll('.track-card').forEach((card) => {
      if (state.activePlaylistId !== 'all') {
        card.addEventListener('dragstart', () => {
          state.dragTrackId = card.getAttribute('data-track-id');
          card.classList.add('dragging');
        });
        card.addEventListener('dragend', () => {
          state.dragTrackId = null;
          card.classList.remove('dragging');
          grid.querySelectorAll('.drag-over, .file-drop-target').forEach((el) => {
            el.classList.remove('drag-over', 'file-drop-target');
          });
        });
      }
      card.addEventListener('dragover', (e) => {
        e.preventDefault();
        const isOsFile = e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files');
        if (isOsFile) {
          card.classList.add('file-drop-target');
        } else if (state.dragTrackId) {
          card.classList.add('drag-over');
        }
      });
      card.addEventListener('dragleave', () => {
        card.classList.remove('drag-over', 'file-drop-target');
      });
      card.addEventListener('drop', async (e) => {
        const files = e.dataTransfer?.files;
        const targetId = card.getAttribute('data-track-id');
        card.classList.remove('drag-over', 'file-drop-target');

        // 1. OS audio file dropped directly onto this track card -> bind & analyze!
        if (files && files.length > 0) {
          const f = files[0];
          if (/\.(wav|aiff|aif|flac|mp3|m4a|aac|ogg|opus|wma)$/i.test(f.name)) {
            e.preventDefault();
            e.stopPropagation();
            document.getElementById('drop-overlay')?.classList.remove('visible');
            showToast(`正在把「${f.name}」绑定到此曲目并执行整曲分析…`);
            const fd = new FormData();
            fd.append('file', f);
            try {
              const resp = await fetch(`/api/tracks/${encodeURIComponent(targetId)}/upload-audio`, { method: 'POST', body: fd });
              const data = await resp.json();
              if (!resp.ok) throw new Error(data.detail || 'Upload failed');
              await refreshState();
              showToast(`✅ 已成功绑定「${f.name}」并完成整曲分析！`);
            } catch (err) {
              showToast(`绑定失败：${err.message}`);
            }
            return;
          }
          return; // let window drop handler handle .djusb.json / .csv
        }

        // 2. Internal card-to-card drag reorder
        e.preventDefault();
        if (state.activePlaylistId === 'all' || !state.dragTrackId || state.dragTrackId === targetId) return;
        const ids = state.tracks.map((x) => x.id);
        const fromIdx = ids.indexOf(state.dragTrackId);
        const toIdx = ids.indexOf(targetId);
        if (fromIdx < 0 || toIdx < 0) return;
        const [moved] = ids.splice(fromIdx, 1);
        ids.splice(toIdx, 0, moved);
        await api(`/api/playlists/${encodeURIComponent(state.activePlaylistId)}/reorder`, {
          method: 'POST',
          body: JSON.stringify({ track_ids: ids })
        });
        await refreshState();
      });
    });
  }

  async function pollJob(jobId, onDone) {
    const strip = document.getElementById('job-strip');
    const textEl = document.getElementById('job-strip-text');
    const fillEl = document.getElementById('job-progress-fill');
    if (strip) strip.classList.add('visible');

    const timer = setInterval(async () => {
      try {
        const res = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
        const job = res.job;
        const pct = job.total > 0 ? Math.round((job.current / job.total) * 100) : 10;
        if (textEl) textEl.textContent = job.message || '';
        if (fillEl) fillEl.style.width = `${Math.max(5, Math.min(100, pct))}%`;
        if (job.status === 'done' || job.status === 'error') {
          clearInterval(timer);
          setTimeout(() => {
            if (strip) strip.classList.remove('visible');
          }, 2600);
          if (onDone) onDone(job);
        }
      } catch {
        clearInterval(timer);
      }
    }, 500);
  }

  // USB Modal helpers
  async function refreshUsbModal() {
    const drivesRes = await api('/api/usb/drives');
    state.usbDrives = drivesRes.drives || [];
    const listEl = document.getElementById('usb-drive-list');
    const pathInput = document.getElementById('usb-custom-path');

    if (listEl) {
      if (state.usbDrives.length === 0) {
        listEl.innerHTML = `<div style="font-size:12px;color:#94a3b8;padding:8px;">暂未检测到外接 U 盘。请插入 FAT32 / exFAT / HFS+ U 盘后点「刷新 U 盘」，或点击「📂 手动选目录」选择输出路径。</div>`;
      } else {
        listEl.innerHTML = state.usbDrives
          .map((d) => {
            const sel = state.selectedUsbPath === d.path;
            return `
              <div class="usb-drive-item ${sel ? 'selected' : ''} ${d.xdj_compatible ? '' : 'incompatible'}" data-usb-path="${escapeHtml(d.path)}">
                <div>
                  <div style="font-weight:700;font-size:13px;">💾 ${escapeHtml(d.name)} <span style="font-size:11px;color:#94a3b8;">(${escapeHtml(d.path)})</span></div>
                  <div style="font-size:11px;color:${d.xdj_compatible ? '#6ee7b7' : '#fda4af'};margin-top:2px;">
                    ${escapeHtml(d.filesystem)} · 剩余 ${d.free_gb} GB / 共 ${d.total_gb} GB ${d.xdj_compatible ? '· XDJ-RX3 兼容 ✅' : `· ${escapeHtml(d.warning)}`}
                  </div>
                </div>
                <span class="chip-btn ${sel ? 'active' : ''}">${sel ? '已选择' : '选择'}</span>
              </div>
            `;
          })
          .join('');
        listEl.querySelectorAll('.usb-drive-item').forEach((row) => {
          row.addEventListener('click', () => {
            state.selectedUsbPath = row.getAttribute('data-usb-path');
            if (pathInput) pathInput.value = state.selectedUsbPath;
            refreshUsbModal();
          });
        });
      }
    }

    const plBox = document.getElementById('usb-playlist-checks');
    if (plBox) {
      plBox.innerHTML = state.playlists
        .map(
          (p) => `
          <label class="usb-pl-chip">
            <input type="checkbox" value="${escapeHtml(p.id)}" ${p.id === state.activePlaylistId || state.activePlaylistId === 'all' ? 'checked' : ''} />
            <span>${escapeHtml(p.name)} (${p.track_count || 0})</span>
          </label>
        `
        )
        .join('');
    }
  }

  // Wire all top-level UI events
  document.getElementById('btn-lang')?.addEventListener('click', () => {
    state.lang = state.lang === 'zh' ? 'en' : 'zh';
    localStorage.setItem('djusb_lang', state.lang);
    applyLang();
    renderPlaylists();
  });

  document.getElementById('btn-quit')?.addEventListener('click', async () => {
    if (!confirm('确认关闭 DJ USB Studio 并停止后台本地服务？')) return;
    try {
      await api('/api/shutdown', { method: 'POST' });
    } catch {}
    document.body.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100vh;color:#94a3b8;font-size:16px;">DJ USB Studio 已安全退出，你可以关闭此窗口。</div>';
    setTimeout(() => window.close(), 300);
  });

  document.getElementById('btn-scan-folder')?.addEventListener('click', async () => {
    const pick = await api('/api/pick-folder');
    if (!pick.ok || !pick.path) return;
    showToast(`正在扫描 ${pick.path} 并自动配对曲目…`);
    try {
      const targetPl = state.activePlaylistId === 'all' ? 'default' : state.activePlaylistId;
      const res = await api('/api/import/folder', {
        method: 'POST',
        body: JSON.stringify({ folder_path: pick.path, playlist_id: targetPl, mode: 'match_and_import' })
      });
      await refreshState();
      showToast(`✅ 扫描 ${res.scanned_files} 个音频：配对在线曲 ${res.matched_online} 首，新导入 ${res.imported_new} 首`);
      // Auto-analyze newly imported tracks
      const jobRes = await api('/api/analyze', {
        method: 'POST',
        body: JSON.stringify({ playlist_id: targetPl, force: false })
      });
      if (jobRes.total > 0) {
        pollJob(jobRes.job_id, () => refreshState());
      }
    } catch (e) {
      showToast(`扫描失败：${e.message}`);
    }
  });

  document.getElementById('btn-analyze-all')?.addEventListener('click', async () => {
    const jobRes = await api('/api/analyze', {
      method: 'POST',
      body: JSON.stringify({ playlist_id: state.activePlaylistId, force: false })
    });
    if (jobRes.total === 0) {
      showToast('当前歌单中所有本地音频都已完成整曲分析 ✅');
      return;
    }
    pollJob(jobRes.job_id, () => {
      refreshState();
      showToast('✅ 整曲 BPM / 调性 / 三频波形 / Hot Cue 分析完成！');
    });
  });

  document.getElementById('btn-new-playlist')?.addEventListener('click', async () => {
    const name = prompt('输入新排歌歌单名称（例如：Friday Peak Set）：');
    if (!name || !name.trim()) return;
    const res = await api('/api/playlists', {
      method: 'POST',
      body: JSON.stringify({ name: name.trim() })
    });
    state.activePlaylistId = res.playlist.id;
    localStorage.setItem('djusb_pl', state.activePlaylistId);
    refreshState();
  });

  document.getElementById('btn-clear-wheel')?.addEventListener('click', () => {
    state.wheelKey = null;
    renderCamelotWheel();
    renderTrackGrid();
  });

  document.querySelectorAll('#filter-group .seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.filterMode = btn.getAttribute('data-filter');
      document.querySelectorAll('#filter-group .seg-btn').forEach((b) => b.classList.toggle('active', b === btn));
      renderTrackGrid();
    });
  });

  document.querySelectorAll('#col-switcher .seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => applyCols(Number(btn.getAttribute('data-cols'))));
  });

  document.getElementById('btn-enrich-all')?.addEventListener('click', async () => {
    try {
      const jobRes = await api('/api/enrich', {
        method: 'POST',
        body: JSON.stringify({ playlist_id: state.activePlaylistId, force: false })
      });
      if (!jobRes.total) {
        showToast('当前歌单中所有曲目封面与专辑信息都已完整');
        return;
      }
      pollJob(jobRes.job_id, (job) => {
        refreshState();
        showToast(job.message || '封面与信息补全完成！', 3400);
      });
    } catch (e) {
      showToast(`批量补全失败：${e.message}`);
    }
  });

  document.getElementById('btn-stems-batch')?.addEventListener('click', () => {
    runDemucsStemJob({ playlistId: state.activePlaylistId, force: false });
  });

  // Plan C+: Multi-Provider AI Music Director Modal (Ollama / Codex / Antigravity / CLI / OpenAI API / Gemini API)
  let activeAiProviderTab = 'ollama';

  function getSelectedAiModelForProvider(prov) {
    if (prov === 'ollama') return document.getElementById('ai-model-select')?.value || state.aiDirector?.providers?.ollama?.default_model || '';
    if (prov === 'codex') return document.getElementById('ai-codex-model')?.value?.trim() || state.aiDirector?.config?.codex_model || '';
    if (prov === 'antigravity') return document.getElementById('ai-agy-model')?.value?.trim() || state.aiDirector?.config?.antigravity_model || '';
    if (prov === 'gemini_cli') return document.getElementById('ai-cli-model')?.value?.trim() || state.aiDirector?.config?.cli_model || '';
    if (prov === 'openai_api') return document.getElementById('ai-oai-model')?.value?.trim() || state.aiDirector?.config?.openai_model || 'gpt-4o-mini';
    if (prov === 'gemini_api') return document.getElementById('ai-gem-model')?.value?.trim() || state.aiDirector?.config?.gemini_model || 'gemini-2.5-flash';
    return '';
  }

  function collectAiConfigFromForm() {
    return {
      provider: activeAiProviderTab,
      ollama_url: document.getElementById('ai-ollama-url')?.value?.trim() || 'http://127.0.0.1:11434',
      ollama_model: document.getElementById('ai-model-select')?.value || '',
      codex_model: document.getElementById('ai-codex-model')?.value?.trim() || '',
      codex_bin: document.getElementById('ai-codex-bin')?.value?.trim() || '',
      antigravity_model: document.getElementById('ai-agy-model')?.value?.trim() || '',
      antigravity_bin: document.getElementById('ai-agy-bin')?.value?.trim() || '',
      cli_tool: document.getElementById('ai-cli-tool')?.value || 'auto',
      cli_model: document.getElementById('ai-cli-model')?.value?.trim() || '',
      cli_bin: document.getElementById('ai-cli-bin')?.value?.trim() || '',
      openai_base_url: document.getElementById('ai-oai-url')?.value?.trim() || 'https://api.openai.com/v1',
      openai_api_key: document.getElementById('ai-oai-key')?.value?.trim() || '',
      openai_model: document.getElementById('ai-oai-model')?.value?.trim() || 'gpt-4o-mini',
      gemini_api_key: document.getElementById('ai-gem-key')?.value?.trim() || '',
      gemini_model: document.getElementById('ai-gem-model')?.value?.trim() || 'gemini-2.5-flash'
    };
  }

  function populateAiFormFromState() {
    const st = state.aiDirector || {};
    const cfg = st.config || {};
    const setVal = (id, v) => { const el = document.getElementById(id); if (el && v !== undefined && v !== null) el.value = String(v); };

    setVal('ai-ollama-url', cfg.ollama_url || st.base_url || 'http://127.0.0.1:11434');
    setVal('ai-codex-model', cfg.codex_model || '');
    setVal('ai-codex-bin', cfg.codex_bin || '');
    setVal('ai-agy-model', cfg.antigravity_model || '');
    setVal('ai-agy-bin', cfg.antigravity_bin || '');
    setVal('ai-cli-tool', cfg.cli_tool || 'auto');
    setVal('ai-cli-model', cfg.cli_model || '');
    setVal('ai-cli-bin', cfg.cli_bin || '');
    setVal('ai-oai-url', cfg.openai_base_url || 'https://api.openai.com/v1');
    setVal('ai-oai-model', cfg.openai_model || 'gpt-4o-mini');
    setVal('ai-gem-model', cfg.gemini_model || 'gemini-2.5-flash');

    const oaiKeyEl = document.getElementById('ai-oai-key');
    if (oaiKeyEl) {
      oaiKeyEl.value = '';
      oaiKeyEl.placeholder = cfg.has_openai_key ? `已保存 (${cfg.openai_key_masked})，留空保持不变` : 'sk-...（仅保存在本机数据库）';
    }
    const gemKeyEl = document.getElementById('ai-gem-key');
    if (gemKeyEl) {
      gemKeyEl.value = '';
      gemKeyEl.placeholder = cfg.has_gemini_key ? `已保存 (${cfg.gemini_key_masked})，留空保持不变` : 'AIza...（仅保存在本机数据库）';
    }

    const sel = document.getElementById('ai-model-select');
    if (sel) {
      const models = Array.isArray(st.models) ? st.models : (st.providers?.ollama?.models || []);
      if (models.length) {
        const want = cfg.ollama_model || st.providers?.ollama?.default_model || models[0];
        sel.innerHTML = models.map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`).join('');
        sel.value = models.includes(want) ? want : models[0];
        sel.disabled = false;
      } else {
        sel.innerHTML = `<option value="">未检测到 Ollama 模型</option>`;
        sel.disabled = true;
      }
    }
  }

  function syncAiDirectorModalHeader() {
    const st = state.aiDirector || {};
    const provs = st.providers || {};
    const pInfo = provs[activeAiProviderTab] || { available: Boolean(st.available), name: activeAiProviderTab, detail: st.reason || '' };

    document.querySelectorAll('#ai-provider-tabs .ai-prov-tab').forEach((tab) => {
      const pid = tab.getAttribute('data-ai-provider');
      tab.classList.toggle('active', pid === activeAiProviderTab);
      tab.classList.toggle('ready', Boolean(provs[pid]?.available));
    });

    document.querySelectorAll('#ai-config-panel [data-cfg-pane]').forEach((pane) => {
      const pid = pane.getAttribute('data-cfg-pane');
      pane.style.display = pid === activeAiProviderTab ? 'flex' : 'none';
    });

    const pill = document.getElementById('ai-status-pill');
    if (pill) {
      pill.classList.toggle('online', Boolean(pInfo.available));
      pill.classList.toggle('offline', !pInfo.available);
      pill.textContent = pInfo.available
        ? `🟢 ${pInfo.name} 就绪 · ${pInfo.detail}`
        : `🟠 ${pInfo.name} · ${pInfo.detail || '请先完成配置并保存'}`;
    }
  }

  async function saveCurrentAiConfig({ silent = false } = {}) {
    const payload = collectAiConfigFromForm();
    const st = await api('/api/ai/config', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
    state.aiDirector = st;
    populateAiFormFromState();
    syncAiDirectorModalHeader();
    if (!silent) showToast(`✅ 已保存 AI 引擎配置：${st.active_provider_name || activeAiProviderTab}`);
    return st;
  }

  async function openAiDirectorModal() {
    const modal = document.getElementById('modal-ai-director');
    if (!modal) return;
    modal.classList.add('visible');
    try {
      const st = await api('/api/ai/status');
      state.aiDirector = st;
      activeAiProviderTab = st.active_provider || 'ollama';
    } catch {}
    populateAiFormFromState();
    syncAiDirectorModalHeader();
  }

  document.getElementById('btn-ai-director')?.addEventListener('click', openAiDirectorModal);

  document.querySelectorAll('#ai-provider-tabs .ai-prov-tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      activeAiProviderTab = tab.getAttribute('data-ai-provider') || 'ollama';
      syncAiDirectorModalHeader();
    });
  });

  document.querySelectorAll('#ai-openai-presets [data-oai-url]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const u = btn.getAttribute('data-oai-url') || '';
      const m = btn.getAttribute('data-oai-model') || '';
      const uEl = document.getElementById('ai-oai-url');
      const mEl = document.getElementById('ai-oai-model');
      if (uEl) uEl.value = u;
      if (mEl) mEl.value = m;
      showToast(`已填入 ${btn.textContent} 预设（填写 API Key 后点保存即可）`);
    });
  });

  document.getElementById('btn-ai-save-cfg')?.addEventListener('click', async () => {
    try {
      await saveCurrentAiConfig({ silent: false });
    } catch (err) {
      showToast(`保存配置失败：${err.message}`);
    }
  });

  document.getElementById('btn-ai-test-conn')?.addEventListener('click', async () => {
    const btn = document.getElementById('btn-ai-test-conn');
    const pill = document.getElementById('ai-status-pill');
    const orig = btn?.textContent || '';
    if (btn) { btn.disabled = true; btn.textContent = '⏳ 测试中…'; }
    try {
      await saveCurrentAiConfig({ silent: true });
      const res = await api('/api/ai/test', {
        method: 'POST',
        body: JSON.stringify({
          provider: activeAiProviderTab,
          model: getSelectedAiModelForProvider(activeAiProviderTab)
        })
      });
      if (pill) {
        pill.classList.add('online');
        pill.classList.remove('offline');
        pill.textContent = `🟢 连接成功：${res.model} (${res.elapsed_sec}s) · ${res.greeting}`;
      }
      showToast(`✅ ${res.model} 连接测试成功 (${res.elapsed_sec}s)！`, 3400);
    } catch (err) {
      if (pill) {
        pill.classList.remove('online');
        pill.classList.add('offline');
        pill.textContent = `🟠 连接失败：${err.message}`;
      }
      showToast(`连接测试失败：${err.message}`, 4200);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = orig; }
    }
  });

  document.querySelectorAll('#ai-preset-row [data-ai-preset]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const inp = document.getElementById('ai-brief-input');
      if (inp) inp.value = btn.getAttribute('data-ai-preset') || '';
    });
  });

  document.getElementById('btn-ai-run')?.addEventListener('click', async () => {
    const runBtn = document.getElementById('btn-ai-run');
    const resBox = document.getElementById('ai-result-box');
    const applyBtn = document.getElementById('btn-ai-apply-order');
    const brief = document.getElementById('ai-brief-input')?.value?.trim() || '';

    if (runBtn) { runBtn.disabled = true; runBtn.textContent = '🧠 正在编排…'; }
    if (applyBtn) applyBtn.style.display = 'none';
    try {
      // Persist any newly selected provider / model / API key automatically before running!
      const st = await saveCurrentAiConfig({ silent: true });
      const provName = st.providers?.[activeAiProviderTab]?.name || activeAiProviderTab;
      const model = getSelectedAiModelForProvider(activeAiProviderTab);
      if (resBox) {
        resBox.innerHTML = `<div class="ai-empty-hint">⏳ 正在通过 <strong>${escapeHtml(provName)}${model ? ` (${escapeHtml(model)})` : ''}</strong> 综合分析当前歌单的 BPM、Camelot 调性、5D 音色指纹、人声热区与 Demucs 分轨状态，构思演出叙事与逐首衔接方案…</div>`;
      }

      const res = await api('/api/ai/curate', {
        method: 'POST',
        body: JSON.stringify({
          playlist_id: state.activePlaylistId,
          brief,
          provider: activeAiProviderTab,
          model,
          target_bpm: state.targetBpmLocked && state.targetBpm >= 50 ? state.targetBpm : null,
          tolerance_pct: state.targetBpmTolerance || 8
        })
      });
      state.aiCurateResult = res;

      const chaptersHtml = (res.chapters || []).length
        ? `<div class="ai-chapters-row">${res.chapters.map((c) => `<span class="ai-chapter-pill"><strong>${escapeHtml(c.name)}</strong> (#${c.start_index}–${c.end_index}) · ${escapeHtml(c.vibe)}</span>`).join('')}</div>`
        : '';

      const orderMap = new Map((res.ordered_preview || []).map((p) => [p.id, p]));
      const transHtml = (res.transitions || [])
        .map((tr) => {
          const pA = orderMap.get(tr.from_id);
          const pB = orderMap.get(tr.to_id);
          const stemBadge = tr.stem_tip === 'mute_a_vocal'
            ? `<span class="pill stem-ready-pill">建议 A 去人声</span>`
            : tr.stem_tip === 'mute_b_vocal'
            ? `<span class="pill stem-ready-pill">建议 B 去人声</span>`
            : '';
          return `
            <div class="ai-trans-row">
              <div class="ai-trans-top">
                <span class="ai-trans-pair">#${tr.index} ${escapeHtml(tr.from_label)} (${pA?.bpm || '--'}/${escapeHtml(pA?.camelot || '--')}) → #${tr.index + 1} ${escapeHtml(tr.to_label)} (${pB?.bpm || '--'}/${escapeHtml(pB?.camelot || '--')})</span>
                <div style="display:flex;align-items:center;gap:6px;">
                  <span class="pill style-pill">${escapeHtml(tr.technique_name)}</span>
                  ${stemBadge}
                  <button class="chip-btn" type="button" data-ai-audition-a="${escapeHtml(tr.from_id)}" data-ai-audition-b="${escapeHtml(tr.to_id)}" data-ai-tech="${escapeHtml(tr.technique_id)}">▶ 听衔接</button>
                </div>
              </div>
              <div class="ai-trans-note">${escapeHtml(tr.commentary_zh)}</div>
            </div>
          `;
        })
        .join('');

      if (resBox) {
        resBox.innerHTML = `
          <div class="ai-result-hero">
            <div class="ai-result-title">🎧 ${escapeHtml(res.set_title)} <span style="font-size:11px;font-weight:500;color:var(--label-2);">(${escapeHtml(res.model)} · ${res.elapsed_sec}s)</span></div>
            <div class="ai-result-summary">${escapeHtml(res.narrative_summary)}</div>
          </div>
          ${chaptersHtml}
          <div class="ai-trans-list">${transHtml}</div>
        `;
        resBox.querySelectorAll('[data-ai-audition-a]').forEach((b) => {
          b.addEventListener('click', async () => {
            const trA = state.tracks.find((x) => x.id === b.getAttribute('data-ai-audition-a'));
            const trB = state.tracks.find((x) => x.id === b.getAttribute('data-ai-audition-b'));
            const tech = b.getAttribute('data-ai-tech') || 'auto';
            if (!trA || !trB) return;
            document.getElementById('modal-ai-director')?.classList.remove('visible');
            state.selectedTechnique = tech;
            try {
              await mixer.auditionPairTransition(trA, trB, { technique: tech });
            } catch (e) {
              showToast(`试听失败：${e.message}`);
            }
          });
        });
      }
      if (applyBtn && state.activePlaylistId !== 'all') {
        applyBtn.style.display = 'inline-flex';
      }
    } catch (err) {
      if (resBox) {
        resBox.innerHTML = `<div class="ai-empty-hint" style="color:#fda4af;">AI 编排失败：${escapeHtml(err.message)}</div>`;
      }
    } finally {
      if (runBtn) { runBtn.disabled = false; runBtn.textContent = '✨ 开始 AI 编排'; }
    }
  });

  document.getElementById('btn-ai-apply-order')?.addEventListener('click', async () => {
    const res = state.aiCurateResult;
    if (!res || !Array.isArray(res.ordered_track_ids) || !res.ordered_track_ids.length) return;
    if (state.activePlaylistId === 'all') {
      showToast('请先在左侧选择一个具体歌单再应用顺序');
      return;
    }
    const btn = document.getElementById('btn-ai-apply-order');
    if (btn) { btn.disabled = true; btn.textContent = '⏳ 正在应用顺序…'; }
    try {
      await api(`/api/playlists/${encodeURIComponent(state.activePlaylistId)}/reorder`, {
        method: 'POST',
        body: JSON.stringify({ track_ids: res.ordered_track_ids })
      });
      const writeCues = Boolean(document.getElementById('ai-apply-write-cues')?.checked ?? true);
      if (writeCues) {
        await api('/api/setlist/optimize', {
          method: 'POST',
          body: JSON.stringify({
            playlist_id: state.activePlaylistId,
            reorder: false,
            fix_octave_bpm: false,
            remove_duplicates: false,
            write_all_cues: true,
            target_bpm: state.targetBpmLocked && state.targetBpm >= 50 ? state.targetBpm : null,
            tolerance_pct: state.targetBpmTolerance || 8
          })
        });
      }
      document.getElementById('modal-ai-director')?.classList.remove('visible');
      await refreshState();
      showToast(`🧠 已应用 AI 音乐总监方案「${res.set_title}」${writeCues ? '并写入全单 Hot Cue！' : '！'}`, 4200);
    } catch (err) {
      showToast(`应用失败：${err.message}`);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '✨ 应用此 AI 排歌方案到当前歌单'; }
    }
  });

  function syncTargetBpmUi() {
    const grp = document.getElementById('target-bpm-group');
    const btn = document.getElementById('btn-target-bpm-toggle');
    const inp = document.getElementById('target-bpm-input');
    const tolEl = document.getElementById('target-bpm-tol');
    if (grp) grp.classList.toggle('locked', Boolean(state.targetBpmLocked));
    if (btn) btn.textContent = state.targetBpmLocked ? '🔒 定速' : '🔓 自由速';
    if (inp) {
      inp.disabled = !state.targetBpmLocked;
      if (state.targetBpm >= 50) inp.value = Number(state.targetBpm).toFixed(1);
    }
    if (tolEl) tolEl.value = String(state.targetBpmTolerance || 8);
  }

  function setTargetBpmLock(locked, bpmOverride = null, userPinned = false) {
    state.targetBpmLocked = Boolean(locked);
    state.targetBpmUserPinned = Boolean(locked && userPinned);
    if (state.targetBpmLocked) {
      if (bpmOverride && Number(bpmOverride) >= 50) {
        state.targetBpm = Number(Number(bpmOverride).toFixed(1));
      } else if (!state.targetBpm || state.targetBpm < 50) {
        state.targetBpm = computeOptimalTargetBpmLocal(state.tracks, state.targetBpmTolerance);
      }
    }
    syncTargetBpmUi();
    mixer.applyTargetBpmToLoadedDecks(state.targetBpmLocked ? state.targetBpm : null);
    renderTrackGrid();
  }

  document.getElementById('btn-target-bpm-toggle')?.addEventListener('click', () => {
    const nextLocked = !state.targetBpmLocked;
    const autoBpm = nextLocked ? computeOptimalTargetBpmLocal(state.tracks, state.targetBpmTolerance) : null;
    setTargetBpmLock(nextLocked, autoBpm, false);
    if (nextLocked) {
      showToast(`🔒 已锁定全场主速度 ${state.targetBpm.toFixed(1)} BPM（±${state.targetBpmTolerance}%）：容差内全曲恒速同拍，个别超速曲自动局部变速过桥！`, 4000);
    } else {
      showToast('🔓 已切回自由逐曲对速模式（每首播完回各自原速）');
    }
  });

  document.getElementById('btn-target-bpm-auto')?.addEventListener('click', () => {
    const autoBpm = computeOptimalTargetBpmLocal(state.tracks, state.targetBpmTolerance);
    setTargetBpmLock(true, autoBpm, false);
    showToast(`🎯 已按当前歌单自动重算最佳定速：${autoBpm.toFixed(1)} BPM`);
  });

  document.getElementById('target-bpm-input')?.addEventListener('change', (e) => {
    const v = Number(e.target.value || 0);
    if (v >= 60 && v <= 195) {
      setTargetBpmLock(true, v, true);
      showToast(`🔒 全场定速已手动锁定为 ${state.targetBpm.toFixed(1)} BPM`);
    }
  });

  document.getElementById('target-bpm-tol')?.addEventListener('change', (e) => {
    state.targetBpmTolerance = Number(e.target.value || 8);
    if (state.targetBpmLocked && !state.targetBpmUserPinned) {
      state.targetBpm = computeOptimalTargetBpmLocal(state.tracks, state.targetBpmTolerance);
      syncTargetBpmUi();
      mixer.applyTargetBpmToLoadedDecks(state.targetBpm);
    }
    renderTrackGrid();
  });

  document.getElementById('btn-harmony-audit')?.addEventListener('click', () => openHarmonyAuditModal());
  document.getElementById('doctor-curve-select')?.addEventListener('change', (e) => {
    openHarmonyAuditModal(e.target.value);
  });
  document.getElementById('btn-doctor-apply-all')?.addEventListener('click', async () => {
    if (state.activePlaylistId === 'all') {
      showToast('请先在左侧选择一个具体歌单再执行一键完善');
      return;
    }
    const btn = document.getElementById('btn-doctor-apply-all');
    const orig = btn?.textContent || '';
    if (btn) { btn.disabled = true; btn.textContent = '⏳ 正在优化整张歌单并写入 Hot Cue…'; }
    try {
      const selCurve = document.getElementById('doctor-curve-select')?.value || 'auto';
      const res = await api('/api/setlist/optimize', {
        method: 'POST',
        body: JSON.stringify({
          playlist_id: state.activePlaylistId,
          curve: selCurve,
          target_bpm: state.targetBpmLocked && state.targetBpm >= 50 ? state.targetBpm : null,
          tolerance_pct: state.targetBpmTolerance || 8,
          reorder: Boolean(document.getElementById('doc-opt-reorder')?.checked ?? true),
          write_all_cues: Boolean(document.getElementById('doc-opt-cues')?.checked ?? true),
          fix_octave_bpm: Boolean(document.getElementById('doc-opt-octave')?.checked ?? true),
          remove_duplicates: Boolean(document.getElementById('doc-opt-dedup')?.checked ?? true)
        })
      });
      if (res.chosen_curve === 'constant_bpm' && res.locked_target_bpm) {
        setTargetBpmLock(true, res.locked_target_bpm);
      }
      await refreshState();
      await openHarmonyAuditModal(res.chosen_curve || 'auto');
      const acts = (res.actions_taken || []).join(' · ') || '已更新';
      showToast(`🎉 歌单完善完成（${res.before_score} → ${res.after_score} 分）：${acts}`, 4800);
    } catch (err) {
      showToast(`一键完善失败：${err.message}`);
    } finally {
      if (btn) { btn.disabled = false; if (orig) btn.textContent = orig; }
    }
  });
  document.getElementById('btn-doctor-enrich-covers')?.addEventListener('click', async () => {
    document.getElementById('modal-harmony-audit')?.classList.remove('visible');
    document.getElementById('btn-enrich-all')?.click();
  });
  document.getElementById('btn-export-cuesheet')?.addEventListener('click', exportPrintableCueSheet);
  document.getElementById('btn-shortcuts-help')?.addEventListener('click', () => {
    showToast('⌨ 快捷键：Space 播停A · Shift+Space 播停B · 1–4 A Cue · 7–0 B Cue · B 瞬切低音 · ←/→ 横推 · C 居中 · M 预听衔接', 5200);
  });

  document.getElementById('btn-smart-sequence')?.addEventListener('click', async () => {
    if (state.activePlaylistId === 'all') {
      showToast('请先在左侧选择一个具体歌单再执行智能排歌');
      return;
    }
    const presetSel = document.getElementById('smart-preset-select');
    const preset = presetSel?.value || 'warmup';
    const presetLabel = presetSel?.options?.[presetSel.selectedIndex]?.text || preset;
    if (preset === 'constant_bpm' && !state.targetBpmLocked) {
      setTargetBpmLock(true, computeOptimalTargetBpmLocal(state.tracks, state.targetBpmTolerance));
    }
    const ordered = smartSequenceTracks(state.tracks, preset);
    await api(`/api/playlists/${encodeURIComponent(state.activePlaylistId)}/reorder`, {
      method: 'POST',
      body: JSON.stringify({ track_ids: ordered.map((x) => x.id) })
    });
    await refreshState();
    const extra = preset === 'constant_bpm' ? `（已锁主速度 ${state.targetBpm.toFixed(1)} BPM）` : '';
    showToast(`✨ 已按「${presetLabel}」演出曲线智能重排并保存${extra}！`);
  });

  document.getElementById('btn-automix-set')?.addEventListener('click', () => {
    if (mixer.setAutoMixQueue) {
      mixer.stopAutoMix();
      showToast('已停止整单连播混音');
    } else {
      const ok = mixer.startSetAutoMix(getVisibleTracks());
      if (ok) {
        const msg = state.targetBpmLocked && state.targetBpm >= 50
          ? `🎧 开始整单恒速连播（全场锁死 ${state.targetBpm.toFixed(1)} BPM，超速曲目自动局部变速过桥）！`
          : '🎧 开始按当前排歌顺序智能风格连播混音！';
        showToast(msg, 3800);
      } else {
        showToast('当前歌单需要至少 2 首已匹配本地音频');
      }
    }
  });

  // Real-DJ Mix Coach Library Toggle & Controls (synchronized across Topbar, Mixer Center & Drawer)
  function setCoachDrawerOpen(open) {
    const strip = document.getElementById('mix-coach-strip');
    if (!strip) return;
    const isOpen = Boolean(open);
    strip.classList.toggle('visible', isOpen);
    const topBtn = document.getElementById('btn-topbar-coach-toggle');
    const topLbl = document.getElementById('topbar-coach-toggle-label');
    const mixBtn = document.getElementById('btn-open-coach-library');
    if (topBtn) topBtn.classList.toggle('open', isOpen);
    if (topLbl) topLbl.textContent = isOpen ? '收起技法 ▴' : '26种技法 ▾';
    if (mixBtn) mixBtn.classList.toggle('active', isOpen);
    if (isOpen) {
      const targetStyle = state.currentMixPlan?.effective_style || mixer.decks.b.track?.edm_style || mixer.decks.a.track?.edm_style || 'house';
      renderStyleTechniquePicker(targetStyle, state.currentMixPlan?.active_technique || state.selectedTechnique, state.currentMixPlan?.recommended_technique || null);
    }
  }

  function toggleCoachDrawer() {
    const strip = document.getElementById('mix-coach-strip');
    if (!strip) return;
    setCoachDrawerOpen(!strip.classList.contains('visible'));
  }

  document.getElementById('btn-topbar-coach-toggle')?.addEventListener('click', toggleCoachDrawer);
  document.getElementById('btn-open-coach-library')?.addEventListener('click', toggleCoachDrawer);

  document.getElementById('btn-coach-replay')?.addEventListener('click', async () => {
    if (!mixer.decks.a.track || !mixer.decks.b.track) {
      showToast('请先载入 Deck A 和 Deck B，或点击曲目卡片的「🎧 听衔接」');
      return;
    }
    const techVal = state.currentMixPlan?.active_technique || state.selectedTechnique || 'auto';
    try {
      await mixer.auditionPairTransition(mixer.decks.a.track, mixer.decks.b.track, { technique: techVal });
    } catch (err) {
      showToast(`重演失败：${err.message}`);
    }
  });

  document.getElementById('btn-coach-stop')?.addEventListener('click', () => {
    mixer.stopAutoMix();
    mixer.decks.a.audio.pause();
    mixer.decks.b.audio.pause();
    showToast('已停止当前混音演示');
  });

  document.getElementById('btn-coach-close')?.addEventListener('click', () => {
    setCoachDrawerOpen(false);
  });

  document.getElementById('btn-coach-apply-cues')?.addEventListener('click', async () => {
    const plan = state.currentMixPlan;
    if (!plan || !plan.suggested_cues) return;
    try {
      const res = await api('/api/mix/apply-cues', {
        method: 'POST',
        body: JSON.stringify({
          track_a_id: plan.deck_a.track_id,
          track_b_id: plan.deck_b.track_id,
          track_a_out: plan.suggested_cues.track_a_out,
          track_b_in: plan.suggested_cues.track_b_in
        })
      });
      if (res.track_a && mixer.decks.a.track?.id === res.track_a.id) {
        mixer.decks.a.track.cues = res.track_a.cues;
        mixer._renderDeckCues('a');
      }
      if (res.track_b && mixer.decks.b.track?.id === res.track_b.id) {
        mixer.decks.b.track.cues = res.track_b.cues;
        mixer._renderDeckCues('b');
      }
      await refreshState();
      showToast('✅ 已将本次混音的 Mix Out (Cue D) & Mix In (Cue A) 写入曲目，导出 XDJ-RX3 U 盘时自动带上！', 3800);
    } catch (err) {
      showToast(`写入 Hot Cue 失败：${err.message}`);
    }
  });

  // Modals
  document.querySelectorAll('[data-close-modal]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetId = btn.getAttribute('data-close-modal');
      document.getElementById(targetId)?.classList.remove('visible');
      if (targetId === 'modal-grid') {
        mixer.setMetronomeEnabled(false);
        const metroCb = document.getElementById('grid-metronome-toggle');
        if (metroCb) metroCb.checked = false;
      }
    });
  });

  document.getElementById('btn-import-modal')?.addEventListener('click', () => {
    document.getElementById('modal-import')?.classList.add('visible');
  });

  document.getElementById('btn-import-csv-file')?.addEventListener('click', () => {
    document.getElementById('import-file-input')?.click();
  });

  document.getElementById('import-file-input')?.addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    document.getElementById('import-textarea').value = text;
  });

  document.getElementById('btn-import-confirm')?.addEventListener('click', async () => {
    const content = document.getElementById('import-textarea')?.value || '';
    const plName = document.getElementById('import-playlist-name')?.value?.trim() || '';
    if (!content.trim()) return;
    try {
      const res = await api('/api/import/text-or-csv', {
        method: 'POST',
        body: JSON.stringify({
          content,
          playlist_id: state.activePlaylistId === 'all' ? 'default' : state.activePlaylistId,
          playlist_name: plName
        })
      });
      document.getElementById('modal-import')?.classList.remove('visible');
      document.getElementById('import-textarea').value = '';
      if (res.playlist_id) state.activePlaylistId = res.playlist_id;
      await refreshState();
      showToast(`✅ 已导入 ${res.imported} 首，其中自动匹配本机音频 ${res.auto_matched} 首！`);
    } catch (e) {
      showToast(`导入失败：${e.message}`);
    }
  });

  document.getElementById('btn-usb-modal')?.addEventListener('click', async () => {
    document.getElementById('usb-result-box').style.display = 'none';
    document.getElementById('modal-usb')?.classList.add('visible');
    await refreshUsbModal();
  });

  document.getElementById('btn-refresh-usb')?.addEventListener('click', refreshUsbModal);

  document.getElementById('btn-pick-usb-dir')?.addEventListener('click', async () => {
    const pick = await api('/api/pick-folder?prompt=选择目标%20XDJ-RX3%20U%20盘或输出文件夹');
    if (pick.ok && pick.path) {
      state.selectedUsbPath = pick.path;
      document.getElementById('usb-custom-path').value = pick.path;
    }
  });

  document.getElementById('btn-start-usb-export')?.addEventListener('click', async () => {
    const usbPath = document.getElementById('usb-custom-path')?.value?.trim();
    if (!usbPath) {
      showToast('请先选择目标 U 盘或导出目录');
      return;
    }
    const checkedIds = [...document.querySelectorAll('#usb-playlist-checks input:checked')].map((el) => el.value);
    if (checkedIds.length === 0) {
      showToast('请至少勾选 1 个要写入的歌单');
      return;
    }

    const startBtn = document.getElementById('btn-start-usb-export');
    const resultBox = document.getElementById('usb-result-box');
    startBtn.disabled = true;
    resultBox.style.display = 'none';

    try {
      const jobRes = await api('/api/usb/export', {
        method: 'POST',
        body: JSON.stringify({ usb_path: usbPath, playlist_ids: checkedIds, clean_pioneer: true })
      });
      pollJob(jobRes.job_id, (job) => {
        startBtn.disabled = false;
        resultBox.style.display = 'block';
        if (job.status === 'done' && job.result) {
          const r = job.result;
          const convHtml = r.converted_files?.length
            ? `<div style="margin-top:6px;color:#bae6fd;">🔄 已自动转码防 E-8305（${r.converted_files.length} 首）：${escapeHtml(r.converted_files.join('；'))}</div>`
            : '';
          const skipHtml = r.skipped_unmatched?.length
            ? `<div style="margin-top:6px;color:#fde68a;">⚠ 已跳过 ${r.skipped_unmatched.length} 首未匹配本地文件的曲目</div>`
            : '';
          resultBox.innerHTML = `
            <strong>🎉 XDJ-RX3 U 盘写入并二进制自检 100% 通过！</strong><br/>
            • 写入曲目：<strong>${r.exported_tracks} 首</strong>（均含三频波形 <code>.2EX</code> + 彩色波形 <code>.EXT</code> + Beatgrid/Cue <code>.DAT</code>）<br/>
            • 写入歌单：<strong>${r.exported_playlists} 个</strong>（<code>export.pdb</code> 共 ${r.pdb_pages} 页）<br/>
            • 同时生成备份：<code>${escapeHtml(r.xml_path)}</code><br/>
            ${convHtml}${skipHtml}
            <div style="margin-top:6px;font-weight:700;">👉 现在可以在系统中安全弹出 U 盘，直接插入 XDJ-RX3 碟机打碟！</div>
          `;
        } else {
          resultBox.style.borderColor = 'rgba(244, 63, 94, 0.6)';
          resultBox.style.background = 'rgba(244, 63, 94, 0.14)';
          resultBox.textContent = job.message || '导出失败';
        }
      });
    } catch (e) {
      startBtn.disabled = false;
      showToast(`启动导出失败：${e.message}`);
    }
  });

  // Re-match all missing tracks against indexed music folders
  async function runRematchMissing() {
    showToast('正在重新扫描已关联本地目录并配对缺歌…');
    try {
      const res = await api('/api/rematch', { method: 'POST' });
      await refreshState();
      if (res.matched > 0) {
        showToast(`✅ 成功补齐匹配 ${res.matched} 首缺歌！（共扫描 ${res.scanned} 个本地音频）`);
        if (res.analyze_job_id) pollJob(res.analyze_job_id, () => refreshState());
      } else {
        showToast(`已重扫 ${res.scanned} 个本地文件，暂未发现新的匹配曲目`);
      }
    } catch (e) {
      showToast(`重配失败：${e.message}`);
    }
  }
  document.getElementById('btn-rematch-missing')?.addEventListener('click', runRematchMissing);
  document.getElementById('btn-rematch-sidebar')?.addEventListener('click', runRematchMissing);

  // Copy missing tracks wishlist (+ source URLs)
  document.getElementById('btn-copy-missing')?.addEventListener('click', async () => {
    const missing = state.tracks.filter((t) => !t.file_path);
    if (!missing.length) return;
    const lines = missing.map((t, i) =>
      `${i + 1}. ${t.artist} - ${t.title}${t.source_url ? `\n   ${t.source_url}` : ''}`
    );
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      showToast(`📋 已复制 ${missing.length} 首缺歌下载清单（含原链接）！`);
    } catch {
      showToast('复制失败，请手动查看缺歌列表');
    }
  });

  // Global OS Drag & Drop anywhere on the window (.djusb.json / .csv / .txt / audio files)
  let dragDepth = 0;
  window.addEventListener('dragenter', (e) => {
    if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
      dragDepth += 1;
      document.getElementById('drop-overlay')?.classList.add('visible');
    }
  });
  window.addEventListener('dragover', (e) => {
    if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
      e.preventDefault();
    }
  });
  window.addEventListener('dragleave', () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) {
      document.getElementById('drop-overlay')?.classList.remove('visible');
    }
  });
  window.addEventListener('drop', async (e) => {
    dragDepth = 0;
    document.getElementById('drop-overlay')?.classList.remove('visible');
    const files = Array.from(e.dataTransfer?.files || []);
    if (!files.length) return;
    e.preventDefault();

    let importedPlaylists = 0;
    let uploadedAudio = 0;
    let boundExisting = 0;
    const targetPl = state.activePlaylistId === 'all' ? 'default' : state.activePlaylistId;

    for (const f of files) {
      if (/\.(xml|json|csv|txt|m3u|m3u8)$/i.test(f.name)) {
        try {
          const text = await f.text();
          const res = await api('/api/import/text-or-csv', {
            method: 'POST',
            body: JSON.stringify({ content: text, playlist_id: targetPl })
          });
          if (res.playlist_id) state.activePlaylistId = res.playlist_id;
          importedPlaylists += res.imported || 0;
          if (res.analyze_job_id) pollJob(res.analyze_job_id, () => refreshState());
        } catch (err) {
          showToast(`导入 ${f.name} 失败：${err.message}`);
        }
      } else if (/\.(wav|aiff|aif|flac|mp3|m4a|aac|ogg|opus|wma)$/i.test(f.name)) {
        try {
          const fd = new FormData();
          fd.append('file', f);
          const resp = await fetch(`/api/playlists/${encodeURIComponent(targetPl)}/upload-audio`, { method: 'POST', body: fd });
          const data = await resp.json();
          if (resp.ok) {
            uploadedAudio += 1;
            if (data.bound_existing) boundExisting += 1;
          }
        } catch (err) {
          showToast(`导入音频 ${f.name} 失败：${err.message}`);
        }
      }
    }

    await refreshState();
    const msgs = [];
    if (importedPlaylists > 0) msgs.push(`导入歌单曲目 ${importedPlaylists} 首`);
    if (uploadedAudio > 0) msgs.push(`拖入本地音频 ${uploadedAudio} 首${boundExisting ? `（自动补齐缺歌 ${boundExisting} 首）` : ''}`);
    if (msgs.length) showToast(`✅ ${msgs.join(' · ')}`, 3600);
  });

  // Live Chrome Extension Sync Poller (auto-refresh when Quick Music Preview pushes a crate!)
  async function startExtensionSyncPoller() {
    try {
      const initSync = await api('/api/sync-status');
      state.lastSyncRevision = initSync.revision || 0;
    } catch {}
    setInterval(async () => {
      try {
        const res = await api('/api/sync-status');
        if (typeof res.revision === 'number' && res.revision > state.lastSyncRevision) {
          state.lastSyncRevision = res.revision;
          const ev = res.last_event || {};
          if (ev.playlist_id) {
            state.activePlaylistId = ev.playlist_id;
            localStorage.setItem('djusb_pl', state.activePlaylistId);
          }
          await refreshState();
          showToast(
            `📥 收到 Chrome 插件推送的歌单「${ev.playlist_name || '新歌单'}」：共 ${ev.imported || 0} 首（已自动配对本机 ${ev.auto_matched || 0} 首）！`,
            4500
          );
          if (ev.analyze_job_id) {
            pollJob(ev.analyze_job_id, () => refreshState());
          }
        }
      } catch {}
    }, 2500);
  }

  // ==========================================
  // Full-Track Key Transposer Modal
  // ==========================================
  function getTransposeModalContext() {
    const tr = state.tracks.find((x) => x.id === state.transposeTrackId);
    if (!tr) return null;
    const origCam = tr.original_camelot || tr.camelot || '';
    const origKey = tr.original_musical_key || tr.musical_key || CAMELOT_KEY_NAMES[origCam] || '';
    const origBpm = Number(tr.original_bpm || tr.bpm || 0);
    return { tr, origCam, origKey, origBpm };
  }

  function updateTransposePreview() {
    const info = getTransposeModalContext();
    if (!info) return;
    const semi = Number(document.getElementById('tp-semi-slider')?.value || 0);
    const mode = document.getElementById('tp-mode-varispeed')?.checked ? 'varispeed' : 'preserve_tempo';
    const targetCam = shiftCamelotLocal(info.origCam, semi);
    const targetKey = CAMELOT_KEY_NAMES[targetCam] || '';
    const targetBpm = info.origBpm
      ? (mode === 'varispeed' ? info.origBpm * Math.pow(2, semi / 12) : info.origBpm)
      : 0;

    const origEl = document.getElementById('tp-orig-readout');
    const tgtEl = document.getElementById('tp-target-readout');
    if (origEl) {
      origEl.textContent = `${info.origCam || '--'}${info.origKey ? ` (${info.origKey})` : ''} · ${info.origBpm ? info.origBpm.toFixed(1) : '--'} BPM`;
    }
    if (tgtEl) {
      const semiLabel = semi === 0 ? '原调' : `${semi > 0 ? `+${semi}` : semi} 半音`;
      tgtEl.textContent = `${targetCam || '--'}${targetKey ? ` (${targetKey})` : ''} · ${targetBpm ? targetBpm.toFixed(1) : '--'} BPM [${semiLabel}]`;
    }
    const sel = document.getElementById('tp-camelot-select');
    if (sel && String(sel.value) !== String(semi)) {
      sel.value = String(semi);
    }
  }

  function openTransposeModal(track) {
    state.transposeTrackId = track.id;
    const info = getTransposeModalContext();
    if (!info) return;

    const banner = document.getElementById('tp-track-banner');
    if (banner) banner.textContent = `🎵 ${track.artist} - ${track.title}`;

    // Identify neighboring tracks in current playlist so we can badge harmonically compatible target keys!
    const idx = state.tracks.findIndex((x) => x.id === track.id);
    const neighborKeys = [];
    if (idx > 0 && state.tracks[idx - 1]?.camelot) neighborKeys.push(`上首 ${state.tracks[idx - 1].camelot}`);
    if (idx >= 0 && idx < state.tracks.length - 1 && state.tracks[idx + 1]?.camelot) neighborKeys.push(`下首 ${state.tracks[idx + 1].camelot}`);
    const neighborCodes = [
      idx > 0 ? state.tracks[idx - 1]?.camelot : null,
      idx >= 0 && idx < state.tracks.length - 1 ? state.tracks[idx + 1]?.camelot : null
    ].filter(Boolean);

    const sel = document.getElementById('tp-camelot-select');
    if (sel) {
      const opts = [];
      for (let s = -6; s <= 6; s++) {
        const cam = shiftCamelotLocal(info.origCam, s);
        const kName = CAMELOT_KEY_NAMES[cam] || '';
        const semiTxt = s === 0 ? '原调 (0 st)' : `${s > 0 ? `+${s}` : s} 半音`;
        const matchesNeighbors = cam && neighborCodes.filter((nk) => camelotCompatible(nk, cam));
        const matchTag = matchesNeighbors && matchesNeighbors.length > 0
          ? ` ✨ 匹配相邻曲 (${matchesNeighbors.join('/')})`
          : '';
        opts.push(`<option value="${s}">${cam ? `${cam} (${kName}) — ` : ''}${semiTxt}${matchTag}</option>`);
      }
      sel.innerHTML = opts.join('');
    }

    const curSemi = Number(track.transpose_semitones || 0);
    const curMode = track.transpose_mode === 'varispeed' ? 'varispeed' : 'preserve_tempo';
    const slider = document.getElementById('tp-semi-slider');
    if (slider) slider.value = String(curSemi);
    if (sel) sel.value = String(curSemi);
    document.getElementById('tp-mode-preserve').checked = curMode === 'preserve_tempo';
    document.getElementById('tp-mode-varispeed').checked = curMode === 'varispeed';

    const resetBtn = document.getElementById('tp-reset-orig-btn');
    if (resetBtn) resetBtn.style.display = curSemi !== 0 ? 'inline-flex' : 'none';

    updateTransposePreview();
    document.getElementById('modal-transpose')?.classList.add('visible');
  }

  async function applyTranspose(semitones, mode, autoResequence) {
    const tid = state.transposeTrackId;
    if (!tid) return;
    const applyBtn = document.getElementById('tp-apply-btn');
    const resetBtn = document.getElementById('tp-reset-orig-btn');
    if (applyBtn) { applyBtn.disabled = true; applyBtn.textContent = '⏳ 正在渲染整首改调音频…'; }
    if (resetBtn) resetBtn.disabled = true;

    try {
      const res = await api(`/api/tracks/${encodeURIComponent(tid)}/transpose`, {
        method: 'POST',
        body: JSON.stringify({ semitones, mode })
      });
      document.getElementById('modal-transpose')?.classList.remove('visible');
      await refreshState();

      // Reload into Deck A/B if this track was already loaded on a deck so audio updates immediately!
      const updated = res.track;
      const deckIds = mixer.getActiveDeckTrackIds();
      if (updated && deckIds.a === tid) await mixer.loadTrack('a', updated, { autoPlay: false });
      if (updated && deckIds.b === tid) await mixer.loadTrack('b', updated, { autoPlay: false });

      if (autoResequence && state.activePlaylistId !== 'all' && state.tracks.length > 1) {
        const ordered = smartSequenceTracks(state.tracks);
        await api(`/api/playlists/${encodeURIComponent(state.activePlaylistId)}/reorder`, {
          method: 'POST',
          body: JSON.stringify({ track_ids: ordered.map((x) => x.id) })
        });
        await refreshState();
        showToast(`🎹 改调完成！调性已更新为 ${updated.camelot || '--'}，并已按新调性智能重排歌单！`, 4200);
      } else {
        showToast(
          semitones === 0
            ? `↺ 已恢复原曲原调（${updated.camelot || '--'}）`
            : `🎹 整曲改调完成！新调性：${updated.camelot || '--'} · ${Number(updated.bpm || 0).toFixed(1)} BPM`,
          3800
        );
      }
    } catch (e) {
      showToast(`改调失败：${e.message}`, 4000);
    } finally {
      if (applyBtn) { applyBtn.disabled = false; applyBtn.textContent = '✨ 应用改调并更新调性'; }
      if (resetBtn) resetBtn.disabled = false;
    }
  }

  document.getElementById('tp-semi-slider')?.addEventListener('input', updateTransposePreview);
  document.getElementById('tp-camelot-select')?.addEventListener('change', (e) => {
    const sl = document.getElementById('tp-semi-slider');
    if (sl) sl.value = e.target.value;
    updateTransposePreview();
  });
  document.getElementById('tp-minus-btn')?.addEventListener('click', () => {
    const sl = document.getElementById('tp-semi-slider');
    if (sl) { sl.value = String(Math.max(-6, Number(sl.value) - 1)); updateTransposePreview(); }
  });
  document.getElementById('tp-plus-btn')?.addEventListener('click', () => {
    const sl = document.getElementById('tp-semi-slider');
    if (sl) { sl.value = String(Math.min(6, Number(sl.value) + 1)); updateTransposePreview(); }
  });
  document.getElementById('tp-zero-btn')?.addEventListener('click', () => {
    const sl = document.getElementById('tp-semi-slider');
    if (sl) { sl.value = '0'; updateTransposePreview(); }
  });
  document.getElementById('tp-mode-preserve')?.addEventListener('change', updateTransposePreview);
  document.getElementById('tp-mode-varispeed')?.addEventListener('change', updateTransposePreview);
  document.getElementById('tp-apply-btn')?.addEventListener('click', () => {
    const semi = Number(document.getElementById('tp-semi-slider')?.value || 0);
    const mode = document.getElementById('tp-mode-varispeed')?.checked ? 'varispeed' : 'preserve_tempo';
    const reseq = Boolean(document.getElementById('tp-auto-resequence')?.checked);
    applyTranspose(semi, mode, reseq);
  });
  document.getElementById('tp-reset-orig-btn')?.addEventListener('click', () => {
    const reseq = Boolean(document.getElementById('tp-auto-resequence')?.checked);
    applyTranspose(0, 'preserve_tempo', reseq);
  });

  // ==========================================
  // Rekordbox-Style Beatgrid & Phrase Structure Editor Modal
  // ==========================================
  const PHRASE_COLORS = {
    intro: '#0ea5e9',
    up: '#f59e0b',
    chorus: '#f43f5e',
    down: '#8b5cf6',
    outro: '#14b8a6'
  };
  const PHRASE_CN_LABELS = {
    intro: 'Intro (前奏)',
    up: 'Build (铺垫/爬升)',
    chorus: 'Drop (主段/高潮)',
    down: 'Break (间奏/缓冲)',
    outro: 'Outro (尾奏)'
  };
  const PHRASE_SHORT_LABELS = {
    intro: 'Intro',
    up: 'Build',
    chorus: 'Drop',
    down: 'Break',
    outro: 'Outro'
  };

  function renderGridModal(tr) {
    if (!tr) return;
    const banner = document.getElementById('grid-track-banner');
    if (banner) banner.textContent = `🎵 ${tr.artist} - ${tr.title}`;

    const bpm = Number(tr.bpm || 0);
    const firstMs = Number(tr.first_beat_ms || 0);
    const dur = Number(tr.duration || 0);
    const totalBars = bpm > 40 && dur > 0 ? Math.floor((dur - firstMs / 1000) / ((60 / bpm) * 4)) : 0;
    const phrases = Array.isArray(tr.phrases) ? tr.phrases : [];

    const summaryEl = document.getElementById('grid-summary-bar');
    if (summaryEl) {
      summaryEl.innerHTML = `
        <span class="pill bpm">BPM: ${bpm ? bpm.toFixed(2) : '--'}</span>
        <span class="pill key">Bar 1.1 起点: ${firstMs} ms</span>
        <span class="pill fmt-conv">总计约 ${totalBars} 小节</span>
        <span class="pill fmt-ok">已对齐 ${phrases.length} 个乐段 (XDJ-RX3 PSSI ✅)</span>
      `;
    }

    const bpmInput = document.getElementById('grid-bpm-input');
    if (bpmInput && bpm) bpmInput.value = bpm.toFixed(2);

    const cv = document.getElementById('grid-modal-canvas');
    drawThreeBandWaveform(cv, tr.waveform_ui || [], { trackId: tr.id, bpm, first_beat_ms: firstMs, duration: dur });

    const ribbonEl = document.getElementById('grid-modal-phrases');
    if (ribbonEl) {
      ribbonEl.innerHTML = renderPhraseRibbonHtml(phrases, dur);
      ribbonEl.querySelectorAll('.phrase-seg').forEach((seg) => {
        seg.addEventListener('click', () => {
          const ms = Number(seg.getAttribute('data-phrase-ms') || 0);
          mixer.loadTrack('a', tr, { autoPlay: true, seekSec: ms / 1000 });
        });
      });
    }

    const listEl = document.getElementById('grid-phrase-list');
    if (listEl) {
      if (phrases.length === 0) {
        listEl.innerHTML = `<div style="color:#94a3b8;font-size:12px;padding:8px;">尚未生成乐段结构，点击上方「⚡ 自动对齐第 1 拍与全曲结构」即可自动计算。</div>`;
      } else {
        listEl.innerHTML = phrases
          .map(
            (p, i) => `
          <div class="grid-phrase-row">
            <div style="display:flex;align-items:center;gap:8px;flex:1;min-width:0;">
              <span class="grid-phrase-dot" style="background:${PHRASE_COLORS[p.kind] || '#38bdf8'};"></span>
              <strong>#${i + 1}</strong>
              <span>Bar ${p.start_bar || 1} (${p.bars || 4} 小节)</span>
              <span style="color:#94a3b8;font-variant-numeric:tabular-nums;">${formatTime((p.start_ms || 0) / 1000)} → ${formatTime((p.end_ms || 0) / 1000)}</span>
            </div>
            <div style="display:flex;align-items:center;gap:6px;">
              <select class="text-input grid-phrase-kind-sel" data-p-idx="${i}" style="width:140px;height:26px;padding:0 6px;font-size:11px;">
                ${Object.entries(PHRASE_CN_LABELS)
                  .map(([k, lbl]) => `<option value="${k}" ${p.kind === k ? 'selected' : ''}>${lbl}</option>`)
                  .join('')}
              </select>
              <button class="chip-btn grid-phrase-play" data-ms="${p.start_ms || 0}" type="button">▶ 试听</button>
            </div>
          </div>
        `
          )
          .join('');

        listEl.querySelectorAll('.grid-phrase-play').forEach((btn) => {
          btn.addEventListener('click', () => {
            const ms = Number(btn.getAttribute('data-ms') || 0);
            mixer.loadTrack('a', tr, { autoPlay: true, seekSec: ms / 1000 });
          });
        });

        listEl.querySelectorAll('.grid-phrase-kind-sel').forEach((sel) => {
          sel.addEventListener('change', async () => {
            const pIdx = Number(sel.getAttribute('data-p-idx'));
            const nextPhrases = phrases.map((item, idx) =>
              idx === pIdx ? { ...item, kind: sel.value, label: PHRASE_SHORT_LABELS[sel.value] || sel.value } : item
            );
            const res = await api(`/api/tracks/${encodeURIComponent(tr.id)}`, {
              method: 'PATCH',
              body: JSON.stringify({ phrases: nextPhrases })
            });
            await refreshState();
            renderGridModal(res.track);
            const deckIds = mixer.getActiveDeckTrackIds();
            if (deckIds.a === tr.id) mixer._renderDeckFull('a');
            if (deckIds.b === tr.id) mixer._renderDeckFull('b');
            showToast('✅ 乐段标签已更新（将同步写入 XDJ-RX3 PSSI）');
          });
        });
      }
    }
  }

  function openGridModal(track) {
    state.gridTrackId = track.id;
    renderGridModal(track);
    document.getElementById('modal-grid')?.classList.add('visible');
  }

  async function runGridAlign(payload, toastLabel) {
    const tid = state.gridTrackId;
    if (!tid) return;
    showToast('⏳ 正在重算节奏网格与乐段对齐…');
    try {
      const res = await api(`/api/tracks/${encodeURIComponent(tid)}/grid-align`, {
        method: 'POST',
        body: JSON.stringify(payload)
      });
      await refreshState();
      renderGridModal(res.track);
      const deckIds = mixer.getActiveDeckTrackIds();
      if (deckIds.a === tid) { mixer.decks.a.track = res.track; mixer._renderDeckFull('a'); }
      if (deckIds.b === tid) { mixer.decks.b.track = res.track; mixer._renderDeckFull('b'); }
      showToast(toastLabel || `✅ 网格与 ${res.track.phrases?.length || 0} 个乐段已对齐！`);
    } catch (e) {
      showToast(`网格对齐失败：${e.message}`);
    }
  }

  document.getElementById('grid-auto-btn')?.addEventListener('click', () => {
    runGridAlign({ action: 'auto', update_cues: true }, '⚡ 已自动对齐 Bar 1.1 第 1 拍、乐段结构与 Hot Cue！');
  });
  document.getElementById('grid-set-11-btn')?.addEventListener('click', () => {
    const curMs = Math.round((mixer.decks.a.audio?.currentTime || 0) * 1000);
    runGridAlign({ action: 'set_downbeat', time_ms: curMs, update_cues: true }, `📍 已将 ${formatTime(curMs / 1000)} 设为 Bar 1.1 并重对齐全曲结构！`);
  });
  document.getElementById('grid-nudge-l-btn')?.addEventListener('click', () => runGridAlign({ action: 'nudge', delta_ms: -10, update_cues: true }));
  document.getElementById('grid-nudge-r-btn')?.addEventListener('click', () => runGridAlign({ action: 'nudge', delta_ms: 10, update_cues: true }));
  document.getElementById('grid-beat-l-btn')?.addEventListener('click', () => runGridAlign({ action: 'shift_beat', delta_beats: -1, update_cues: true }));
  document.getElementById('grid-beat-r-btn')?.addEventListener('click', () => runGridAlign({ action: 'shift_beat', delta_beats: 1, update_cues: true }));
  document.getElementById('grid-bpm-half-btn')?.addEventListener('click', () => {
    runGridAlign({ action: 'half', update_cues: true }, 'BPM 已除以 2 并重对齐网格与乐段！');
  });
  document.getElementById('grid-bpm-double-btn')?.addEventListener('click', () => {
    runGridAlign({ action: 'double', update_cues: true }, 'BPM 已乘以 2 并重对齐网格与乐段！');
  });
  document.getElementById('grid-bpm-minus-btn')?.addEventListener('click', () => {
    const inp = document.getElementById('grid-bpm-input');
    if (inp) inp.value = Math.max(45, Number(inp.value) - 0.1).toFixed(2);
  });
  document.getElementById('grid-bpm-plus-btn')?.addEventListener('click', () => {
    const inp = document.getElementById('grid-bpm-input');
    if (inp) inp.value = Math.min(220, Number(inp.value) + 0.1).toFixed(2);
  });
  document.getElementById('grid-bpm-apply-btn')?.addEventListener('click', () => {
    const bpm = Number(document.getElementById('grid-bpm-input')?.value || 0);
    if (bpm >= 50 && bpm <= 220) {
      runGridAlign({ action: 'set_bpm', bpm, update_cues: true }, `✅ BPM 已设为 ${bpm.toFixed(2)} 并重对齐乐段网格！`);
    }
  });
  document.getElementById('grid-metronome-toggle')?.addEventListener('change', (e) => {
    mixer.setMetronomeEnabled(Boolean(e.target.checked));
    if (e.target.checked) showToast('🥁 网格节拍器已开启（高音咚 = Bar 1.1，短哒 = 2/3/4 拍）');
  });
  document.getElementById('grid-preview-play-btn')?.addEventListener('click', () => {
    const tr = state.tracks.find((x) => x.id === state.gridTrackId);
    if (!tr || !tr.file_path) return;
    if (mixer.decks.a.track?.id !== tr.id) {
      mixer.loadTrack('a', tr, { autoPlay: true });
    } else {
      mixer.togglePlay('a');
    }
  });

  // Keyboard DJ Controller Shortcuts
  window.addEventListener('keydown', (e) => {
    const tag = (e.target?.tagName || '').toUpperCase();
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target?.isContentEditable) return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;

    if (e.code === 'Space') {
      e.preventDefault();
      mixer.togglePlay(e.shiftKey ? 'b' : 'a');
    } else if (e.code === 'Digit1' || e.code === 'Digit2' || e.code === 'Digit3' || e.code === 'Digit4') {
      mixer.triggerHotCue('a', Number(e.code.slice(-1)));
    } else if (e.code === 'Digit7') {
      mixer.triggerHotCue('b', 1);
    } else if (e.code === 'Digit8') {
      mixer.triggerHotCue('b', 2);
    } else if (e.code === 'Digit9') {
      mixer.triggerHotCue('b', 3);
    } else if (e.code === 'Digit0') {
      mixer.triggerHotCue('b', 4);
    } else if (e.code === 'KeyB') {
      const owner = mixer.instantBassSwap();
      showToast(`⚡ 瞬切低音 (Bass Swap)：已将底鼓重心交给 Deck ${owner}`);
    } else if (e.code === 'ArrowLeft') {
      e.preventDefault();
      mixer.nudgeCrossfader(-0.08);
    } else if (e.code === 'ArrowRight') {
      e.preventDefault();
      mixer.nudgeCrossfader(0.08);
    } else if (e.code === 'KeyC') {
      mixer.centerCrossfader();
      showToast('🎛 横推已归中（双竖推控音模式）');
    } else if (e.code === 'KeyM') {
      document.getElementById('btn-automix-pair')?.click();
    }
  });

  // Keep Retina HiDPI waveforms & 1:1 Set Arc SVG razor-sharp on window resize / browser zoom
  let _resizeWfTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(_resizeWfTimer);
    _resizeWfTimer = setTimeout(() => {
      if (mixer.decks.a.track) mixer._renderDeckFull('a');
      if (mixer.decks.b.track) mixer._renderDeckFull('b');
      renderSetArc(getVisibleTracks());
      document.querySelectorAll('.card-wf-canvas').forEach((cv) => {
        const tr = state.tracks.find((x) => x.id === cv.getAttribute('data-wf-id'));
        if (tr) {
          drawThreeBandWaveform(cv, tr.waveform_ui || [], {
            trackId: tr.id,
            bpm: tr.bpm,
            first_beat_ms: tr.first_beat_ms,
            duration: tr.duration,
            phrases: tr.phrases || [],
            drops: tr.drop_profile?.drops || []
          });
        }
      });
    }, 120);
  });

  // Boot
  applyLang();
  applyCols(state.gridCols);
  refreshState().catch((e) => showToast(`加载失败：${e.message}`));
  startExtensionSyncPoller();
})();
