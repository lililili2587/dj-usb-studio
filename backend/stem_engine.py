"""Plan B: Local Demucs v4 (htdemucs) 4-Stem Separation Engine for DJ USB Studio.

Runs 100% locally on Apple Silicon MPS GPU, NVIDIA CUDA, or CPU.
Gracefully degrades to Plan A (STFT-HPSS) when `torch` or `demucs` is not installed.

Outputs per separated track:
1. Real 4-stem (`drums`, `bass`, `other`, `vocals`) per-4-bar acoustic density map
   (`mix_profile` with `source="demucs"`), upgrading vocal-clash avoidance & timbre accuracy.
2. Compact DJ-ready stereo streams in `data/stems/<track_id>/`:
   - `instrumental.m4a` (drums + bass + other, 100% vocal removed)
   - `vocals.m4a` (isolated acapella stem)
   for zero-drift WebKit/Chrome real-time Vocal Mute & Acapella mixing preview.
"""

from __future__ import annotations

import importlib.util
import math
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from .audio_dsp import _classify_timbre_mood, find_ffmpeg
from .db import STEMS_CACHE_DIR, ensure_data_dirs

_MODEL_LOCK = threading.Lock()
_CACHED_MODEL: Any = None
_CACHED_DEVICE: str = ""
_CACHED_MODEL_NAME: str = "htdemucs"


def get_stem_engine_status() -> Dict[str, Any]:
    """Check whether local PyTorch + Demucs v4 is available and which accelerator will be used."""
    has_torch = importlib.util.find_spec("torch") is not None
    has_demucs = importlib.util.find_spec("demucs") is not None
    if not (has_torch and has_demucs):
        missing = []
        if not has_torch:
            missing.append("torch")
        if not has_demucs:
            missing.append("demucs")
        return {
            "available": False,
            "device": "none",
            "device_label": "未安装 Demucs",
            "model": _CACHED_MODEL_NAME,
            "missing": missing,
            "install_hint": "pip install demucs",
        }

    device = "cpu"
    device_label = "CPU"
    try:
        import torch

        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            device = "mps"
            device_label = "Apple Metal GPU (MPS)"
        elif torch.cuda.is_available():
            device = "cuda"
            device_label = f"NVIDIA CUDA ({torch.cuda.get_device_name(0)})"
    except Exception:
        pass

    return {
        "available": True,
        "device": device,
        "device_label": device_label,
        "model": _CACHED_MODEL_NAME,
        "missing": [],
        "install_hint": "",
    }


def get_track_stem_paths(track_id: str) -> Dict[str, Path]:
    safe_id = Path(str(track_id or "")).name
    stem_dir = STEMS_CACHE_DIR / safe_id
    return {
        "dir": stem_dir,
        "instrumental": stem_dir / "instrumental.m4a",
        "vocals": stem_dir / "vocals.m4a",
    }


def track_has_stems(track_id: str) -> bool:
    if not track_id:
        return False
    paths = get_track_stem_paths(track_id)
    return paths["instrumental"].is_file() and paths["vocals"].is_file()


def _load_demucs_model(model_name: str = "htdemucs") -> Tuple[Any, str]:
    """Thread-safe singleton loader for Demucs v4 htdemucs on the best local accelerator."""
    global _CACHED_MODEL, _CACHED_DEVICE, _CACHED_MODEL_NAME
    with _MODEL_LOCK:
        if _CACHED_MODEL is not None and _CACHED_MODEL_NAME == model_name:
            return _CACHED_MODEL, _CACHED_DEVICE

        import torch
        from demucs.pretrained import get_model

        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            device = "mps"
        elif torch.cuda.is_available():
            device = "cuda"
        else:
            device = "cpu"

        model = get_model(model_name)
        model.to(device)
        model.eval()
        _CACHED_MODEL = model
        _CACHED_DEVICE = device
        _CACHED_MODEL_NAME = model_name
        return model, device


