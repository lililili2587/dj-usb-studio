"""Plan B: Local Demucs v4 (htdemucs) 4-Stem Separation Engine for DJ USB Studio.

Runs 100% locally in an ISOLATED child Python subprocess (`python -m backend.stem_engine --worker`)
so Apple Metal (MPS) / CUDA / PyTorch native assertions or GPU memory spikes can NEVER crash
the main FastAPI desktop server, and 100% of GPU memory is reclaimed immediately after separation.

If MPS/CUDA ever aborts (e.g. concurrent Metal GPU pressure from Ollama), the engine automatically
falls back to a clean CPU child subprocess so separation completes reliably without error.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from .audio_dsp import _classify_timbre_mood, find_ffmpeg
from .db import STEMS_CACHE_DIR, ensure_data_dirs

_MODEL_NAME: str = "htdemucs"
_CACHED_STATUS: Optional[Dict[str, Any]] = None


def get_stem_engine_status() -> Dict[str, Any]:
    """Check whether local PyTorch + Demucs v4 is available without keeping PyTorch loaded in server memory."""
    global _CACHED_STATUS
    if _CACHED_STATUS is not None:
        return dict(_CACHED_STATUS)

    has_torch = importlib.util.find_spec("torch") is not None
    has_demucs = importlib.util.find_spec("demucs") is not None
    if not (has_torch and has_demucs):
        missing = []
        if not has_torch:
            missing.append("torch")
        if not has_demucs:
            missing.append("demucs")
        _CACHED_STATUS = {
            "available": False,
            "device": "none",
            "device_label": "未安装 Demucs",
            "model": _MODEL_NAME,
            "missing": missing,
            "install_hint": "pip install demucs",
        }
        return dict(_CACHED_STATUS)

    device = "cpu"
    device_label = "CPU"
    try:
        # Lightweight probe in a short subprocess so main FastAPI process stays lean & Metal-free
        probe = subprocess.run(
            [
                sys.executable,
                "-c",
                "import torch, json; "
                "d = 'mps' if (hasattr(torch.backends,'mps') and torch.backends.mps.is_available()) "
                "else ('cuda' if torch.cuda.is_available() else 'cpu'); "
                "lbl = 'Apple Metal GPU (MPS)' if d=='mps' else (f'NVIDIA CUDA ({torch.cuda.get_device_name(0)})' if d=='cuda' else 'CPU'); "
                "print(json.dumps({'device': d, 'device_label': lbl}))",
            ],
            capture_output=True,
            text=True,
            timeout=12,
        )
        if probe.returncode == 0 and probe.stdout.strip():
            info = json.loads(probe.stdout.strip().splitlines()[-1])
            device = str(info.get("device") or "cpu")
            device_label = str(info.get("device_label") or "CPU")
    except Exception:
        pass

    _CACHED_STATUS = {
        "available": True,
        "device": device,
        "device_label": device_label,
        "model": _MODEL_NAME,
        "missing": [],
        "install_hint": "",
    }
    return dict(_CACHED_STATUS)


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
    return raw[: n_frames * 2].reshape(n_frames, 2).T.copy()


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

        step_w = max(1, int(sr * 0.25))
        if len(v_seg) >= step_w * 2:
            n_sub = len(v_seg) // step_w
            sub_rms = np.sqrt(np.mean(v_seg[: n_sub * step_w].reshape(n_sub, step_w) ** 2, axis=1) + 1e-12)
            v_active_cov = float(np.mean(sub_rms > max(0.012, f_rms * 0.14)))
        else:
            v_active_cov = 1.0 if v_rms > max(0.012, f_rms * 0.14) else 0.0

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
        v_rel_track = blk["v_rms"] / max(0.022, p90_f * 0.42)
        v_rel_self = blk["v_rms"] / p92_v
        v_score = float(np.clip((0.58 * v_rel_track + 0.42 * v_rel_self) * (0.28 + 0.72 * blk["v_cov"]), 0.0, 1.0))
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
        "model": _MODEL_NAME,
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


def _run_separation_in_this_process(
    file_path: str,
    track_id: str,
    stems_dir: Path,
    bpm: float,
    first_beat_ms: int,
    save_audio: bool,
    device: str,
    existing_timbre: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Executed ONLY inside the isolated child worker subprocess (main thread)."""
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    t_start = time.time()
    model = get_model(_MODEL_NAME)
    model.to(device)
    model.eval()
    sr = int(getattr(model, "samplerate", 44100) or 44100)

    stereo = _decode_stereo_pcm(file_path, sr=sr)
    duration_sec = stereo.shape[1] / float(sr)

    wav = torch.from_numpy(stereo).unsqueeze(0).to(device)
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

    src_names = list(getattr(model, "sources", ["drums", "bass", "other", "vocals"]))
    stems_np = sources[0].detach().cpu().numpy()
    stem_map = {sname: stems_np[idx] for idx, sname in enumerate(src_names)}

    drums = stem_map["drums"]
    bass = stem_map["bass"]
    other = stem_map["other"]
    vocals = stem_map["vocals"]
    instrumental = drums + bass + other

    out_dir = stems_dir / Path(track_id).name
    if save_audio:
        _encode_stereo_m4a(instrumental, sr, out_dir / "instrumental.m4a", bitrate="192k")
        _encode_stereo_m4a(vocals, sr, out_dir / "vocals.m4a", bitrate="192k")

    mix_profile = compute_mix_profile_from_stems(
        drums=drums,
        bass=bass,
        other=other,
        vocals=vocals,
        sr=sr,
        bpm=bpm,
        first_beat_ms=first_beat_ms,
        duration_sec=duration_sec,
        existing_timbre=existing_timbre,
    )

    return {
        "ok": True,
        "track_id": track_id,
        "device": device,
        "elapsed_sec": round(time.time() - t_start, 2),
        "stems_ready": bool(save_audio and (out_dir / "instrumental.m4a").is_file() and (out_dir / "vocals.m4a").is_file()),
        "mix_profile": mix_profile,
    }


