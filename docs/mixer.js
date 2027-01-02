// Full-Track Web Audio Dual-Deck Traditional Real-DJ Mixer (v2.1 — WebKit/WKWebView Rock-Solid Edition)
// Topology matches Pioneer XDJ-RX3:
//   Source -> 3-Band EQ -> Bipolar Sound Color FX (LPF/HPF) -> Channel Volume Fader (CH1/CH2)
//          -> Crossfader (Center=Full Both) -> Master Out
//   + Post-Fader Beat-Synced Echo Out Wet Bus
//   + Visualized Traditional Tempo/Pitch Fader Riding & Dual-Deck Tempo Ramping
//   + WebKit-safe AudioParam smoothing, pre-buffered seek lock, throttled playbackRate updates & run-seq anti-race
(function (global) {
  const CUE_COLORS = ['#28e214', '#ff6400', '#e61e3c', '#2090ff'];

  function formatTime(sec) {
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m}:${r < 10 ? '0' : ''}${r}`;
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function safeSetParam(ctx, param, value, smoothSec = 0.015) {
    if (!param || !Number.isFinite(value)) return;
    try {
      if (ctx && ctx.state === 'running' && smoothSec > 0) {
        const now = ctx.currentTime;
        param.cancelScheduledValues(now);
        param.setTargetAtTime(value, now, smoothSec);
      } else {
        param.value = value;
      }
    } catch {
      try {
        param.value = value;
      } catch {}
    }
  }

  function interpolateKeyframes(keyframes, u) {
    if (!Array.isArray(keyframes) || keyframes.length === 0) {
      return {
        ch1: 1 - u, ch2: u, xfader: 0.5,
        a_low: 0, a_mid: 0, a_high: 0, a_filter: 0, a_echo: 0,
        b_low: 0, b_mid: 0, b_high: 0, b_filter: 0, b_echo: 0,
        ramp_t: 0
      };
    }
    const clamped = Math.max(0, Math.min(1, u));
    if (clamped <= keyframes[0].u) return keyframes[0];
    const last = keyframes[keyframes.length - 1];
    if (clamped >= last.u) return last;

    for (let i = 0; i < keyframes.length - 1; i++) {
      const k0 = keyframes[i];
      const k1 = keyframes[i + 1];
      if (clamped >= k0.u && clamped <= k1.u) {
        const span = Math.max(1e-6, k1.u - k0.u);
        const t = (clamped - k0.u) / span;
        return {
          ch1: lerp(k0.ch1 ?? 1, k1.ch1 ?? 1, t),
          ch2: lerp(k0.ch2 ?? 0, k1.ch2 ?? 0, t),
          xfader: lerp(k0.xfader ?? 0.5, k1.xfader ?? 0.5, t),
          a_low: lerp(k0.a_low || 0, k1.a_low || 0, t),
          a_mid: lerp(k0.a_mid || 0, k1.a_mid || 0, t),
          a_high: lerp(k0.a_high || 0, k1.a_high || 0, t),
          a_filter: lerp(k0.a_filter || 0, k1.a_filter || 0, t),
          a_echo: lerp(k0.a_echo || 0, k1.a_echo || 0, t),
          b_low: lerp(k0.b_low || 0, k1.b_low || 0, t),
          b_mid: lerp(k0.b_mid || 0, k1.b_mid || 0, t),
          b_high: lerp(k0.b_high || 0, k1.b_high || 0, t),
          b_filter: lerp(k0.b_filter || 0, k1.b_filter || 0, t),
          b_echo: lerp(k0.b_echo || 0, k1.b_echo || 0, t),
          ramp_t: lerp(k0.ramp_t || 0, k1.ramp_t || 0, t)
        };
      }
    }
    return last;
  }

  function syncCanvasDpr(canvas) {
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const cssW = Math.max(1, Math.round(rect.width || canvas.clientWidth || Number(canvas.getAttribute('width')) || 300));
    const cssH = Math.max(1, Math.round(rect.height || canvas.clientHeight || Number(canvas.getAttribute('height')) || 48));
    const dpr = Math.min(2, Math.max(1, global.devicePixelRatio || 1));
    const targetW = Math.round(cssW * dpr);
    const targetH = Math.round(cssH * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w: cssW, h: cssH, dpr };
  }

  function extractHdThreeBandFromPcm(samples, sr, fps = 120) {
    const n = samples.length;
    if (!n || sr <= 0) return null;
    const duration = n / sr;
    const nCols = Math.max(64, Math.ceil(duration * fps));
    const spc = n / nCols; // samples per column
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

    // 98th-percentile peak normalization so loud kicks & crisp transients pop cleanly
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

  function downsampleHdToOverview(hd, bins = 1200) {
    if (!hd || !hd.data || !hd.nCols) return [];
    const out = new Array(bins);
    const ratio = hd.nCols / bins;
    for (let b = 0; b < bins; b++) {
      const i0 = Math.floor(b * ratio);
      const i1 = Math.min(hd.nCols, Math.max(i0 + 1, Math.floor((b + 1) * ratio)));
      let mL = 0, mM = 0, mH = 0;
      for (let i = i0; i < i1; i++) {
        const o = i * 3;
        if (hd.data[o] > mL) mL = hd.data[o];
        if (hd.data[o + 1] > mM) mM = hd.data[o + 1];
        if (hd.data[o + 2] > mH) mH = hd.data[o + 2];
      }
      out[b] = [Math.round((mL / 255) * 100), Math.round((mM / 255) * 100), Math.round((mH / 255) * 100)];
    }
    return out;
  }

  function drawThreeBandWaveform(canvas, waveformUi, gridMeta = null) {
    if (!canvas) return;
    const synced = syncCanvasDpr(canvas);
    if (!synced) return;
    const { ctx, w, h } = synced;
    const midY = h * 0.5;
    ctx.clearRect(0, 0, w, h);

    // Plan A: Subtle Vocal Activity Heatmap along top edge of waveform (Violet ribbon = active singing!)
    if (gridMeta && Array.isArray(gridMeta.vocalWindows) && gridMeta.vocalWindows.length > 0 && gridMeta.duration > 1) {
      const durMs = gridMeta.duration * 1000;
      const bandH = h >= 44 ? 4.5 : 3;
      gridMeta.vocalWindows.forEach(([sMs, eMs]) => {
        const vx0 = Math.max(0, Math.min(w, (Number(sMs) / durMs) * w));
        const vx1 = Math.max(vx0 + 2, Math.min(w, (Number(eMs) / durMs) * w));
        ctx.fillStyle = 'rgba(191, 90, 242, 0.58)';
        ctx.fillRect(vx0, 0, vx1 - vx0, bandH);
        if (h >= 44 && (vx1 - vx0) >= 30) {
          ctx.fillStyle = 'rgba(233, 213, 255, 0.9)';
          ctx.font = '700 7.5px -apple-system, BlinkMacSystemFont, sans-serif';
          ctx.fillText('VOCAL', vx0 + 3, bandH + 7);
        }
      });
    }

    if (gridMeta && gridMeta.mixZone && gridMeta.duration > 1) {
      const durMs = gridMeta.duration * 1000;
      const x0 = Math.max(0, Math.min(w, (gridMeta.mixZone.startMs / durMs) * w));
      const x1 = Math.max(x0 + 3, Math.min(w, (gridMeta.mixZone.endMs / durMs) * w));
      const isOut = gridMeta.mixZone.role === 'out';
      ctx.fillStyle = isOut ? 'rgba(56, 189, 248, 0.16)' : 'rgba(16, 185, 129, 0.18)';
      ctx.fillRect(x0, 0, x1 - x0, h);
      ctx.strokeStyle = isOut ? 'rgba(56, 189, 248, 0.85)' : 'rgba(16, 185, 129, 0.9)';
      ctx.lineWidth = 1;
      ctx.strokeRect(Math.floor(x0) + 0.5, 0.5, Math.max(2, Math.floor(x1 - x0) - 1), h - 1);

      if (gridMeta.mixZone.label && h >= 44) {
        ctx.fillStyle = isOut ? '#7dd3fc' : '#6ee7b7';
        ctx.font = 'bold 9px -apple-system, BlinkMacSystemFont, sans-serif';
        ctx.fillText(gridMeta.mixZone.label, Math.min(w - 58, x0 + 4), 10);
      }
    }

    ctx.fillStyle = 'rgba(148, 163, 184, 0.14)';
    ctx.fillRect(0, Math.floor(midY) + 0.5, w, 0.8);

    // Prefer high-res 120 cols/sec cache if available for this track
    const hd = gridMeta && gridMeta.trackId && global.__DJ_HD_WAVE_CACHE__
      ? global.__DJ_HD_WAVE_CACHE__.get(gridMeta.trackId)
      : null;

    const cols = Math.max(1, Math.floor(w)); // 1 crisp CSS pixel (2 Retina px) per column!
    if (hd && hd.nCols > 0) {
      const ratio = hd.nCols / cols;
      for (let px = 0; px < cols; px++) {
        const i0 = Math.floor(px * ratio);
        const i1 = Math.min(hd.nCols, Math.max(i0 + 1, Math.floor((px + 1) * ratio)));
        let mL = 0, mM = 0, mH = 0;
        for (let i = i0; i < i1; i++) {
          const o = i * 3;
          if (hd.data[o] > mL) mL = hd.data[o];
          if (hd.data[o + 1] > mM) mM = hd.data[o + 1];
          if (hd.data[o + 2] > mH) mH = hd.data[o + 2];
        }
        const low = mL / 255;
        const mid = mM / 255;
        const high = mH / 255;

        const hLow = Math.max(0.8, low * (h * 0.47));
        const hMid = Math.max(0.6, mid * (h * 0.37));
        const hHigh = Math.max(0.5, high * (h * 0.23));

        ctx.fillStyle = 'rgba(37, 145, 255, 0.92)';
        ctx.fillRect(px, midY - hLow, 1, hLow * 2);
        ctx.fillStyle = 'rgba(245, 158, 11, 0.82)';
        ctx.fillRect(px, midY - hMid, 1, hMid * 2);
        ctx.fillStyle = 'rgba(241, 245, 249, 0.9)';
        ctx.fillRect(px, midY - hHigh, 1, hHigh * 2);
      }
    } else if (Array.isArray(waveformUi) && waveformUi.length > 0) {
      const n = waveformUi.length;
      if (n >= cols) {
        // Peak-preserving max pooling when source has >= 1 bin per pixel
        const ratio = n / cols;
        for (let px = 0; px < cols; px++) {
          const i0 = Math.floor(px * ratio);
          const i1 = Math.min(n, Math.max(i0 + 1, Math.floor((px + 1) * ratio)));
          let mL = 0, mM = 0, mH = 0;
          for (let i = i0; i < i1; i++) {
            const tr = waveformUi[i] || [0, 0, 0];
            if (tr[0] > mL) mL = tr[0];
            if (tr[1] > mM) mM = tr[1];
            if (tr[2] > mH) mH = tr[2];
          }
          const hLow = Math.max(0.8, (Math.min(100, mL) / 100) * (h * 0.47));
          const hMid = Math.max(0.6, (Math.min(100, mM) / 100) * (h * 0.37));
          const hHigh = Math.max(0.5, (Math.min(100, mH) / 100) * (h * 0.23));

          ctx.fillStyle = 'rgba(37, 145, 255, 0.92)';
          ctx.fillRect(px, midY - hLow, 1, hLow * 2);
          ctx.fillStyle = 'rgba(245, 158, 11, 0.82)';
          ctx.fillRect(px, midY - hMid, 1, hMid * 2);
          ctx.fillStyle = 'rgba(241, 245, 249, 0.9)';
          ctx.fillRect(px, midY - hHigh, 1, hHigh * 2);
        }
      } else {
        // Smooth sub-pixel interpolation for legacy lower-res overview arrays
        const barStep = 1.5;
        for (let px = 0; px < w; px += barStep) {
          const fIdx = (px / Math.max(1, w)) * (n - 1);
          const i0 = Math.floor(fIdx);
          const i1 = Math.min(n - 1, i0 + 1);
          const frac = fIdx - i0;
          const a = waveformUi[i0] || [0, 0, 0];
          const b = waveformUi[i1] || [0, 0, 0];
          const low = Math.min(100, a[0] + (b[0] - a[0]) * frac) / 100;
          const mid = Math.min(100, a[1] + (b[1] - a[1]) * frac) / 100;
          const high = Math.min(100, a[2] + (b[2] - a[2]) * frac) / 100;

          const hLow = Math.max(0.8, low * (h * 0.47));
          const hMid = Math.max(0.6, mid * (h * 0.37));
          const hHigh = Math.max(0.5, high * (h * 0.23));

          ctx.fillStyle = 'rgba(37, 145, 255, 0.92)';
          ctx.fillRect(px, midY - hLow, 1.15, hLow * 2);
          ctx.fillStyle = 'rgba(245, 158, 11, 0.82)';
          ctx.fillRect(px, midY - hMid, 1.15, hMid * 2);
          ctx.fillStyle = 'rgba(241, 245, 249, 0.9)';
          ctx.fillRect(px, midY - hHigh, 1.15, hHigh * 2);
        }
      }
    }

    if (gridMeta && gridMeta.bpm > 40 && gridMeta.duration > 1) {
      const barSec = (60.0 / gridMeta.bpm) * 4.0;
      const totalBars = gridMeta.duration / barSec;
      const barStep = totalBars > 96 ? 8 : (totalBars > 40 ? 4 : 1);
      const firstSec = Math.max(0, (Number(gridMeta.first_beat_ms) || 0) / 1000.0);

      for (let barIdx = 0; ; barIdx += barStep) {
        const tSec = firstSec + barIdx * barSec;
        if (tSec > gridMeta.duration) break;
        const x = Math.round((tSec / gridMeta.duration) * w) + 0.5;
        const isPhraseBar = barIdx % 8 === 0;
        ctx.fillStyle = isPhraseBar ? 'rgba(244, 63, 94, 0.82)' : 'rgba(248, 250, 252, 0.25)';
        ctx.fillRect(x, 0, isPhraseBar ? 1 : 1, isPhraseBar ? h : 6);
        if (!isPhraseBar) {
          ctx.fillRect(x, h - 6, 1, 6);
        }
      }

      const drops = Array.isArray(gridMeta.drops) && gridMeta.drops.length
        ? gridMeta.drops
        : (Array.isArray(gridMeta.phrases) ? gridMeta.phrases.filter((p) => p.kind === 'chorus') : []);
      drops.forEach((d, idx) => {
        const stSec = (Number(d.start_ms) || 0) / 1000;
        if (stSec <= 0 || stSec >= gridMeta.duration) return;
        const x = Math.round((stSec / gridMeta.duration) * w) + 0.5;
        ctx.fillStyle = 'rgba(249, 115, 22, 0.95)';
        ctx.fillRect(x - 0.5, 0, 1.5, h);
        ctx.beginPath();
        ctx.moveTo(x, h - 6);
        ctx.lineTo(x - 3.5, h);
        ctx.lineTo(x + 3.5, h);
        ctx.closePath();
        ctx.fill();
        if (h >= 44) {
          ctx.fillStyle = '#fdba74';
          ctx.font = 'bold 8.5px -apple-system, BlinkMacSystemFont, sans-serif';
          ctx.fillText(`D${d.index || idx + 1}`, Math.min(w - 18, x + 3), h - 3);
        }
      });
    }
  }

  function renderPhraseRibbonHtml(phrases, durationSec) {
    const list = Array.isArray(phrases) ? phrases : [];
    const durMs = Math.max(1000, (Number(durationSec) || 1) * 1000);
    if (list.length === 0) return '';
    return list
      .map((p) => {
        const startMs = Math.max(0, Number(p.start_ms) || 0);
        const endMs = Math.min(durMs, Math.max(startMs + 500, Number(p.end_ms) || durMs));
        const pct = Math.max(3, ((endMs - startMs) / durMs) * 100);
        const kind = String(p.kind || 'chorus').toLowerCase();
        const label = p.label || kind;
        const barsTxt = p.bars ? `${p.bars}b` : '';
        const dropBadge = kind === 'chorus' && p.is_main_drop ? '🔥 ' : '';
        const impactTxt = kind === 'chorus' && p.drop_impact ? ` · 冲击度 ${Math.round(p.drop_impact * 100)}%` : '';
        return `<div class="phrase-seg kind-${kind}" data-phrase-ms="${startMs}" style="flex:${pct.toFixed(2)} 0 0;" title="${label} · Bar ${p.start_bar || 1} (${barsTxt})${impactTxt} — ${formatTime(startMs / 1000)}">${dropBadge}${label}${barsTxt ? ` ${barsTxt}` : ''}</div>`;
      })
      .join('');
  }

  class DjMixer {
    constructor(callbacks = {}) {
      this.callbacks = callbacks;
      this.ctx = null;
      this.xfader = 0.5;
      this.autoMixAnim = null;
      this.activeMixState = null;
      this.currentPlan = null;
      this.setAutoMixQueue = null;
      this.setAutoMixIndex = 0;
      this._mixRunSeq = 0; // Monotonic anti-reentrancy token for async transition launches
      this.metronomeEnabled = false;
      this._lastMetroBeat = -9999;
      if (!global.__DJ_HD_WAVE_CACHE__) global.__DJ_HD_WAVE_CACHE__ = new Map();
      this._hdDecodeInFlight = new Set();
      this.decks = {
        a: this._createDeckState('a', 1.0),
        b: this._createDeckState('b', 1.0)
      };
      this._bindUi();
      this._applyMixerGains();
      this._startRaf();
    }

    _createDeckState(key, initChFader = 1.0) {
      const audio = new Audio();
      audio.crossOrigin = 'anonymous';
      audio.preload = 'auto';
      audio.preservesPitch = true;
      audio.webkitPreservesPitch = true;
      return {
        key,
        audio,
        source: null,
        lowEq: null,
        midEq: null,
        highEq: null,
        lpf: null,
        hpf: null,
        gain: null,
        echoSend: null,
        echoDelay: null,
        echoFeedback: null,
        echoTone: null,
        track: null,
        chFader: initChFader,
        rate: 1.0,
        appliedAudioRate: 1.0,
        lastRateWriteTs: 0,
        filterVal: 0.0,
        echoVal: 0.0,
        mixZone: null,
        stemMode: 'full'
      };
    }

    _resolveAudioUrl(trackId, stemMode = 'full') {
      if (typeof global.__DJ_RESOLVE_AUDIO_URL__ === 'function') {
        return global.__DJ_RESOLVE_AUDIO_URL__(trackId, stemMode);
      }
      const st = stemMode && stemMode !== 'full' ? `&stem=${encodeURIComponent(stemMode)}` : '';
      return `/api/audio/${encodeURIComponent(trackId)}?t=${Date.now()}${st}`;
    }

    _renderDeckStemUi(key) {
      const d = this.decks[key];
      const wrap = document.getElementById(`deck-${key}-stems`);
      if (!wrap) return;
      const ready = Boolean(d.track && d.track.stems_ready);
      const curMode = ready ? (d.stemMode || 'full') : 'full';
      wrap.classList.toggle('ready', ready);
      wrap.querySelectorAll('.stem-btn').forEach((btn) => {
        const m = btn.getAttribute('data-stem') || 'full';
        btn.classList.toggle('active', m === curMode);
        btn.classList.toggle('unready', m !== 'full' && !ready);
        if (m === 'full') {
          btn.title = '完整原曲音频';
        } else if (ready) {
          btn.title = m === 'instrumental'
            ? '切换为 Demucs 去人声伴奏（零人声打架纯净长混）'
            : '切换为 Demucs 纯人声 Acapella（叠加到另一轨律动上）';
        } else {
          btn.title = '尚未分轨：点击立即为当前曲目运行本机 Demucs 四分轨';
        }
      });
    }

    async setDeckStemMode(key, mode) {
      const d = this.decks[key];
      if (!d || !d.track) return false;
      const targetMode = ['full', 'instrumental', 'vocals'].includes(mode) ? mode : 'full';
      if (targetMode !== 'full' && !d.track.stems_ready) {
        if (this.callbacks.onRequestStemSplit) {
          this.callbacks.onRequestStemSplit(d.track, key, targetMode);
        }
        return false;
      }
      if (d.stemMode === targetMode && d.audio.src) {
        this._renderDeckStemUi(key);
        return true;
      }

      const wasPlaying = !d.audio.paused;
      const curSec = Number.isFinite(d.audio.currentTime) ? d.audio.currentTime : 0;
      const curRate = d.rate || 1.0;

      d.stemMode = targetMode;
      this._renderDeckStemUi(key);
      this._renderDeckMeta(key);

      d.audio.pause();
      d.audio.src = this._resolveAudioUrl(d.track.id, targetMode);
      d.audio.load();

      await this._seekAndReady(key, curSec, 2800);
      try {
        d.audio.playbackRate = curRate;
        d.appliedAudioRate = curRate;
      } catch {}
      if (wasPlaying) {
        await this._safePlay(key);
      }
      return true;
    }

    _ensureGraph(key) {
      if (!this.ctx) {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        this.ctx = new AudioCtx();
      }
      if (this.ctx.state !== 'running') {
        this.ctx.resume().catch(() => {});
      }
      const d = this.decks[key];
      if (!d.source) {
        d.source = this.ctx.createMediaElementSource(d.audio);

        d.lowEq = this.ctx.createBiquadFilter();
        d.lowEq.type = 'lowshelf';
        d.lowEq.frequency.value = 250;

        d.midEq = this.ctx.createBiquadFilter();
        d.midEq.type = 'peaking';
        d.midEq.frequency.value = 1000;
        d.midEq.Q.value = 1.0;

        d.highEq = this.ctx.createBiquadFilter();
        d.highEq.type = 'highshelf';
        d.highEq.frequency.value = 4000;

        d.lpf = this.ctx.createBiquadFilter();
        d.lpf.type = 'lowpass';
        d.lpf.frequency.value = 20000;
        d.lpf.Q.value = 0.7;

        d.hpf = this.ctx.createBiquadFilter();
        d.hpf.type = 'highpass';
        d.hpf.frequency.value = 18;
        d.hpf.Q.value = 0.7;

        d.gain = this.ctx.createGain();

        d.echoSend = this.ctx.createGain();
        d.echoSend.gain.value = 0.0;

        d.echoDelay = this.ctx.createDelay(2.0);
        d.echoDelay.delayTime.value = 0.375;

        d.echoTone = this.ctx.createBiquadFilter();
        d.echoTone.type = 'highpass';
        d.echoTone.frequency.value = 420;

        d.echoFeedback = this.ctx.createGain();
        d.echoFeedback.gain.value = 0.52;

        d.source.connect(d.lowEq);
        d.lowEq.connect(d.midEq);
        d.midEq.connect(d.highEq);
        d.highEq.connect(d.lpf);
        d.lpf.connect(d.hpf);
        d.hpf.connect(d.gain);
        d.gain.connect(this.ctx.destination);

        d.hpf.connect(d.echoSend);
        d.echoSend.connect(d.echoDelay);
        d.echoDelay.connect(d.echoTone);
        d.echoTone.connect(d.echoFeedback);
        d.echoFeedback.connect(d.echoDelay);
        d.echoTone.connect(this.ctx.destination);

        this._applyMixerGains();
      }
    }

    _applyMixerGains() {
      const x = Math.max(0, Math.min(1, Number(this.xfader) || 0.5));
      const xfGainA = x <= 0.5 ? 1.0 : Math.cos(((x - 0.5) / 0.5) * Math.PI * 0.5);
      const xfGainB = x >= 0.5 ? 1.0 : Math.cos(((0.5 - x) / 0.5) * Math.PI * 0.5);

      const chA = Math.max(0, Math.min(1, Number(this.decks.a.chFader) || 0));
      const chB = Math.max(0, Math.min(1, Number(this.decks.b.chFader) || 0));

      const finalA = Math.pow(chA, 1.35) * xfGainA;
      const finalB = Math.pow(chB, 1.35) * xfGainB;

      if (this.decks.a.gain) safeSetParam(this.ctx, this.decks.a.gain.gain, finalA, 0.012);
      if (this.decks.b.gain) safeSetParam(this.ctx, this.decks.b.gain.gain, finalB, 0.012);

      ['a', 'b'].forEach((k) => {
        const val = this.decks[k].chFader;
        const sl = document.getElementById(`ch-${k}-fader`);
        const lbl = document.getElementById(`ch-${k}-val`);
        const fill = document.getElementById(`ch-${k}-meter-fill`);
        if (sl && Math.abs(parseFloat(sl.value) - val) > 0.008) {
          sl.value = String(val.toFixed(2));
        }
        if (lbl) lbl.textContent = `${Math.round(val * 100)}%`;
        if (fill) fill.style.height = `${Math.round(val * 100)}%`;
      });

      const xSl = document.getElementById('xfader-slider');
      const xPct = document.getElementById('xfader-pct');
      if (xSl && Math.abs(parseFloat(xSl.value) - x) > 0.008) {
        xSl.value = String(x.toFixed(2));
      }
      if (xPct) {
        if (Math.abs(x - 0.5) <= 0.04) xPct.textContent = 'CENTER (竖推)';
        else if (x <= 0.03) xPct.textContent = 'DECK A';
        else if (x >= 0.97) xPct.textContent = 'DECK B';
        else xPct.textContent = `${Math.round((1 - x) * 100)}/${Math.round(x * 100)}`;
      }
    }

    _setChannelFader(key, val, riding = false) {
      const clamped = Math.max(0, Math.min(1, Number(val) || 0));
      this.decks[key].chFader = clamped;
      const wrap = document.getElementById(`ch-${key}-wrap`);
      if (wrap) wrap.classList.toggle('is-riding', Boolean(riding));
      this._applyMixerGains();
    }

    _setEq(key, band, db) {
      const d = this.decks[key];
      const clamped = Math.max(-24, Math.min(6, Number(db) || 0));
      const el = document.getElementById(`deck-${key}-eq-${band}`);
      if (el) el.value = String(Math.round(clamped));
      if (d[`${band}Eq`]) {
        safeSetParam(this.ctx, d[`${band}Eq`].gain, clamped, 0.015);
      }
    }

    _setFilter(key, val) {
      const d = this.decks[key];
      const v = Math.max(-1, Math.min(1, Number(val) || 0));
      d.filterVal = v;
      const el = document.getElementById(`deck-${key}-filter`);
      if (el && Math.abs(parseFloat(el.value) - v) > 0.01) {
        el.value = String(v.toFixed(2));
      }
      if (!d.lpf || !d.hpf) return;

      const nyqSafe = this.ctx ? Math.min(20000, this.ctx.sampleRate * 0.45) : 20000;
      if (Math.abs(v) < 0.03) {
        safeSetParam(this.ctx, d.lpf.frequency, nyqSafe, 0.015);
        safeSetParam(this.ctx, d.lpf.Q, 0.7, 0.015);
        safeSetParam(this.ctx, d.hpf.frequency, 18, 0.015);
        safeSetParam(this.ctx, d.hpf.Q, 0.7, 0.015);
      } else if (v < 0) {
        const amt = Math.abs(v);
        const freq = Math.max(160, Math.min(nyqSafe, nyqSafe * Math.pow(180 / nyqSafe, amt)));
        safeSetParam(this.ctx, d.lpf.frequency, freq, 0.018);
        safeSetParam(this.ctx, d.lpf.Q, 0.8 + amt * 2.4, 0.018);
        safeSetParam(this.ctx, d.hpf.frequency, 18, 0.015);
        safeSetParam(this.ctx, d.hpf.Q, 0.7, 0.015);
      } else {
        const amt = v;
        const freq = Math.max(18, Math.min(5200, 20 * Math.pow(5200 / 20, amt)));
        safeSetParam(this.ctx, d.hpf.frequency, freq, 0.018);
        safeSetParam(this.ctx, d.hpf.Q, 0.8 + amt * 2.4, 0.018);
        safeSetParam(this.ctx, d.lpf.frequency, nyqSafe, 0.015);
        safeSetParam(this.ctx, d.lpf.Q, 0.7, 0.015);
      }
    }

    _setEcho(key, wet, delaySec = null) {
      const d = this.decks[key];
      const w = Math.max(0, Math.min(1, Number(wet) || 0));
      d.echoVal = w;
      if (d.echoDelay && delaySec && Number.isFinite(delaySec)) {
        safeSetParam(this.ctx, d.echoDelay.delayTime, Math.max(0.1, Math.min(1.5, delaySec)), 0.02);
      }
      if (d.echoSend) safeSetParam(this.ctx, d.echoSend.gain, w * 0.58, 0.018);
      if (d.echoFeedback) {
        safeSetParam(this.ctx, d.echoFeedback.gain, w > 0.05 ? Math.min(0.64, 0.40 + w * 0.24) : 0.22, 0.02);
      }
    }

    _computeLockedRate(rawBpm, targetBpm) {
      const b = Number(rawBpm) || 0;
      const t = Number(targetBpm) || 0;
      if (b < 45 || t < 45) return { rate: 1.0, fits: false, pct: 0 };
      const cands = [t / b, t / (b * 2), t / (b * 0.5)].sort((x, y) => Math.abs(x - 1) - Math.abs(y - 1));
      const ratio = cands[0];
      const pct = Number(((ratio - 1) * 100).toFixed(2));
      const fits = ratio >= 0.90 && ratio <= 1.10;
      return { rate: Math.max(0.90, Math.min(1.10, ratio)), fits, pct };
    }

    applyTargetBpmToLoadedDecks(targetBpm) {
      ['a', 'b'].forEach((key) => {
        const d = this.decks[key];
        if (!d.track) return;
        if (targetBpm && Number(targetBpm) >= 50) {
          const fit = this._computeLockedRate(d.track.bpm, targetBpm);
          if (fit.fits) {
            this._setPitch(key, fit.rate, { forceAudio: true, badgeText: '恒速' });
          } else {
            this._setPitch(key, 1.0, { forceAudio: true, badgeText: '超速' });
          }
        } else {
          this._setPitch(key, 1.0, { forceAudio: true, badgeText: '' });
        }
      });
    }

    _setPitch(key, rate, { riding = false, badgeText = '', uiOnly = false, forceAudio = false } = {}) {
      // WebKit-safe pitch control (±10% Pioneer XDJ-RX3 range):
      // - UI slider/readout always updates at 60fps for crisp DJ hand-riding feedback.
      // - Writing `audio.playbackRate` is skipped when `uiOnly=true` (paused lead-in) and
      //   throttled (>=220ms & >=0.004 delta) during playback unless `forceAudio=true` so
      //   macOS WebKit's AVFoundation time-stretcher NEVER flushes or mutes Deck B!
      const d = this.decks[key];
      const r = Math.max(0.90, Math.min(1.10, Number(rate) || 1.0));
      d.rate = r;

      if (!uiOnly) {
        const now = performance.now();
        const delta = Math.abs(r - d.appliedAudioRate);
        if (forceAudio || (delta >= 0.004 && now - d.lastRateWriteTs >= 220)) {
          try {
            d.audio.playbackRate = r;
            d.appliedAudioRate = r;
            d.lastRateWriteTs = now;
          } catch {}
        }
      }

      const el = document.getElementById(`deck-${key}-pitch`);
      if (el) el.value = String(r.toFixed(4));
      const pctEl = document.getElementById(`deck-${key}-pitch-pct`);
      const pct = (r - 1.0) * 100;
      if (pctEl) {
        const sign = pct >= 0 ? '+' : '';
        pctEl.textContent = `${sign}${pct.toFixed(1)}%`;
        pctEl.classList.toggle('active-shift', Math.abs(pct) >= 0.15);
      }
      const wrap = document.getElementById(`deck-${key}-tempo-wrap`);
      if (wrap) wrap.classList.toggle('is-riding', Boolean(riding));
      const led = document.getElementById(`deck-${key}-tempo-led`);
      if (led) {
        if (badgeText) {
          led.textContent = badgeText;
          led.className = `tempo-led ${riding ? 'riding' : 'synced'}`;
        } else if (Math.abs(pct) < 0.08) {
          led.textContent = '0%';
          led.className = 'tempo-led';
        } else {
          led.textContent = 'MAN';
          led.className = 'tempo-led riding';
        }
      }
      this._renderDeckMeta(key);
    }

    _clearRidingHighlights() {
      ['a', 'b'].forEach((k) => {
        document.getElementById(`ch-${k}-wrap`)?.classList.remove('is-riding');
        document.getElementById(`deck-${k}-tempo-wrap`)?.classList.remove('is-riding');
      });
    }

    _resetDeckFx(key) {
      this._setEq(key, 'low', 0);
      this._setEq(key, 'mid', 0);
      this._setEq(key, 'high', 0);
      this._setFilter(key, 0);
      this._setEcho(key, 0);
      this._setPitch(key, 1.0, { forceAudio: true });
    }

    async _seekAndReady(key, targetSec, timeoutMs = 2400) {
      const d = this.decks[key];
      const audio = d.audio;
      const dur = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : (d.track?.duration || 180);
      const clamped = Math.max(0, Math.min(Math.max(0, dur - 1.5), Number(targetSec) || 0));

      // Wait until media metadata is at least available
      if (audio.readyState < 1) {
        await new Promise((resolve) => {
          const done = () => {
            audio.removeEventListener('loadedmetadata', done);
            audio.removeEventListener('canplay', done);
            audio.removeEventListener('error', done);
            resolve();
          };
          audio.addEventListener('loadedmetadata', done, { once: true });
          audio.addEventListener('canplay', done, { once: true });
          audio.addEventListener('error', done, { once: true });
          setTimeout(done, timeoutMs);
        });
      }

      // Perform seek and wait for WebKit/AVFoundation to actually finish buffering the target frame
      if (Math.abs((audio.currentTime || 0) - clamped) > 0.05 || audio.readyState < 2) {
        await new Promise((resolve) => {
          let finished = false;
          const finish = () => {
            if (finished) return;
            finished = true;
            audio.removeEventListener('seeked', onSeeked);
            audio.removeEventListener('canplay', onCanPlay);
            audio.removeEventListener('error', finish);
            resolve();
          };
          const onSeeked = () => {
            if (audio.readyState >= 2) finish();
          };
          const onCanPlay = () => {
            if (!audio.seeking) finish();
          };
          audio.addEventListener('seeked', onSeeked);
          audio.addEventListener('canplay', onCanPlay);
          audio.addEventListener('error', finish, { once: true });
          try {
            audio.currentTime = clamped;
          } catch {
            finish();
          }
          setTimeout(finish, timeoutMs);
        });
      }
      return clamped;
    }

    async _safePlay(key, retries = 2) {
      const d = this.decks[key];
      this._ensureGraph(key);
      if (this.ctx && this.ctx.state !== 'running') {
        // Trigger resume synchronously without awaiting before play(), preserving macOS Safari/WebKit user-gesture token
        this.ctx.resume().catch(() => {});
      }
      for (let attempt = 0; attempt <= retries; attempt++) {
        try {
          await d.audio.play();
          return true;
        } catch (err) {
          if (attempt < retries) {
            if (this.ctx && this.ctx.state !== 'running') {
              await this.ctx.resume().catch(() => {});
            }
            await new Promise((r) => setTimeout(r, 80 * (attempt + 1)));
          } else {
            console.warn(`[DjMixer] Deck ${key.toUpperCase()} play failed:`, err);
            return false;
          }
        }
      }
      return false;
    }

    async loadTrack(key, track, { autoPlay = false, seekSec = 0, preserveMixZone = false, stemMode = 'full' } = {}) {
      if (!track || !track.file_path) return false;
      this._ensureGraph(key);
      const d = this.decks[key];
      d.track = track;
      d.stemMode = (stemMode && stemMode !== 'full' && track.stems_ready) ? stemMode : 'full';
      if (!preserveMixZone) d.mixZone = null;
      d.audio.pause();
      const audioSrc = this._resolveAudioUrl(track.id, d.stemMode);
      d.audio.src = audioSrc;
      d.audio.load();
      this._resetDeckFx(key);
      // Kick off non-blocking 120 cols/sec HD detail waveform extraction for crystal-clear zoom/phase rendering
      this._ensureHdWaveform(track, this._resolveAudioUrl(track.id, 'full'), key);

      await new Promise((resolve) => {
        let doneFlag = false;
        const done = () => {
          if (doneFlag) return;
          doneFlag = true;
          d.audio.removeEventListener('canplay', done);
          d.audio.removeEventListener('loadeddata', done);
          d.audio.removeEventListener('loadedmetadata', onMeta);
          d.audio.removeEventListener('error', done);
          resolve();
        };
        const onMeta = () => {
          // Give 300ms grace for canplay after metadata so first frames are ready
          setTimeout(done, 300);
        };
        d.audio.addEventListener('canplay', done, { once: true });
        d.audio.addEventListener('loadeddata', done, { once: true });
        d.audio.addEventListener('loadedmetadata', onMeta, { once: true });
        d.audio.addEventListener('error', done, { once: true });
        setTimeout(done, 3500);
      });

      if (seekSec > 0) {
        await this._seekAndReady(key, seekSec);
      }
      // If Target Set BPM Lock is active, immediately dial this track to the locked club tempo!
      const lockedTargetBpm = this.callbacks.getTargetBpm ? this.callbacks.getTargetBpm() : null;
      if (lockedTargetBpm && Number(lockedTargetBpm) >= 50 && track.bpm) {
        const fit = this._computeLockedRate(track.bpm, lockedTargetBpm);
        if (fit.fits) {
          this._setPitch(key, fit.rate, { forceAudio: true, badgeText: '恒速' });
        }
      }
      this._renderDeckFull(key);
      if (autoPlay) {
        this._setChannelFader(key, 1.0, false);
        if (key === 'a' && this.xfader > 0.75) { this.xfader = 0.5; this._applyMixerGains(); }
        if (key === 'b' && this.xfader < 0.25) { this.xfader = 0.5; this._applyMixerGains(); }
        await this._safePlay(key);
      }
      if (this.callbacks.onDeckChange) this.callbacks.onDeckChange(this.getActiveDeckTrackIds());
      return true;
    }

    getActiveDeckTrackIds() {
      return {
        a: this.decks.a.track?.id || null,
        b: this.decks.b.track?.id || null
      };
    }

    async fetchMixPlan(trackA, trackB, { style = 'auto', technique = 'auto' } = {}) {
      const targetBpm = this.callbacks.getTargetBpm ? this.callbacks.getTargetBpm() : null;
      const res = await fetch('/api/mix/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          track_a_id: trackA.id,
          track_b_id: trackB.id,
          style,
          technique,
          target_bpm: targetBpm && Number(targetBpm) >= 50 ? Number(targetBpm) : null
        })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) {
        throw new Error(data.detail || '无法生成 DJ 混音方案');
      }
      return data;
    }

    async auditionPairTransition(trackA, trackB, { style = 'auto', technique = 'auto', plan = null, keepQueue = false } = {}) {
      const runSeq = ++this._mixRunSeq;
      this._stopActiveMixOnly();
      if (!keepQueue) {
        this.setAutoMixQueue = null;
        this._updateSetAutoMixBtn();
      }

      const mixPlan = plan || await this.fetchMixPlan(trackA, trackB, { style, technique });
      if (runSeq !== this._mixRunSeq) return null; // Superseded by a newer click!
      this.currentPlan = mixPlan;

      const sameA = this.decks.a.track?.id === trackA.id && this.decks.a.audio.readyState >= 2 && !this.decks.a.audio.error;
      const sameB = this.decks.b.track?.id === trackB.id && this.decks.b.audio.readyState >= 2 && !this.decks.b.audio.error;

      // Load both tracks in parallel if needed
      const loads = [];
      if (!sameA) {
        loads.push(this.loadTrack('a', trackA, { autoPlay: false, preserveMixZone: true }));
      } else {
        this._ensureGraph('a');
        this.decks.a.audio.pause();
        this._resetDeckFx('a');
      }

      if (!sameB) {
        loads.push(this.loadTrack('b', trackB, { autoPlay: false, preserveMixZone: true }));
      } else {
        this._ensureGraph('b');
        this.decks.b.audio.pause();
        this._resetDeckFx('b');
      }
      if (loads.length) await Promise.all(loads);
      if (runSeq !== this._mixRunSeq) return null;

      this.decks.a.mixZone = {
        role: 'out',
        startMs: mixPlan.deck_a.mix_start_ms,
        endMs: mixPlan.deck_a.mix_end_ms,
        label: `OUT · ${mixPlan.transition_bars}b`
      };
      this.decks.b.mixZone = {
        role: 'in',
        startMs: mixPlan.deck_b.cue_in_ms,
        endMs: mixPlan.deck_b.mix_end_ms,
        label: `IN · ${mixPlan.transition_bars}b`
      };
      this._renderDeckFull('a');
      this._renderDeckFull('b');

      const delaySec = Number(mixPlan.echo_delay_sec) || 0.375;
      this._setEcho('a', 0, delaySec);
      this._setEcho('b', 0, delaySec);

      const durA = Number.isFinite(this.decks.a.audio.duration) && this.decks.a.audio.duration > 0 ? this.decks.a.audio.duration : (trackA.duration || 180);
      const durB = Number.isFinite(this.decks.b.audio.duration) && this.decks.b.audio.duration > 0 ? this.decks.b.audio.duration : (trackB.duration || 180);
      const leadSecA = Math.min(Math.max(0, durA - 6), Math.max(0, mixPlan.deck_a.lead_in_ms / 1000));
      const cueSecB = Math.min(Math.max(0, durB - 4), Math.max(0, mixPlan.deck_b.cue_in_ms / 1000));

      // Pre-seek AND pre-buffer BOTH decks completely BEFORE starting Lead-In,
      // so Deck B is 100% decoded and parked on its exact Bar 1.1 cue frame!
      await Promise.all([
        this._seekAndReady('a', leadSecA),
        this._seekAndReady('b', cueSecB)
      ]);
      if (runSeq !== this._mixRunSeq) return null;

      const bassSwapOpt = Boolean(document.getElementById('opt-bass-swap')?.checked ?? true);
      const bpmSyncOpt = Boolean(document.getElementById('opt-bpm-sync')?.checked ?? true);
      const tempoMode = mixPlan.tempo_mode || 'match_b_then_restore';
      const isALocked = tempoMode === 'locked_target' || tempoMode === 'tempo_shift_out';
      const isBLocked = tempoMode === 'locked_target' || tempoMode === 'tempo_shift_in';
      const targetRateA = (bpmSyncOpt && isALocked) ? (Number(mixPlan.deck_a.target_rate) || 1.0) : 1.0;
      const targetRateB = (bpmSyncOpt && (isBLocked || (tempoMode !== 'natural' && tempoMode !== 'tempo_shift_out')))
        ? (Number(mixPlan.deck_b.target_rate) || 1.0)
        : 1.0;
      const targetRateARamp = (bpmSyncOpt && tempoMode === 'dual_ramp') ? (Number(mixPlan.deck_a.target_rate_ramp) || 1.0) : targetRateA;

      // Traditional vertical-fader start posture: CH1 = 100%, CH2 = 0%, Crossfader = CENTER (0.5)
      this.xfader = 0.5;
      this._setChannelFader('a', 1.0, false);
      this._setChannelFader('b', 0.0, false);
      this._setPitch('a', targetRateA, { forceAudio: true, badgeText: isALocked ? '定速' : '' });
      // Set Deck B's target playbackRate ONCE while parked (before play) so WebKit initializes cleanly!
      this._setPitch('b', targetRateB, { forceAudio: true });
      // Visually reset B's UI slider to 1.0 so Lead-In shows the hand sliding it into sync smoothly
      this._setPitch('b', 1.0, { uiOnly: true });

      if (this.callbacks.onMixPlanChange) {
        this.callbacks.onMixPlanChange(mixPlan);
      }

      // Ensure AudioContext is awake & start Deck A Lead-In
      await this._safePlay('a');
      if (runSeq !== this._mixRunSeq) return null;

      const leadStartMs = leadSecA * 1000;
      const mixStartMs = Number(mixPlan.deck_a.mix_start_ms) || 0;
      const transMs = Math.max(2500, Number(mixPlan.transition_duration_ms) || 8000);
      const entryU = Number(mixPlan.deck_b.entry_u) || 0;

      this.activeMixState = {
        runSeq,
        plan: mixPlan,
        phase: 'lead_in',
        leadStartMs,
        mixStartMs,
        transMs,
        entryU,
        cueSecB,
        tempoMode,
        targetRateB,
        targetRateARamp,
        bassSwapOpt,
        bpmSyncOpt,
        bStarted: false,
        bKickAttemptTs: 0,
        mixWallStartTs: 0,
        prevCh1: 1.0,
        prevCh2: 0.0
      };

      const runLoop = (now) => {
        const st = this.activeMixState;
        if (!st || st.runSeq !== this._mixRunSeq) return;

        const curAMs = (this.decks.a.audio.currentTime || 0) * 1000;

        if (st.phase === 'lead_in') {
          const totalLead = Math.max(400, st.mixStartMs - st.leadStartMs);
          const leadU = Math.max(0, Math.min(1, (curAMs - st.leadStartMs) / totalLead));
          const remainMs = Math.max(0, st.mixStartMs - curAMs);
          const barMs = Number(st.plan.bar_duration_ms) || 2000;
          const remainBeats = remainMs / (barMs / 4.0);

          // Animate Deck B's Tempo Fader visually (uiOnly: true!) — audio rate was already cleanly set once!
          let tempoRidingNow = false;
          if (st.bpmSyncOpt && st.tempoMode !== 'natural' && Math.abs(st.targetRateB - 1.0) > 0.001) {
            if (leadU >= 0.12 && leadU <= 0.84) {
              const p = (leadU - 0.12) / 0.72;
              const eased = p * p * (3 - 2 * p);
              this._setPitch('b', lerp(1.0, st.targetRateB, eased), { riding: true, badgeText: '对速中', uiOnly: true });
              tempoRidingNow = true;
            } else if (leadU > 0.84) {
              this._setPitch('b', st.targetRateB, { riding: false, badgeText: '已对齐', uiOnly: true });
            }
          }

          if (this.callbacks.onMixProgress) {
            this.callbacks.onMixProgress({
              phase: 'lead_in',
              u: 0,
              remainBeats: Math.max(0, remainBeats),
              tempoRidingNow,
              currentBar: 0,
              totalBars: st.plan.transition_bars,
              activeStepIndex: -1,
              plan: st.plan
            });
          }

          if (curAMs >= st.mixStartMs - 15 || this.decks.a.audio.ended) {
            st.phase = 'mixing';
            st.mixWallStartTs = now;
            if (st.entryU <= 0.01) {
              this._startDeckBForMix(st);
            }
          }
          this.autoMixAnim = requestAnimationFrame(runLoop);
          return;
        }

        if (st.phase === 'mixing') {
          const elapsed = now - st.mixWallStartTs;
          const u = Math.max(0, Math.min(1, elapsed / st.transMs));

          if (!st.bStarted && u >= st.entryU) {
            this._startDeckBForMix(st);
          }

          // Self-healing watchdog: if Deck B somehow stayed paused right after trigger (e.g., WebKit micro-buffer),
          // automatically re-kick play() so Deck B NEVER drops silent!
          if (st.bStarted && this.decks.b.audio.paused && !this.decks.b.audio.ended && !this.decks.b.audio.error) {
            if (now - st.bKickAttemptTs > 260) {
              st.bKickAttemptTs = now;
              this._safePlay('b', 0);
            }
          }

          const frame = interpolateKeyframes(st.plan.automation_keyframes, u);

          const ch1Moving = Math.abs(frame.ch1 - st.prevCh1) > 0.002;
          const ch2Moving = Math.abs(frame.ch2 - st.prevCh2) > 0.002;
          st.prevCh1 = frame.ch1;
          st.prevCh2 = frame.ch2;

          this.xfader = frame.xfader;
          this._setChannelFader('a', frame.ch1, ch1Moving);
          this._setChannelFader('b', frame.ch2, ch2Moving);

          if (st.bassSwapOpt) {
            this._setEq('a', 'low', frame.a_low);
            this._setEq('b', 'low', frame.b_low);
          } else {
            this._setEq('a', 'low', 0);
            this._setEq('b', 'low', 0);
          }
          this._setEq('a', 'mid', frame.a_mid);
          this._setEq('a', 'high', frame.a_high);
          this._setEq('b', 'mid', frame.b_mid);
          this._setEq('b', 'high', frame.b_high);

          this._setFilter('a', frame.a_filter);
          this._setFilter('b', frame.b_filter);
          this._setEcho('a', frame.a_echo);
          this._setEcho('b', frame.b_echo);

          // Throttled WebKit-safe Tempo Fader riding during playback
          let activeTempoLabel = '';
          if (st.bpmSyncOpt && st.tempoMode === 'dual_ramp' && Math.abs(st.targetRateB - 1.0) > 0.001) {
            const rt = frame.ramp_t || 0;
            const curRateA = lerp(1.0, st.targetRateARamp, rt);
            const curRateB = lerp(st.targetRateB, 1.0, rt);
            const ramping = rt > 0.01 && rt < 0.99;
            this._setPitch('a', curRateA, { riding: ramping, badgeText: ramping ? '推速中' : (rt >= 0.99 ? '达标' : '锁拍') });
            this._setPitch('b', curRateB, { riding: ramping, badgeText: ramping ? '推速中' : (rt >= 0.99 ? '原速' : '锁拍') });
            if (ramping) activeTempoLabel = `双推Tempo→${st.plan.bpm_sync.bpm_b.toFixed(1)}`;
          } else if (st.bpmSyncOpt && st.bStarted && st.tempoMode === 'match_b_then_restore' && Math.abs(st.targetRateB - 1.0) > 0.001) {
            if (u > 0.85) {
              const g = (u - 0.85) / 0.15;
              this._setPitch('b', lerp(st.targetRateB, 1.0, g), { riding: true, badgeText: '回原速' });
              activeTempoLabel = 'B推回原速';
            } else {
              this._setPitch('b', st.targetRateB, { riding: false, badgeText: '锁拍', uiOnly: true });
            }
          }

          const steps = st.plan.coach_steps || [];
          let activeStepIndex = steps.length - 1;
          for (let i = 0; i < steps.length; i++) {
            if (u >= steps[i].u_start && u <= steps[i].u_end + 0.001) {
              activeStepIndex = i;
              break;
            }
          }

          const curBar = Math.min(st.plan.transition_bars, Math.floor(u * st.plan.transition_bars) + 1);
          if (this.callbacks.onMixProgress) {
            this.callbacks.onMixProgress({
              phase: 'mixing',
              u,
              currentBar: curBar,
              totalBars: st.plan.transition_bars,
              activeStepIndex,
              activeTempoLabel,
              frame,
              plan: st.plan
            });
          }

          if (u < 1) {
            this.autoMixAnim = requestAnimationFrame(runLoop);
          } else {
            st.phase = 'done';
            this.autoMixAnim = null;
            this.activeMixState = null;
            this._clearRidingHighlights();

            this.xfader = 0.5;
            this._setChannelFader('a', 0.0, false);
            this._setChannelFader('b', 1.0, false);
            this._setEq('b', 'low', 0);
            this._setEq('b', 'mid', 0);
            this._setEq('b', 'high', 0);
            this._setFilter('b', 0);
            this._setEcho('b', 0);
            // Keep Deck B locked at Target Master BPM when in locked_target or tempo_shift_in!
            if (st.tempoMode === 'locked_target' || st.tempoMode === 'tempo_shift_in') {
              this._setPitch('b', st.targetRateB, { forceAudio: true, badgeText: '定速' });
            } else if (st.tempoMode === 'tempo_shift_out') {
              this._setPitch('b', 1.0, { forceAudio: true, badgeText: '变速段' });
            } else {
              this._setPitch('b', 1.0, { forceAudio: true });
            }

            // Guarantee Deck B stays playing cleanly after transition ends
            if (this.decks.b.audio.paused && !this.decks.b.audio.ended) {
              this._safePlay('b', 1);
            }

            this._setEcho('a', 0);
            const doneSeq = runSeq;
            this._postEchoTimer = setTimeout(() => {
              if (doneSeq !== this._mixRunSeq) return;
              this.decks.a.audio.pause();
              this._resetDeckFx('a');
            }, 1400);

            if (this.callbacks.onMixProgress) {
              this.callbacks.onMixProgress({
                phase: 'done',
                u: 1,
                currentBar: st.plan.transition_bars,
                totalBars: st.plan.transition_bars,
                activeStepIndex: (st.plan.coach_steps || []).length - 1,
                plan: st.plan
              });
            }

            if (this.setAutoMixQueue) {
              this._setNextTimer = setTimeout(() => {
                if (!this.setAutoMixQueue || doneSeq !== this._mixRunSeq) return;
                this.setAutoMixIndex += 1;
                if (this.setAutoMixIndex < this.setAutoMixQueue.length - 1) {
                  this._playSetStep();
                } else {
                  this.setAutoMixQueue = null;
                  this._updateSetAutoMixBtn();
                }
              }, 7000);
            }
          }
        }
      };

      this.autoMixAnim = requestAnimationFrame(runLoop);
      return mixPlan;
    }

    _startDeckBForMix(st) {
      st.bStarted = true;
      st.bKickAttemptTs = performance.now();
      const frame0 = interpolateKeyframes(st.plan.automation_keyframes, st.entryU);

      // IMPORTANT for WebKit: Do NOT re-assign `currentTime` if already parked at cueSecB!
      // Re-assigning `currentTime` right before `play()` triggers an async re-seek that aborts/mutes playback.
      if (Math.abs((this.decks.b.audio.currentTime || 0) - st.cueSecB) > 0.12) {
        try {
          this.decks.b.audio.currentTime = st.cueSecB;
        } catch {}
      }

      const badgeB = st.tempoMode === 'locked_target' || st.tempoMode === 'tempo_shift_in'
        ? '定速'
        : (st.tempoMode === 'tempo_shift_out' ? '变速段' : (Math.abs(st.targetRateB - 1.0) > 0.001 ? '锁拍' : ''));
      this._setPitch('b', st.targetRateB, {
        riding: false,
        badgeText: badgeB,
        forceAudio: Math.abs(this.decks.b.appliedAudioRate - st.targetRateB) > 0.001
      });
      if (st.bassSwapOpt) this._setEq('b', 'low', frame0.b_low);
      this._setEq('b', 'mid', frame0.b_mid);
      this._setEq('b', 'high', frame0.b_high);
      this._setFilter('b', frame0.b_filter);
      this._setEcho('b', frame0.b_echo);
      this._setChannelFader('b', frame0.ch2, false);
      this._safePlay('b', 2);
    }

    startSetAutoMix(orderedTracks) {
      const playable = (orderedTracks || []).filter((t) => t && t.file_path);
      if (playable.length < 2) {
        if (playable.length === 1) {
          this.loadTrack('a', playable[0], { autoPlay: true });
        }
        return false;
      }
      this.stopAutoMix();
      this.setAutoMixQueue = playable;
      this.setAutoMixIndex = 0;
      this._updateSetAutoMixBtn();
      this._playSetStep();
      return true;
    }

    async _playSetStep() {
      if (!this.setAutoMixQueue || this.setAutoMixIndex >= this.setAutoMixQueue.length - 1) {
        this.stopAutoMix();
        return;
      }
      const curTrack = this.setAutoMixQueue[this.setAutoMixIndex];
      const nextTrack = this.setAutoMixQueue[this.setAutoMixIndex + 1];
      try {
        await this.auditionPairTransition(curTrack, nextTrack, { keepQueue: true });
      } catch (e) {
        console.error('Set AutoMix step failed:', e);
        this.stopAutoMix();
      }
    }

    _stopActiveMixOnly() {
      if (this.autoMixAnim) {
        cancelAnimationFrame(this.autoMixAnim);
        this.autoMixAnim = null;
      }
      if (this._postEchoTimer) {
        clearTimeout(this._postEchoTimer);
        this._postEchoTimer = null;
      }
      if (this._setNextTimer) {
        clearTimeout(this._setNextTimer);
        this._setNextTimer = null;
      }
      this.activeMixState = null;
      this._clearRidingHighlights();
    }

    stopAutoMix() {
      this._mixRunSeq += 1;
      this._stopActiveMixOnly();
      this.setAutoMixQueue = null;
      this._updateSetAutoMixBtn();
      this._setEcho('a', 0);
      this._setEcho('b', 0);
      if (this.callbacks.onMixProgress && this.currentPlan) {
        this.callbacks.onMixProgress({ phase: 'idle', u: 0, currentBar: 0, totalBars: this.currentPlan.transition_bars, activeStepIndex: -1, plan: this.currentPlan });
      }
    }

    _updateSetAutoMixBtn() {
      const btn = document.getElementById('btn-automix-set');
      if (btn) {
        btn.classList.toggle('emerald', Boolean(this.setAutoMixQueue));
      }
    }

    _renderDeckMeta(key) {
      const d = this.decks[key];
      const t = d.track;
      const bpmEl = document.getElementById(`deck-${key}-bpm`);
      const keyEl = document.getElementById(`deck-${key}-key`);
      if (bpmEl) {
        const eff = t?.bpm ? (Number(t.bpm) * d.rate).toFixed(1) : '--';
        bpmEl.textContent = `${eff} BPM`;
      }
      if (keyEl) {
        keyEl.textContent = t?.camelot || '--';
      }
    }

    _renderDeckFull(key) {
      const d = this.decks[key];
      const t = d.track;
      const titleEl = document.getElementById(`deck-${key}-title`);
      const metaEl = document.getElementById(`deck-${key}-meta`);
      const platterEl = document.getElementById(`deck-${key}-platter`);
      if (titleEl) titleEl.textContent = t ? `${t.artist} - ${t.title}` : '—';
      if (metaEl) {
        const styleTag = t?.edm_style ? ` · ${t.edm_style.toUpperCase()}` : '';
        const stemTag = d.stemMode === 'instrumental' ? ' · 🔇 去人声伴奏' : (d.stemMode === 'vocals' ? ' · 🎤 纯人声' : (t?.stems_ready ? ' · 4-STEM就绪' : ''));
        metaEl.textContent = t ? `${t.file_name || ''} · ${t.sample_rate || 44100}Hz / ${t.sample_depth || 16}bit${styleTag}${stemTag}` : '就绪 · 等待载入整曲';
      }
      this._renderDeckStemUi(key);
      if (platterEl) {
        if (t && t.artwork_file) {
          const artSrc = t.artwork_file.startsWith('http') ? t.artwork_file : `/api/artwork/${encodeURIComponent(t.artwork_file)}`;
          platterEl.style.backgroundImage = `url('${artSrc}')`;
        } else {
          platterEl.style.backgroundImage = '';
        }
      }
      this._renderDeckMeta(key);

      const canvas = document.getElementById(`deck-${key}-canvas`);
      const dur = Number.isFinite(d.audio.duration) && d.audio.duration > 0 ? d.audio.duration : (t?.duration || 0);
      drawThreeBandWaveform(
        canvas,
        t?.waveform_ui || [],
        t
          ? {
              trackId: t.id,
              bpm: t.bpm,
              first_beat_ms: t.first_beat_ms,
              duration: dur,
              phrases: t.phrases || [],
              drops: t.drop_profile?.drops || [],
              vocalWindows: t.mix_profile?.vocal_windows_ms || [],
              mixZone: d.mixZone
            }
          : null
      );
      this._renderDeckCues(key);

      const phraseEl = document.getElementById(`deck-${key}-phrases`);
      if (phraseEl) {
        phraseEl.innerHTML = renderPhraseRibbonHtml(t?.phrases || [], dur);
        phraseEl.querySelectorAll('.phrase-seg').forEach((seg) => {
          seg.addEventListener('click', () => {
            if (!d.track) return;
            const ms = Number(seg.getAttribute('data-phrase-ms') || 0);
            this._ensureGraph(key);
            d.audio.currentTime = Math.max(0, ms / 1000);
            if (d.audio.paused) this._safePlay(key);
          });
        });
      }
    }

    _renderDeckCues(key) {
      const d = this.decks[key];
      const cues = d.track?.cues || [];
      const dur = Number.isFinite(d.audio.duration) && d.audio.duration > 0 ? d.audio.duration : (d.track?.duration || 1);
      const flagsEl = document.getElementById(`deck-${key}-cue-flags`);
      if (flagsEl) {
        flagsEl.innerHTML = cues
          .filter((c) => Number(c.hot_cue) >= 1 && Number(c.hot_cue) <= 4)
          .map((c) => {
            const slot = Number(c.hot_cue);
            const pct = Math.max(0, Math.min(100, ((Number(c.time_ms) || 0) / 1000 / dur) * 100));
            const label = ['A', 'B', 'C', 'D'][slot - 1];
            const col = CUE_COLORS[slot - 1];
            return `<span class="cue-flag" style="left:${pct.toFixed(2)}%;background:${col};">${label}</span>`;
          })
          .join('');
      }
      const padsWrap = document.getElementById(`deck-${key}-cues`);
      if (padsWrap) {
        padsWrap.querySelectorAll('.cue-pad').forEach((pad) => {
          const slot = Number(pad.getAttribute('data-slot'));
          const hit = cues.find((c) => Number(c.hot_cue) === slot);
          pad.classList.toggle('set', Boolean(hit));
          pad.title = hit
            ? `Hot Cue ${['A', 'B', 'C', 'D'][slot - 1]}: ${formatTime(hit.time_ms / 1000)} (${hit.comment || 'Cue'}) — 点击跳转 / 右键清除`
            : `点击将当前播放位置设为 Hot Cue ${['A', 'B', 'C', 'D'][slot - 1]}`;
        });
      }
    }

    async _saveDeckCues(key) {
      const t = this.decks[key].track;
      if (!t) return;
      this._renderDeckCues(key);
      if (this.callbacks.onCuesUpdated) {
        await this.callbacks.onCuesUpdated(t.id, t.cues || []);
      }
    }

    _bindUi() {
      ['a', 'b'].forEach((key) => {
        const d = this.decks[key];
        const playBtn = document.getElementById(`deck-${key}-play`);
        const backBtn = document.getElementById(`deck-${key}-back`);
        const fwdBtn = document.getElementById(`deck-${key}-fwd`);
        const setCueBtn = document.getElementById(`deck-${key}-set-cue`);
        const wfWrap = document.getElementById(`deck-${key}-wf-wrap`);

        if (playBtn) {
          playBtn.addEventListener('click', (e) => {
            e.preventDefault();
            this.togglePlay(key);
          });
        }
        const stemsWrap = document.getElementById(`deck-${key}-stems`);
        if (stemsWrap) {
          stemsWrap.querySelectorAll('.stem-btn').forEach((btn) => {
            btn.addEventListener('click', (e) => {
              e.preventDefault();
              const mode = btn.getAttribute('data-stem') || 'full';
              this.setDeckStemMode(key, mode);
            });
          });
        }
        if (backBtn) {
          backBtn.addEventListener('click', () => {
            if (!d.track) return;
            d.audio.currentTime = Math.max(0, (d.audio.currentTime || 0) - 10);
          });
        }
        if (fwdBtn) {
          fwdBtn.addEventListener('click', () => {
            if (!d.track) return;
            const dur = Number.isFinite(d.audio.duration) ? d.audio.duration : 0;
            d.audio.currentTime = Math.min(dur, (d.audio.currentTime || 0) + 10);
          });
        }
        if (wfWrap) {
          wfWrap.addEventListener('click', (e) => {
            if (!d.track || !Number.isFinite(d.audio.duration) || d.audio.duration <= 0) return;
            const rect = wfWrap.getBoundingClientRect();
            const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
            d.audio.currentTime = ratio * d.audio.duration;
          });
        }
        if (setCueBtn) {
          setCueBtn.addEventListener('click', async () => {
            if (!d.track) return;
            d.track.cues = Array.isArray(d.track.cues) ? [...d.track.cues] : [];
            const used = new Set(d.track.cues.map((c) => Number(c.hot_cue)));
            let slot = 1;
            while (used.has(slot) && slot <= 4) slot++;
            if (slot > 4) slot = 4;
            d.track.cues = d.track.cues.filter((c) => Number(c.hot_cue) !== slot);
            d.track.cues.push({
              hot_cue: slot,
              type: 'cue',
              time_ms: Math.round((d.audio.currentTime || 0) * 1000),
              comment: `Cue ${['A', 'B', 'C', 'D'][slot - 1]}`
            });
            await this._saveDeckCues(key);
          });
        }

        const padsWrap = document.getElementById(`deck-${key}-cues`);
        if (padsWrap) {
          padsWrap.querySelectorAll('.cue-pad').forEach((pad) => {
            pad.addEventListener('click', async () => {
              if (!d.track) return;
              const slot = Number(pad.getAttribute('data-slot'));
              d.track.cues = Array.isArray(d.track.cues) ? [...d.track.cues] : [];
              const hit = d.track.cues.find((c) => Number(c.hot_cue) === slot);
              if (hit) {
                this._ensureGraph(key);
                d.audio.currentTime = Math.max(0, (Number(hit.time_ms) || 0) / 1000);
                if (d.audio.paused) this._safePlay(key);
              } else {
                d.track.cues.push({
                  hot_cue: slot,
                  type: 'cue',
                  time_ms: Math.round((d.audio.currentTime || 0) * 1000),
                  comment: `Cue ${['A', 'B', 'C', 'D'][slot - 1]}`
                });
                await this._saveDeckCues(key);
              }
            });
            pad.addEventListener('contextmenu', async (e) => {
              e.preventDefault();
              if (!d.track) return;
              const slot = Number(pad.getAttribute('data-slot'));
              d.track.cues = (d.track.cues || []).filter((c) => Number(c.hot_cue) !== slot);
              await this._saveDeckCues(key);
            });
          });
        }

        ['low', 'mid', 'high'].forEach((band) => {
          const sl = document.getElementById(`deck-${key}-eq-${band}`);
          if (sl) {
            sl.addEventListener('input', () => {
              this._ensureGraph(key);
              this._setEq(key, band, parseFloat(sl.value));
            });
            sl.addEventListener('dblclick', () => this._setEq(key, band, 0));
          }
        });

        const fltEl = document.getElementById(`deck-${key}-filter`);
        if (fltEl) {
          fltEl.addEventListener('input', () => {
            this._ensureGraph(key);
            this._setFilter(key, parseFloat(fltEl.value));
          });
          fltEl.addEventListener('dblclick', () => this._setFilter(key, 0));
        }

        const pitchEl = document.getElementById(`deck-${key}-pitch`);
        if (pitchEl) {
          pitchEl.addEventListener('input', () => this._setPitch(key, parseFloat(pitchEl.value), { forceAudio: true }));
          pitchEl.addEventListener('dblclick', () => this._setPitch(key, 1.0, { forceAudio: true }));
        }

        const chEl = document.getElementById(`ch-${key}-fader`);
        if (chEl) {
          chEl.addEventListener('input', () => {
            this._ensureGraph(key);
            this._setChannelFader(key, parseFloat(chEl.value), false);
          });
          chEl.addEventListener('dblclick', () => this._setChannelFader(key, 1.0, false));
        }
      });

      const xfader = document.getElementById('xfader-slider');
      if (xfader) {
        xfader.addEventListener('input', () => {
          this.xfader = parseFloat(xfader.value);
          this._applyMixerGains();
        });
        xfader.addEventListener('dblclick', () => {
          this.xfader = 0.5;
          this._applyMixerGains();
        });
      }

      const mixPairBtn = document.getElementById('btn-automix-pair');
      if (mixPairBtn) {
        mixPairBtn.addEventListener('click', () => {
          if (this.decks.a.track && this.decks.b.track) {
            const curTech = this.callbacks.getSelectedTechnique ? this.callbacks.getSelectedTechnique() : 'auto';
            this.auditionPairTransition(this.decks.a.track, this.decks.b.track, { technique: curTech }).catch(() => {});
          }
        });
      }
    }

    // ========================================================
    // Tactile Keyboard DJ Controls & Metronome / Phase Scopes
    // ========================================================
    togglePlay(key = 'a') {
      const d = this.decks[key];
      if (!d || !d.track) return false;
      // Manual play/pause immediately releases any running auto-mix automation so user always has control
      if (this.activeMixState) {
        this._mixRunSeq += 1;
        this._stopActiveMixOnly();
      }
      this._ensureGraph(key);
      const playBtn = document.getElementById(`deck-${key}-play`);
      if (d.audio.paused || d.audio.ended) {
        if (d.audio.ended || (Number.isFinite(d.audio.duration) && d.audio.duration > 1 && d.audio.currentTime >= d.audio.duration - 0.15)) {
          try { d.audio.currentTime = 0; } catch {}
        }
        // If channel was faded down to 0% after an auto-mix, bring it back up so Play is immediately audible
        if (d.chFader < 0.05) {
          this._setChannelFader(key, 1.0, false);
        }
        if (key === 'a' && this.xfader > 0.92) { this.xfader = 0.5; this._applyMixerGains(); }
        if (key === 'b' && this.xfader < 0.08) { this.xfader = 0.5; this._applyMixerGains(); }
        if (playBtn && playBtn.textContent !== '❚❚') playBtn.textContent = '❚❚';
        this._safePlay(key);
      } else {
        d.audio.pause();
        if (playBtn && playBtn.textContent !== '▶') playBtn.textContent = '▶';
      }
      return true;
    }

    triggerHotCue(key, slot) {
      const d = this.decks[key];
      if (!d || !d.track) return false;
      const hit = (d.track.cues || []).find((c) => Number(c.hot_cue) === Number(slot));
      if (!hit) return false;
      this._ensureGraph(key);
      d.audio.currentTime = Math.max(0, (Number(hit.time_ms) || 0) / 1000);
      if (d.audio.paused) this._safePlay(key);
      return true;
    }

    instantBassSwap() {
      this._ensureGraph('a');
      this._ensureGraph('b');
      const lowA = Number(document.getElementById('deck-a-eq-low')?.value || 0);
      const lowB = Number(document.getElementById('deck-b-eq-low')?.value || 0);
      // Swap whichever deck currently owns the sub-bass
      if (lowA >= lowB) {
        this._setEq('a', 'low', -24);
        this._setEq('b', 'low', 0);
        return 'B';
      }
      this._setEq('a', 'low', 0);
      this._setEq('b', 'low', -24);
      return 'A';
    }

    nudgeCrossfader(delta) {
      this.xfader = Math.max(0, Math.min(1, this.xfader + delta));
      this._applyMixerGains();
    }

    centerCrossfader() {
      this.xfader = 0.5;
      this._applyMixerGains();
    }

    setMetronomeEnabled(enabled) {
      this.metronomeEnabled = Boolean(enabled);
      this._lastMetroBeat = -9999;
      if (this.metronomeEnabled) this._ensureGraph('a');
    }

    _playMetronomeClick(isDownbeat) {
      if (!this.ctx || this.ctx.state !== 'running') return;
      try {
        const now = this.ctx.currentTime;
        const osc = this.ctx.createOscillator();
        const gain = this.ctx.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(isDownbeat ? 1480 : 880, now);
        gain.gain.setValueAtTime(isDownbeat ? 0.24 : 0.14, now);
        gain.gain.exponentialRampToValueAtTime(0.0008, now + 0.045);
        osc.connect(gain);
        gain.connect(this.ctx.destination);
        osc.start(now);
        osc.stop(now + 0.05);
      } catch {}
    }

    _tickMetronome() {
      if (!this.metronomeEnabled) return;
      const d = this.decks.a;
      if (!d.track || d.audio.paused || d.audio.ended) {
        this._lastMetroBeat = -9999;
        return;
      }
      const bpm = Number(d.track.bpm) || 0;
      if (bpm < 40) return;
      const beatMs = 60000.0 / bpm;
      const firstMs = Number(d.track.first_beat_ms) || 0;
      const curMs = (d.audio.currentTime || 0) * 1000.0;
      if (curMs < firstMs - 20) return;
      const beatIdx = Math.floor((curMs - firstMs) / beatMs);
      if (beatIdx !== this._lastMetroBeat) {
        const prev = this._lastMetroBeat;
        this._lastMetroBeat = beatIdx;
        if (prev !== -9999 && Math.abs(beatIdx - prev) <= 2) {
          this._playMetronomeClick(((beatIdx % 4) + 4) % 4 === 0);
        }
      }
    }

    _ensureHdWaveform(track, audioUrl, deckKey = null) {
      if (!track || !track.id || !audioUrl) return;
      const cache = global.__DJ_HD_WAVE_CACHE__;
      if (cache.has(track.id) || this._hdDecodeInFlight.has(track.id)) return;
      this._hdDecodeInFlight.add(track.id);

      (async () => {
        try {
          const resp = await fetch(audioUrl);
          if (!resp.ok) return;
          const arrBuf = await resp.arrayBuffer();
          const AudioCtx = global.AudioContext || global.webkitAudioContext;
          const tmpCtx = new AudioCtx();
          let audioBuf = null;
          try {
            audioBuf = await tmpCtx.decodeAudioData(arrBuf);
          } finally {
            tmpCtx.close().catch(() => {});
          }
          if (!audioBuf || !audioBuf.length) return;
          const ch0 = audioBuf.getChannelData(0);
          const hd = extractHdThreeBandFromPcm(ch0, audioBuf.sampleRate, 120);
          if (!hd) return;

          // Keep LRU cache bounded (max 14 tracks ~ 700 KB total)
          if (cache.size >= 14) {
            const oldestKey = cache.keys().next().value;
            if (oldestKey) cache.delete(oldestKey);
          }
          cache.set(track.id, hd);

          // Upgrade overview waveform if track had legacy low-res 180 bins
          if (!Array.isArray(track.waveform_ui) || track.waveform_ui.length < 400) {
            track.waveform_ui = downsampleHdToOverview(hd, 1200);
          }
          if (deckKey && this.decks[deckKey]?.track?.id === track.id) {
            this._renderDeckFull(deckKey);
          }
        } catch {
          // Non-fatal: overview fallback remains active
        } finally {
          this._hdDecodeInFlight.delete(track.id);
        }
      })();
    }

    _drawScrollingTrackLane(ctx, w, track, curSec, durSec, yTop, laneH, windowSec, laneLabel, accentColor) {
      const midY = yTop + laneH * 0.5;
      const halfWin = windowSec * 0.5;
      const tStart = curSec - halfWin;
      const tEnd = curSec + halfWin;

      // Subtle lane background & crisp 1px centerline
      ctx.fillStyle = 'rgba(255,255,255,0.02)';
      ctx.fillRect(0, yTop, w, laneH);
      ctx.fillStyle = 'rgba(255,255,255,0.08)';
      ctx.fillRect(0, Math.floor(midY) + 0.5, w, 0.8);

      if (!track || durSec <= 0.5) {
        ctx.fillStyle = '#4b5563';
        ctx.font = 'bold 10px -apple-system, sans-serif';
        ctx.fillText(`${laneLabel} · 未载入`, 8, yTop + 14);
        return;
      }

      // Draw crisp 1px-per-column 3-band waveform (prefers 120 cols/sec HD buffer!)
      const hd = global.__DJ_HD_WAVE_CACHE__ ? global.__DJ_HD_WAVE_CACHE__.get(track.id) : null;
      const cols = Math.max(1, Math.floor(w));
      const secPerPx = windowSec / cols;

      if (hd && hd.nCols > 0) {
        const fps = hd.fps;
        const data = hd.data;
        const maxCol = hd.nCols - 1;
        for (let px = 0; px < cols; px++) {
          const t0 = tStart + px * secPerPx;
          if (t0 + secPerPx < 0 || t0 > durSec) continue;
          const c0 = Math.max(0, Math.floor(t0 * fps));
          const c1 = Math.min(maxCol, Math.max(c0, Math.floor((t0 + secPerPx) * fps)));
          let mL = 0, mM = 0, mH = 0;
          for (let c = c0; c <= c1; c++) {
            const o = c * 3;
            if (data[o] > mL) mL = data[o];
            if (data[o + 1] > mM) mM = data[o + 1];
            if (data[o + 2] > mH) mH = data[o + 2];
          }
          const hL = Math.max(0.8, (mL / 255) * (laneH * 0.45));
          const hM = Math.max(0.6, (mM / 255) * (laneH * 0.35));
          const hH = Math.max(0.5, (mH / 255) * (laneH * 0.22));
          ctx.fillStyle = 'rgba(37, 145, 255, 0.92)';
          ctx.fillRect(px, midY - hL, 1, hL * 2);
          ctx.fillStyle = 'rgba(245, 158, 11, 0.84)';
          ctx.fillRect(px, midY - hM, 1, hM * 2);
          ctx.fillStyle = 'rgba(241, 245, 249, 0.92)';
          ctx.fillRect(px, midY - hH, 1, hH * 2);
        }
      } else {
        const wf = Array.isArray(track.waveform_ui) ? track.waveform_ui : [];
        if (wf.length > 1) {
          for (let px = 0; px < cols; px += 1.5) {
            const t = tStart + px * secPerPx;
            if (t < 0 || t > durSec) continue;
            const fIdx = (t / durSec) * (wf.length - 1);
            const i0 = Math.floor(fIdx);
            const i1 = Math.min(wf.length - 1, i0 + 1);
            const frac = fIdx - i0;
            const a = wf[i0] || [0, 0, 0];
            const b = wf[i1] || [0, 0, 0];
            const low = (a[0] + (b[0] - a[0]) * frac) / 100;
            const mid = (a[1] + (b[1] - a[1]) * frac) / 100;
            const high = (a[2] + (b[2] - a[2]) * frac) / 100;

            const hL = Math.max(0.8, low * (laneH * 0.45));
            const hM = Math.max(0.6, mid * (laneH * 0.35));
            const hH = Math.max(0.5, high * (laneH * 0.22));
            ctx.fillStyle = 'rgba(37, 145, 255, 0.9)';
            ctx.fillRect(px, midY - hL, 1.15, hL * 2);
            ctx.fillStyle = 'rgba(245, 158, 11, 0.8)';
            ctx.fillRect(px, midY - hM, 1.15, hM * 2);
            ctx.fillStyle = 'rgba(241, 245, 249, 0.88)';
            ctx.fillRect(px, midY - hH, 1.15, hH * 2);
          }
        }
      }

      // Draw pixel-sharp scrolling Beatgrid ticks (Red = Bar X.1 downbeat, White = Beats 2/3/4)
      const bpm = Number(track.bpm) || 0;
      if (bpm >= 40) {
        const beatSec = 60.0 / bpm;
        const firstSec = (Number(track.first_beat_ms) || 0) / 1000.0;
        const firstBeatIdx = Math.max(0, Math.floor((tStart - firstSec) / beatSec));
        const lastBeatIdx = Math.ceil((tEnd - firstSec) / beatSec);
        for (let bi = firstBeatIdx; bi <= lastBeatIdx; bi++) {
          const bt = firstSec + bi * beatSec;
          if (bt < 0 || bt > durSec) continue;
          const x = Math.round(((bt - tStart) / windowSec) * w) + 0.5;
          const isBar = bi % 4 === 0;
          const isPhrase = bi % 16 === 0;
          ctx.fillStyle = isBar ? (isPhrase ? '#f97316' : '#f43f5e') : 'rgba(255, 255, 255, 0.32)';
          ctx.fillRect(x, yTop, isBar ? 1.5 : 1, isBar ? laneH : 7);
          if (!isBar) ctx.fillRect(x, yTop + laneH - 7, 1, 7);
          if (isBar && laneH >= 30) {
            ctx.fillStyle = isPhrase ? '#fdba74' : 'rgba(244, 63, 94, 0.95)';
            ctx.font = 'bold 8.5px -apple-system, sans-serif';
            ctx.fillText(`${Math.floor(bi / 4) + 1}`, x + 3, yTop + 9);
          }
        }
      }

      // Lane badge
      ctx.fillStyle = 'rgba(6, 7, 9, 0.82)';
      ctx.fillRect(4, yTop + laneH - 15, 44, 13);
      ctx.fillStyle = accentColor;
      ctx.font = 'bold 9px -apple-system, sans-serif';
      ctx.fillText(laneLabel, 8, yTop + laneH - 5);
    }

    _renderPhaseScope() {
      const strip = document.getElementById('mix-coach-strip');
      const canvas = document.getElementById('phase-scope-canvas');
      if (!strip || !canvas || !strip.classList.contains('visible')) return;
      const synced = syncCanvasDpr(canvas);
      if (!synced) return;
      const { ctx, w, h } = synced;
      ctx.clearRect(0, 0, w, h);

      const dA = this.decks.a;
      const dB = this.decks.b;
      const curA = Number.isFinite(dA.audio.currentTime) ? dA.audio.currentTime : 0;
      const curB = Number.isFinite(dB.audio.currentTime) ? dB.audio.currentTime : 0;
      const durA = Number.isFinite(dA.audio.duration) && dA.audio.duration > 0 ? dA.audio.duration : (dA.track?.duration || 0);
      const durB = Number.isFinite(dB.audio.duration) && dB.audio.duration > 0 ? dB.audio.duration : (dB.track?.duration || 0);

      // Scale window speed inversely with playbackRate so visual beat spacing matches when synced!
      const winA = 6.5 * (dA.rate || 1.0);
      const winB = 6.5 * (dB.rate || 1.0);
      const halfH = Math.floor(h / 2) - 1;

      this._drawScrollingTrackLane(ctx, w, dA.track, curA, durA, 0, halfH, winA, 'DECK A', '#38bdf8');
      ctx.fillStyle = 'rgba(255,255,255,0.14)';
      ctx.fillRect(0, halfH, w, 1.5);
      this._drawScrollingTrackLane(ctx, w, dB.track, curB, durB, halfH + 2, h - halfH - 2, winB, 'DECK B', '#2dd4bf');

      // Center Pioneer fixed playhead line (pixel-crisp)
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(Math.round(w / 2) - 0.5, 0, 1.5, h);

      // Live Beat Phase Lock Readout (throttled & smoothed so it never jitters or reflows)
      const lockEl = document.getElementById('phase-lock-pill');
      if (lockEl) {
        const nowTs = performance.now();
        if (!this._lastPhaseUiTs || nowTs - this._lastPhaseUiTs >= 110) {
          this._lastPhaseUiTs = nowTs;
          const aPlaying = Boolean(dA.track?.bpm && !dA.audio.paused && !dA.audio.ended);
          const bPlaying = Boolean(dB.track?.bpm && !dB.audio.paused && !dB.audio.ended);

          let nextText = 'PHASE METER · 上下双轨对拍';
          let nextLocked = false;

          if (aPlaying && bPlaying) {
            // audio.currentTime advances in original track seconds, so divide by track beat duration (60 / bpm).
            const trackBeatA = 60.0 / Number(dA.track.bpm);
            const trackBeatB = 60.0 / Number(dB.track.bpm);
            const pA = (((curA - (Number(dA.track.first_beat_ms) || 0) / 1000) / trackBeatA) % 1 + 1) % 1;
            const pB = (((curB - (Number(dB.track.first_beat_ms) || 0) / 1000) / trackBeatB) % 1 + 1) % 1;
            let diff = pB - pA;
            if (diff > 0.5) diff -= 1;
            if (diff < -0.5) diff += 1;
            // Convert beat phase offset to real wall-clock milliseconds using Deck A's live beat duration
            const wallBeatMsA = (60.0 / (Number(dA.track.bpm) * (dA.rate || 1.0))) * 1000.0;
            const rawMs = diff * wallBeatMsA;
            // Gentle smoothing (reset if wrapped across +/- half beat)
            if (this._smoothPhaseMs == null || Math.abs(rawMs - this._smoothPhaseMs) > wallBeatMsA * 0.35) {
              this._smoothPhaseMs = rawMs;
            } else {
              this._smoothPhaseMs = this._smoothPhaseMs * 0.65 + rawMs * 0.35;
            }
            const diffMs = Math.round(this._smoothPhaseMs);
            // Hysteresis prevents rapid locked/unlocked flickering right on the threshold
            nextLocked = this._phaseWasLocked ? Math.abs(diffMs) <= 36 : Math.abs(diffMs) <= 25;
            this._phaseWasLocked = nextLocked;
            const sign = diffMs >= 0 ? '+' : '';
            nextText = nextLocked ? `PHASE LOCKED (${sign}${diffMs}ms)` : `PHASE OFFSET ${sign}${diffMs}ms`;
          } else {
            this._smoothPhaseMs = null;
            this._phaseWasLocked = false;
            if (aPlaying && dB.track) nextText = 'DECK A 播放 · B 待命锁拍';
            else if (bPlaying && dA.track) nextText = 'DECK B 播放 · A 暂停';
          }

          if (lockEl.textContent !== nextText) lockEl.textContent = nextText;
          lockEl.classList.toggle('locked', nextLocked);
        }
      }
    }

    _renderGridZoomScope() {
      const modal = document.getElementById('modal-grid');
      const canvas = document.getElementById('grid-zoom-canvas');
      if (!modal || !canvas || !modal.classList.contains('visible')) return;
      const synced = syncCanvasDpr(canvas);
      if (!synced) return;
      const { ctx, w, h } = synced;
      const d = this.decks.a;
      ctx.clearRect(0, 0, w, h);
      const cur = Number.isFinite(d.audio.currentTime) ? d.audio.currentTime : 0;
      const dur = Number.isFinite(d.audio.duration) && d.audio.duration > 0 ? d.audio.duration : (d.track?.duration || 0);
      this._drawScrollingTrackLane(ctx, w, d.track, cur, dur, 0, h, 5.0, '4x ZOOM', '#f97316');
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(Math.round(w / 2) - 0.5, 0, 1.5, h);
    }

    _startRaf() {
      const tick = () => {
        ['a', 'b'].forEach((key) => {
          const d = this.decks[key];
          const el = document.getElementById(`deck-${key}`);
          const playBtn = document.getElementById(`deck-${key}-play`);
          const timeEl = document.getElementById(`deck-${key}-time`);
          const ph = document.getElementById(`deck-${key}-playhead`);
          const playing = Boolean(d.track && !d.audio.paused && !d.audio.ended);
          if (el) el.classList.toggle('playing', playing);
          const nextIcon = playing ? '❚❚' : '▶';
          // Only mutate textContent on actual state transitions — 60fps textContent writes destroy TextNodes and drop clicks in Safari/WebKit!
          if (playBtn && playBtn.textContent !== nextIcon) playBtn.textContent = nextIcon;
          const cur = Number.isFinite(d.audio.currentTime) ? d.audio.currentTime : 0;
          const dur = Number.isFinite(d.audio.duration) && d.audio.duration > 0 ? d.audio.duration : (d.track?.duration || 0);
          const nextTime = `${formatTime(cur)} / ${formatTime(dur)}`;
          if (timeEl && timeEl.textContent !== nextTime) timeEl.textContent = nextTime;
          if (ph) {
            const pct = dur > 0 ? Math.max(0, Math.min(100, (cur / dur) * 100)) : 0;
            ph.style.left = `${pct.toFixed(2)}%`;
          }
        });
        this._tickMetronome();
        this._renderPhaseScope();
        this._renderGridZoomScope();
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }
  }

  global.DjUsbMixer = {
    DjMixer,
    drawThreeBandWaveform,
    renderPhraseRibbonHtml,
    formatTime
  };
})(window);