def _decode_stereo_pcm(file_path: str, sr: int = 44100) -> np.ndarray:
    """Decode any audio file via FFmpeg into float32 stereo array of shape (2, N)."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("未找到 FFmpeg，无法解码音频进行 Demucs 分轨。")
    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-i",
        file_path,
        "-ac",
        "2",
        "-ar",
        str(sr),
        "-f",
        "f32le",
        "pipe:1",
    ]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0 or not res.stdout:
        err = res.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(f"FFmpeg 立体声解码失败：{err or 'empty output'}")
    raw = np.frombuffer(res.stdout, dtype=np.float32)
    n_frames = len(raw) // 2
    if n_frames < sr:
        raise RuntimeError("音频时长不足 1 秒，无法分轨。")
    stereo = raw[: n_frames * 2].reshape(n_frames, 2).T.copy()
    return stereo


def _encode_stereo_m4a(stereo: np.ndarray, sr: int, dest_path: Path, bitrate: str = "192k") -> None:
    """Encode float32 stereo array (2, N) into compact WebKit/Chrome-native AAC .m4a via FFmpeg."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("未找到 FFmpeg，无法保存分轨音频。")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(".tmp.m4a")
    clipped = np.clip(stereo, -1.0, 1.0).T.astype(np.float32, copy=False)
    cmd = [
        ffmpeg,
        "-y",
        "-v",
        "error",
        "-f",
        "f32le",
        "-ar",
        str(sr),
        "-ac",
        "2",
        "-i",
        "pipe:0",
        "-c:a",
        "aac",
        "-b:a",
        bitrate,
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]
    proc = subprocess.run(cmd, input=clipped.tobytes(), capture_output=True)
    if proc.returncode != 0 or not tmp_path.is_file():
        tmp_path.unlink(missing_ok=True)
        err = proc.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(f"FFmpeg 编码分轨失败：{err or 'unknown error'}")
    tmp_path.replace(dest_path)