def _invoke_worker_subprocess(payload: Dict[str, Any], device: str, timeout: float = 420.0) -> Dict[str, Any]:
    """Spawn isolated `python -m backend.stem_engine --worker` so native GPU crashes can NEVER take down the server."""
    project_root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory() as td:
        req_file = Path(td) / "req.json"
        res_file = Path(td) / "res.json"
        req_payload = {**payload, "device": device}
        req_file.write_text(json.dumps(req_payload, ensure_ascii=False), encoding="utf-8")

        env = os.environ.copy()
        env["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"
        env["OMP_NUM_THREADS"] = str(max(2, min(8, (os.cpu_count() or 4))))

        proc = subprocess.run(
            [sys.executable, "-m", "backend.stem_engine", "--worker", str(req_file), str(res_file)],
            cwd=str(project_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if proc.returncode != 0 or not res_file.is_file():
            err_tail = (proc.stderr or proc.stdout or "").strip()[-320:]
            raise RuntimeError(f"Demucs worker ({device}) exited with code {proc.returncode}: {err_tail}")
        return json.loads(res_file.read_text(encoding="utf-8"))


def separate_track_stems(
    track: Dict[str, Any],
    save_audio: bool = True,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Run local Demucs v4 separation in an isolated subprocess with automatic GPU -> CPU crash fallback."""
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
    existing_timbre = (track.get("mix_profile") or {}).get("timbre") if isinstance(track.get("mix_profile"), dict) else None

    payload = {
        "file_path": file_path,
        "track_id": str(track["id"]),
        "stems_dir": str(STEMS_CACHE_DIR),
        "bpm": float(track.get("bpm") or 120.0),
        "first_beat_ms": int(track.get("first_beat_ms") or 0),
        "save_audio": bool(save_audio),
        "existing_timbre": existing_timbre,
    }

    preferred = status["device"]
    devices_to_try = [preferred, "cpu"] if preferred in ("mps", "cuda") else ["cpu"]
    last_err: Optional[Exception] = None

    for idx, dev in enumerate(devices_to_try):
        if progress_cb:
            if idx == 0:
                progress_cb(f"独立进程四分轨中（{status['device_label'] if dev == preferred else 'CPU'}）…")
            else:
                progress_cb("GPU 显存/Metal 繁忙，自动切换 CPU 稳定分轨中…")
        try:
            return _invoke_worker_subprocess(payload, device=dev)
        except Exception as exc:
            last_err = exc
            continue

    raise RuntimeError(f"Demucs 分轨失败：{last_err}")


def _cli_worker_main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", nargs=2, metavar=("REQ_JSON", "RES_JSON"))
    args = parser.parse_args()
    if not args.worker:
        return
    req_path, res_path = Path(args.worker[0]), Path(args.worker[1])
    req = json.loads(req_path.read_text(encoding="utf-8"))
    out = _run_separation_in_this_process(
        file_path=str(req["file_path"]),
        track_id=str(req["track_id"]),
        stems_dir=Path(req["stems_dir"]),
        bpm=float(req.get("bpm") or 120.0),
        first_beat_ms=int(req.get("first_beat_ms") or 0),
        save_audio=bool(req.get("save_audio", True)),
        device=str(req.get("device") or "cpu"),
        existing_timbre=req.get("existing_timbre"),
    )
    res_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    _cli_worker_main()