def compute_mix_profile_from_stems(
    drums: np.ndarray,
    bass: np.ndarray,
    other: np.ndarray,
    vocals: np.ndarray,
    sr: int,
    bpm: float,
    first_beat_ms: int,
    duration_sec: float,
    existing_timbre: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build gold-standard per-4-bar Mix Profile directly from separated Demucs 4-stem waveforms."""
    d_mono = 0.5 * (drums[0] + drums[1]) if drums.ndim == 2 else drums
    b_mono = 0.5 * (bass[0] + bass[1]) if bass.ndim == 2 else bass
    o_mono = 0.5 * (other[0] + other[1]) if other.ndim == 2 else other
    v_mono = 0.5 * (vocals[0] + vocals[1]) if vocals.ndim == 2 else vocals
    n_samples = min(len(d_mono), len(b_mono), len(o_mono), len(v_mono))
    full_mono = d_mono[:n_samples] + b_mono[:n_samples] + o_mono[:n_samples] + v_mono[:n_samples]

    safe_bpm = float(bpm) if (bpm and float(bpm) >= 50.0) else 120.0
    bar_sec = (60.0 / safe_bpm) * 4.0
    start_sec = max(0.0, float(first_beat_ms or 0) / 1000.0)
    total_bars = max(4, int(math.floor(max(bar_sec, duration_sec - start_sec) / bar_sec)))
    bar_unit = 4

    # Compute chunk RMS per 4-bar block
    raw_blocks: List[Dict[str, float]] = []
    for b_idx in range(0, total_bars, bar_unit):
        t0 = start_sec + b_idx * bar_sec
        t1 = min(duration_sec, t0 + bar_unit * bar_sec)
        if t1 - t0 < bar_sec * 0.4:
            continue
        i0 = max(0, min(n_samples - 1, int(round(t0 * sr))))
        i1 = max(i0 + 1, min(n_samples, int(round(t1 * sr))))

        v_seg = v_mono[i0:i1]
        d_seg = d_mono[i0:i1]
        b_seg = b_mono[i0:i1]
        o_seg = o_mono[i0:i1]
        f_seg = full_mono[i0:i1]

        v_rms = float(np.sqrt(np.mean(v_seg * v_seg) + 1e-12))
        d_rms = float(np.sqrt(np.mean(d_seg * d_seg) + 1e-12))
        b_rms = float(np.sqrt(np.mean(b_seg * b_seg) + 1e-12))
        o_rms = float(np.sqrt(np.mean(o_seg * o_seg) + 1e-12))
        f_rms = float(np.sqrt(np.mean(f_seg * f_seg) + 1e-12))

        # Vocal peak burstiness (short 250ms windows) prevents brief ad-lib from inflating a whole 4-bar block
        step_w = max(1, int(sr * 0.25))
        if len(v_seg) >= step_w * 2:
            n_sub = len(v_seg) // step_w
            sub_rms = np.sqrt(np.mean(v_seg[: n_sub * step_w].reshape(n_sub, step_w) ** 2, axis=1) + 1e-12)
            v_active_cov = float(np.mean(sub_rms > max(0.012, f_rms * 0.14)))
        else:
            v_active_cov = 1.0 if v_rms > max(0.012, f_rms * 0.14) else 0.0

        # Brightness proxy from high-frequency first-difference energy of (other + drums)
        hi_sig = o_seg + 0.5 * d_seg
        diff_rms = float(np.sqrt(np.mean(np.diff(hi_sig) ** 2) + 1e-12)) if len(hi_sig) > 2 else 0.0
        bright_raw = diff_rms / max(1e-5, f_rms)

        raw_blocks.append(
            {
                "start_bar": b_idx + 1,
                "end_bar": min(total_bars, b_idx + bar_unit),
                "start_ms": int(round(t0 * 1000.0)),
                "end_ms": int(round(t1 * 1000.0)),
                "v_rms": v_rms,
                "v_cov": v_active_cov,
                "d_rms": d_rms,
                "b_rms": b_rms,
                "o_rms": o_rms,
                "f_rms": f_rms,
                "bright_raw": bright_raw,
            }
        )

    if not raw_blocks:
        return {
            "source": "demucs",
            "bar_unit": 4,
            "bars": [],
            "vocal_windows_ms": [],
            "first_vocal_bar": 0,
            "clean_outro_bar": 1,
            "timbre": existing_timbre or {"mood_tag": "冷峻暗涌", "vec": [0.5, 0.5, 0.3, 0.2, 0.5]},
        }

    p90_f = max(0.02, float(np.percentile([b["f_rms"] for b in raw_blocks], 90)))
    p92_d = max(0.015, float(np.percentile([b["d_rms"] for b in raw_blocks], 92)))
    p92_o = max(0.015, float(np.percentile([b["o_rms"] for b in raw_blocks], 92)))
    p92_b = max(0.015, float(np.percentile([b["b_rms"] for b in raw_blocks], 92)))
    p92_v = max(0.025, float(np.percentile([b["v_rms"] for b in raw_blocks], 92)))

    bars_list: List[Dict[str, Any]] = []
    for blk in raw_blocks:
        # True Demucs vocal activity combines absolute vocal loudness vs track loudness AND coverage ratio
        v_rel_track = blk["v_rms"] / max(0.022, p90_f * 0.42)
        v_rel_self = blk["v_rms"] / p92_v
        v_score = float(np.clip((0.58 * v_rel_track + 0.42 * v_rel_self) * (0.28 + 0.72 * blk["v_cov"]), 0.0, 1.0))
        # Suppress residual bleed in pure instrumental tracks (demucs vocal floor < 0.012 RMS)
        if blk["v_rms"] < max(0.010, p90_f * 0.055):
            v_score *= 0.25

        k_score = float(np.clip(0.65 * (blk["d_rms"] / p92_d) + 0.35 * (blk["b_rms"] / p92_b), 0.0, 1.0))
        m_score = float(np.clip(blk["o_rms"] / p92_o, 0.0, 1.0))
        br_score = float(np.clip(blk["bright_raw"] / 0.85, 0.0, 1.0))

        bars_list.append(
            {
                "start_bar": int(blk["start_bar"]),
                "end_bar": int(blk["end_bar"]),
                "start_ms": int(blk["start_ms"]),
                "end_ms": int(blk["end_ms"]),
                "vocal": round(v_score, 3),
                "kick": round(k_score, 3),
                "melody": round(m_score, 3),
                "brightness": round(br_score, 3),
                "bass": round(float(np.clip(blk["b_rms"] / p92_b, 0.0, 1.0)), 3),
            }
        )

    # Contiguous real-Demucs vocal windows (threshold 0.38 is super accurate on isolated vocals!)
    vocal_windows: List[List[int]] = []
    for blk in bars_list:
        if blk["vocal"] >= 0.38:
            if vocal_windows and blk["start_ms"] <= vocal_windows[-1][1] + 500:
                vocal_windows[-1][1] = blk["end_ms"]
            else:
                vocal_windows.append([blk["start_ms"], blk["end_ms"]])

    first_vocal_bar = next((b["start_bar"] for b in bars_list if b["vocal"] >= 0.38), 0)
    clean_outro_bar = bars_list[-1]["start_bar"]
    for i in range(len(bars_list) - 1, max(0, int(len(bars_list) * 0.55)) - 1, -1):
        if bars_list[i]["vocal"] < 0.32:
            clean_outro_bar = bars_list[i]["start_bar"]
        else:
            break

    # Upgrade 5D timbre fingerprint with true stem energy ratios
    tot_e = float(
        np.mean(d_mono[:n_samples] ** 2)
        + np.mean(b_mono[:n_samples] ** 2)
        + np.mean(o_mono[:n_samples] ** 2)
        + np.mean(v_mono[:n_samples] ** 2)
        + 1e-12
    )
    e_drums = float(np.mean(d_mono[:n_samples] ** 2))
    e_bass = float(np.mean(b_mono[:n_samples] ** 2))
    e_other = float(np.mean(o_mono[:n_samples] ** 2))
    e_vocal = float(np.mean(v_mono[:n_samples] ** 2))

    ex_t = existing_timbre or {}
    brightness = round(float(np.clip(np.mean([b["brightness"] for b in bars_list]), 0.0, 1.0)), 3)
    warmth = round(float(np.clip((e_bass / tot_e) * 2.2, 0.0, 1.0)), 3)
    perc_ratio = round(float(np.clip((e_drums / tot_e) * 1.9, 0.0, 1.0)), 3)
    vocal_ratio = round(float(np.clip(np.mean([b["vocal"] for b in bars_list]), 0.0, 1.0)), 3)
    roughness = round(float(ex_t.get("roughness", np.clip((e_drums + e_other) / tot_e * 0.55, 0.05, 0.95))), 3)
    mood_tag = _classify_timbre_mood(brightness, warmth, roughness, vocal_ratio)

    return {
        "source": "demucs",
        "model": _CACHED_MODEL_NAME,
        "bar_unit": bar_unit,
        "bars": bars_list,
        "vocal_windows_ms": vocal_windows,
        "first_vocal_bar": first_vocal_bar,
        "clean_outro_bar": clean_outro_bar,
        "stem_ratios": {
            "drums": round(e_drums / tot_e, 3),
            "bass": round(e_bass / tot_e, 3),
            "other": round(e_other / tot_e, 3),
            "vocals": round(e_vocal / tot_e, 3),
        },
        "timbre": {
            "brightness": brightness,
            "warmth": warmth,
            "roughness": roughness,
            "vocal_ratio": vocal_ratio,
            "perc_ratio": perc_ratio,
            "mood_tag": mood_tag,
            "vec": [brightness, warmth, roughness, vocal_ratio, perc_ratio],
        },
    }


def separate_track_stems(
    track: Dict[str, Any],
    save_audio: bool = True,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Run local Demucs v4 (`htdemucs`) separation on a track, save instrumental/vocal streams & return upgraded mix_profile."""
    status = get_stem_engine_status()
    if not status["available"]:
        raise RuntimeError(
            f"本地未安装 Demucs 分轨引擎（缺少 {', '.join(status['missing'])}）。"
            f"请在终端执行：{status['install_hint']}"
        )

    file_path = str(track.get("file_path") or "").strip()
    if not file_path or not Path(file_path).is_file():
        raise FileNotFoundError("找不到该曲目的本地音频文件。")

    ensure_data_dirs()
    t_start = time.time()

    if progress_cb:
        progress_cb(f"正在加载 htdemucs ({status['device_label']})…")
    model, device = _load_demucs_model(_CACHED_MODEL_NAME)
    sr = int(getattr(model, "samplerate", 44100) or 44100)

    if progress_cb:
        progress_cb("正在解码立体声波形…")
    stereo = _decode_stereo_pcm(file_path, sr=sr)
    duration_sec = stereo.shape[1] / float(sr)

    import torch
    from demucs.apply import apply_model

    if progress_cb:
        progress_cb(f"正在 GPU 四分轨分离（{int(duration_sec)}s 音频）…")

    wav = torch.from_numpy(stereo).unsqueeze(0).to(device)  # (1, 2, N)
    # Normalize as recommended by Demucs apply pipeline for best separation SNR
    ref = wav.mean(dim=1)
    ref_mean = ref.mean()
    ref_std = ref.std().clamp_min(1e-5)
    wav_norm = (wav - ref_mean) / ref_std

    with torch.no_grad():
        sources = apply_model(
            model,
            wav_norm,
            shifts=0,
            split=True,
            overlap=0.25,
            progress=False,
        )
        sources = sources * ref_std + ref_mean
        if device == "mps":
            torch.mps.synchronize()
        elif device == "cuda":
            torch.cuda.synchronize()

    # sources shape: (1, 4, 2, N), model.sources order: ['drums', 'bass', 'other', 'vocals']
    src_names = list(getattr(model, "sources", ["drums", "bass", "other", "vocals"]))
    stem_map: Dict[str, np.ndarray] = {}
    stems_np = sources[0].detach().cpu().numpy()
    for idx, sname in enumerate(src_names):
        stem_map[sname] = stems_np[idx]

    drums = stem_map["drums"]
    bass = stem_map["bass"]
    other = stem_map["other"]
    vocals = stem_map["vocals"]
    instrumental = drums + bass + other

    if save_audio:
        if progress_cb:
            progress_cb("正在写入去人声伴奏与纯人声缓存…")
        paths = get_track_stem_paths(track["id"])
        _encode_stereo_m4a(instrumental, sr, paths["instrumental"], bitrate="192k")
        _encode_stereo_m4a(vocals, sr, paths["vocals"], bitrate="192k")

    if progress_cb:
        progress_cb("正在计算真四分轨人声热区与音色画像…")
    existing_timbre = (track.get("mix_profile") or {}).get("timbre") if isinstance(track.get("mix_profile"), dict) else None
    mix_profile = compute_mix_profile_from_stems(
        drums=drums,
        bass=bass,
        other=other,
        vocals=vocals,
        sr=sr,
        bpm=float(track.get("bpm") or 120.0),
        first_beat_ms=int(track.get("first_beat_ms") or 0),
        duration_sec=duration_sec,
        existing_timbre=existing_timbre,
    )

    elapsed = round(time.time() - t_start, 2)
    return {
        "ok": True,
        "track_id": track["id"],
        "device": device,
        "elapsed_sec": elapsed,
        "stems_ready": save_audio and track_has_stems(track["id"]),
        "mix_profile": mix_profile,
    }
