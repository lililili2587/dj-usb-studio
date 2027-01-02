"""Full-track local audio DSP, metadata extraction, fuzzy matching, and XDJ-RX3 format sanitizer."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy import ndimage, signal

try:
    import mutagen
    from mutagen.id3 import ID3
    from mutagen.flac import FLAC
    from mutagen.mp4 import MP4
except Exception:
    mutagen = None  # type: ignore

from .db import ARTWORK_CACHE_DIR, ensure_data_dirs

AUDIO_EXTENSIONS = {
    ".wav", ".aiff", ".aif", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wma"
}

# Krumhansl-Schmuckler pitch class profiles (C..B)
_MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=np.float64)
_MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=np.float64)
_MAJOR_PROFILE -= _MAJOR_PROFILE.mean()
_MINOR_PROFILE -= _MINOR_PROFILE.mean()
_MAJOR_PROFILE /= np.linalg.norm(_MAJOR_PROFILE)
_MINOR_PROFILE /= np.linalg.norm(_MINOR_PROFILE)

_PITCH_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

# Camelot mapping (pitch_class 0..11, is_major) -> (camelot, musical_key)
_CAMELOT_MAJOR = ["8B", "3B", "10B", "5B", "12B", "7B", "2B", "9B", "4B", "11B", "6B", "1B"]
_CAMELOT_MINOR = ["5A", "12A", "7A", "2A", "9A", "4A", "11A", "6A", "1A", "8A", "3A", "10A"]

CAMELOT_TO_KEY: Dict[str, str] = {}
for _i in range(12):
    CAMELOT_TO_KEY[_CAMELOT_MAJOR[_i]] = f"{_PITCH_NAMES[_i]} maj"
    CAMELOT_TO_KEY[_CAMELOT_MINOR[_i]] = f"{_PITCH_NAMES[_i]} min"


def find_ffmpeg() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def find_ffprobe() -> str:
    return shutil.which("ffprobe") or "ffprobe"


def probe_audio_file(file_path: str) -> Dict[str, Any]:
    """Extract technical audio stream info via ffprobe + rich tags/artwork via mutagen."""
    p = Path(file_path)
    st = p.stat()
    info: Dict[str, Any] = {
        "file_path": str(p),
        "file_name": p.name,
        "file_size": st.st_size,
        "file_mtime": st.st_mtime,
        "codec": p.suffix.lstrip(".").lower(),
        "sample_rate": 44100,
        "sample_depth": 16,
        "bitrate": 320,
        "duration": 0.0,
        "title": "",
        "artist": "",
        "album": "",
        "genre": "",
        "label": "",
        "year": 0,
        "comment": "",
        "bpm": 0.0,
        "camelot": "",
        "musical_key": "",
        "artwork_file": "",
    }

    # 1. ffprobe technical specs
    try:
        cmd = [
            find_ffprobe(),
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            str(p),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if res.returncode == 0 and res.stdout:
            data = json.loads(res.stdout)
            fmt = data.get("format") or {}
            if fmt.get("duration"):
                info["duration"] = float(fmt["duration"])
            if fmt.get("bit_rate"):
                info["bitrate"] = max(32, int(round(float(fmt["bit_rate"]) / 1000.0)))

            tags = {k.lower(): str(v) for k, v in (fmt.get("tags") or {}).items()}
            info["title"] = tags.get("title", "").strip()
            info["artist"] = tags.get("artist", "").strip()
            info["album"] = tags.get("album", "").strip()
            info["genre"] = tags.get("genre", "").strip()
            info["label"] = tags.get("publisher", tags.get("label", "")).strip()
            info["comment"] = tags.get("comment", "").strip()
            year_raw = tags.get("date", tags.get("year", ""))
            m_year = re.search(r"\b(19\d{2}|20\d{2})\b", year_raw)
            if m_year:
                info["year"] = int(m_year.group(1))
            if tags.get("tbpm") or tags.get("bpm"):
                try:
                    b_val = float(re.sub(r"[^\d.]", "", tags.get("bpm") or tags.get("tbpm") or ""))
                    if 40 <= b_val <= 240:
                        info["bpm"] = round(b_val, 2)
                except Exception:
                    pass

            for stream in data.get("streams") or []:
                if stream.get("codec_type") == "audio":
                    info["codec"] = str(stream.get("codec_name") or info["codec"]).lower()
                    if stream.get("sample_rate"):
                        info["sample_rate"] = int(stream["sample_rate"])
                    bps = stream.get("bits_per_raw_sample") or stream.get("bits_per_sample")
                    if bps and int(bps) > 0:
                        info["sample_depth"] = int(bps)
                    elif "s24" in str(stream.get("sample_fmt", "")) or "24" in info["codec"]:
                        info["sample_depth"] = 24
                    elif "f32" in str(stream.get("sample_fmt", "")) or "flt" in str(stream.get("sample_fmt", "")):
                        info["sample_depth"] = 32
                    if stream.get("bit_rate"):
                        info["bitrate"] = max(32, int(round(float(stream["bit_rate"]) / 1000.0)))
                    break
    except Exception:
        pass

    # 2. Extract embedded artwork via mutagen (cached by file hash)
    if mutagen is not None:
        try:
            art_bytes = _extract_artwork_bytes(str(p))
            if art_bytes:
                ensure_data_dirs()
                art_hash = hashlib.md5(art_bytes).hexdigest()[:16]
                art_name = f"{art_hash}.jpg"
                art_dest = ARTWORK_CACHE_DIR / art_name
                if not art_dest.exists():
                    _save_resized_jpeg(art_bytes, art_dest, size=320)
                if art_dest.exists():
                    info["artwork_file"] = art_name
        except Exception:
            pass

    # 3. Fallback title/artist from filename ("Artist - Title.ext")
    if not info["title"]:
        stem = re.sub(r"^\s*(?:\d{1,2}\s*[-.)]\s*|[A-Da-d]\d\s*[-.)]\s*)", "", p.stem).strip()
        if " - " in stem:
            parts = stem.split(" - ", 1)
            if not info["artist"]:
                info["artist"] = parts[0].strip()
            info["title"] = parts[1].strip()
        else:
            info["title"] = stem or p.stem
    if not info["artist"]:
        info["artist"] = "Unknown Artist"

    return info


def _extract_artwork_bytes(file_path: str) -> Optional[bytes]:
    audio = mutagen.File(file_path)
    if audio is None:
        return None
    # ID3 (MP3 / AIFF / WAV)
    if hasattr(audio, "tags") and audio.tags is not None:
        for key in list(audio.tags.keys()):
            if str(key).startswith("APIC"):
                apic = audio.tags[key]
                if getattr(apic, "data", None):
                    return bytes(apic.data)
        if "covr" in audio.tags and audio.tags["covr"]:
            return bytes(audio.tags["covr"][0])
    # FLAC pictures
    if hasattr(audio, "pictures") and audio.pictures:
        return bytes(audio.pictures[0].data)
    return None


def _save_resized_jpeg(raw_bytes: bytes, out_path: Path, size: int = 320) -> None:
    try:
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        im.thumbnail((size, size), Image.Resampling.LANCZOS)
        im.save(out_path, format="JPEG", quality=88)
    except Exception:
        out_path.write_bytes(raw_bytes)


def check_xdj_rx3_compatibility(track_info: Dict[str, Any]) -> Tuple[bool, str]:
    """Check if audio file is 100% natively playable on Pioneer XDJ-RX3 without E-8305 errors."""
    ext = Path(track_info.get("file_name") or track_info.get("file_path") or "").suffix.lower()
    codec = str(track_info.get("codec") or "").lower()
    sr = int(track_info.get("sample_rate") or 44100)
    depth = int(track_info.get("sample_depth") or 16)

    if codec == "alac":
        return False, "ALAC not supported on XDJ-RX3 (will convert to WAV)"
    if ext in (".ogg", ".opus", ".wma"):
        return False, f"{ext.upper()} not supported on XDJ-RX3 (will convert to WAV)"
    if ext in (".wav", ".aiff", ".aif", ".flac"):
        if sr not in (44100, 48000):
            return False, f"Sample rate {sr}Hz unsupported on XDJ-RX3 (will resample to 44.1kHz WAV)"
        if depth not in (16, 24) or "f32" in codec or "f64" in codec or "flt" in codec:
            return False, f"Bit depth {depth}-bit ({codec}) causes E-8305 on XDJ-RX3 (will convert to 16-bit WAV)"
        return True, "Native XDJ-RX3 lossless"
    if ext == ".mp3" and ("mp3" in codec or codec == ""):
        if sr not in (44100, 48000, 32000):
            return False, f"MP3 sample rate {sr}Hz unsupported (will convert to 44.1kHz WAV)"
        return True, "Native XDJ-RX3 MP3"
    if ext in (".m4a", ".aac") and "aac" in codec:
        if sr not in (44100, 48000):
            return False, f"AAC sample rate {sr}Hz unsupported (will convert to 44.1kHz WAV)"
        return True, "Native XDJ-RX3 AAC"
    return False, f"Format {ext}/{codec} requires conversion to XDJ-RX3 16-bit 44.1kHz WAV"


def transcode_for_xdj_rx3(src_path: str, dst_path: Path, bit_depth: int = 16) -> Path:
    """Losslessly convert incompatible audio to rock-solid XDJ-RX3 44.1kHz PCM WAV."""
    dst_wav = dst_path.with_suffix(".wav")
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    pcm_codec = "pcm_s24le" if bit_depth >= 24 else "pcm_s16le"
    cmd = [
        find_ffmpeg(),
        "-y",
        "-v", "error",
        "-i", str(src_path),
        "-vn",
        "-ar", "44100",
        "-ac", "2",
        "-c:a", pcm_codec,
        str(dst_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg conversion failed: {res.stderr.strip()}")
    return dst_wav


def shift_camelot_key(camelot: str, semitones: int) -> Tuple[str, str]:
    """Shift a Camelot code (e.g. '8A') by N semitones (+1 st = +7 hours on Camelot circle)."""
    m = re.match(r"^\s*(\d{1,2})\s*([ABab])\s*$", str(camelot or ""))
    if not m:
        return "", ""
    num = int(m.group(1))
    letter = m.group(2).upper()
    if num < 1 or num > 12:
        return "", ""
    semi = int(round(semitones))
    new_num = ((num - 1 + (semi * 7)) % 12 + 12) % 12 + 1
    new_cam = f"{new_num}{letter}"
    return new_cam, CAMELOT_TO_KEY.get(new_cam, "")


def render_transposed_audio(
    src_path: str,
    dst_path: Path,
    semitones: int,
    mode: str = "preserve_tempo",
    bit_depth: int = 16,
) -> Path:
    """Render a full-track transposed XDJ-RX3-native 44.1kHz PCM WAV using FFmpeg.

    - preserve_tempo: pitch-shift by exact semitones while preserving original BPM & duration.
    - varispeed: turntable pitch-shift (zero time-stretch artifacts; BPM scales by 2^(st/12)).
    """
    semi = max(-6, min(6, int(round(semitones))))
    if semi == 0:
        raise ValueError("semitones must be non-zero to render transposed audio")

    ratio = 2.0 ** (semi / 12.0)
    inv_ratio = 1.0 / ratio
    base_sr = 44100
    shifted_sr = base_sr * ratio

    if mode == "varispeed":
        af = f"aresample={base_sr},asetrate={shifted_sr:.4f},aresample={base_sr}"
    else:
        af = f"aresample={base_sr},asetrate={shifted_sr:.4f},aresample={base_sr},atempo={inv_ratio:.8f}"

    dst_wav = dst_path.with_suffix(".wav")
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    pcm_codec = "pcm_s24le" if bit_depth >= 24 else "pcm_s16le"
    cmd = [
        find_ffmpeg(),
        "-y",
        "-v", "error",
        "-i", str(src_path),
        "-vn",
        "-af", af,
        "-ar", str(base_sr),
        "-ac", "2",
        "-c:a", pcm_codec,
        str(dst_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg transpose failed: {res.stderr.strip()}")
    return dst_wav


def decode_mono_pcm(file_path: str, sr: int = 22050, max_sec: float = 900.0) -> Tuple[np.ndarray, int]:
    """Decode full track to mono float32 numpy array via ffmpeg."""
    cmd = [
        find_ffmpeg(),
        "-v", "error",
        "-i", str(file_path),
        "-t", str(max_sec),
        "-vn",
        "-ac", "1",
        "-ar", str(sr),
        "-f", "f32le",
        "pipe:1",
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=120)
    if res.returncode != 0 or not res.stdout:
        raise RuntimeError(f"FFmpeg decode failed for {file_path}")
    samples = np.frombuffer(res.stdout, dtype=np.float32).copy()
    return samples, sr


def _compute_three_band_envelopes(samples: np.ndarray, sr: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Split signal into Low (<250Hz), Mid (250-2500Hz), High (>2500Hz) via Butterworth filters."""
    nyq = sr * 0.5
    sos_low = signal.butter(4, min(250.0 / nyq, 0.95), btype="lowpass", output="sos")
    sos_mid = signal.butter(4, [min(250.0 / nyq, 0.9), min(2500.0 / nyq, 0.95)], btype="bandpass", output="sos")
    sos_high = signal.butter(4, min(2500.0 / nyq, 0.95), btype="highpass", output="sos")

    low = np.abs(signal.sosfilt(sos_low, samples))
    mid = np.abs(signal.sosfilt(sos_mid, samples))
    high = np.abs(signal.sosfilt(sos_high, samples))
    return low, mid, high


def _downsample_peaks(arr: np.ndarray, num_bins: int) -> np.ndarray:
    if len(arr) == 0 or num_bins <= 0:
        return np.zeros(max(1, num_bins), dtype=np.float32)
    edges = np.linspace(0, len(arr), num_bins + 1, dtype=np.int64)
    out = np.zeros(num_bins, dtype=np.float32)
    for i in range(num_bins):
        a, b = edges[i], edges[i + 1]
        if b > a:
            # Blend RMS and 95th percentile peak for crisp Rekordbox-like visual definition
            seg = arr[a:b]
            out[i] = float(0.65 * np.sqrt(np.mean(seg * seg)) + 0.35 * np.max(seg))
    return out


def _estimate_bpm_and_downbeat(
    samples: np.ndarray,
    low_env: np.ndarray,
    sr: int,
    high_env: Optional[np.ndarray] = None,
) -> Tuple[float, int]:
    """Full-track onset-autocorrelation BPM & first downbeat estimator with octave disambiguation (68..198 BPM)."""
    hop = 256  # ~86.13 Hz frame rate at 22050 Hz
    fps = sr / hop
    n_frames = len(samples) // hop
    if n_frames < 100:
        return 120.0, 0

    # Frame energy in low band + broadband for strong kick/snare onset detection
    low_frames = low_env[: n_frames * hop].reshape(n_frames, hop).mean(axis=1)
    full_frames = np.abs(samples[: n_frames * hop]).reshape(n_frames, hop).mean(axis=1)
    onset = np.maximum(0.0, np.diff(low_frames, prepend=low_frames[0])) * 1.4 + np.maximum(
        0.0, np.diff(full_frames, prepend=full_frames[0])
    )
    onset = onset - np.mean(onset)

    # Autocorrelation via FFT across full track
    n_fft = 1 << int(math.ceil(math.log2(len(onset) * 2)))
    spec = np.fft.rfft(onset, n=n_fft)
    ac = np.fft.irfft(spec * np.conj(spec), n=n_fft)[: len(onset)]
    if ac[0] > 0:
        ac = ac / ac[0]

    # Optional high-band onset autocorrelation for DnB / fast breakbeat / 180 BPM disambiguation
    ac_hi = None
    if high_env is not None and len(high_env) >= n_frames * hop:
        hi_frames = high_env[: n_frames * hop].reshape(n_frames, hop).mean(axis=1)
        hi_onset = np.maximum(0.0, np.diff(hi_frames, prepend=hi_frames[0]))
        hi_onset = hi_onset - np.mean(hi_onset)
        hi_spec = np.fft.rfft(hi_onset, n=n_fft)
        ac_hi = np.fft.irfft(hi_spec * np.conj(hi_spec), n=n_fft)[: len(hi_onset)]
        if ac_hi[0] > 0:
            ac_hi = ac_hi / ac_hi[0]

    min_bpm, max_bpm = 68.0, 198.0
    min_lag = max(1, int(math.floor(fps * 60.0 / max_bpm)))
    max_lag = min(len(ac) - 2, int(math.ceil(fps * 60.0 / min_bpm)))
    if max_lag <= min_lag:
        return 120.0, 0

    # Dual-mode DJ prior: supports classic club (115-145 BPM) AND fast DnB/Hardcore/Post-Punk (160-190 BPM)
    best_lag = float(min_lag)
    best_score = -1e9
    for lag in range(min_lag, max_lag + 1):
        bpm_c = 60.0 * fps / lag
        s = float(ac[lag])
        if lag * 2 < len(ac):
            s += 0.42 * float(ac[lag * 2])
        if lag * 4 < len(ac):
            s += 0.22 * float(ac[lag * 4])
        if lag // 2 >= 1:
            s += 0.18 * float(ac[lag // 2])
        p_club = math.exp(-0.5 * ((bpm_c - 128.0) / 30.0) ** 2)
        p_fast = 0.92 * math.exp(-0.5 * ((bpm_c - 174.0) / 20.0) ** 2)
        prior = max(p_club, p_fast)
        score = s * (0.80 + 0.20 * prior)
        if score > best_score:
            best_score = score
            best_lag = float(lag)

    # Parabolic interpolation around peak lag for sub-frame BPM precision
    ilag = int(best_lag)
    if 1 <= ilag < len(ac) - 1:
        y0, y1, y2 = float(ac[ilag - 1]), float(ac[ilag]), float(ac[ilag + 1])
        denom = (y0 - 2.0 * y1 + y2)
        if abs(denom) > 1e-9:
            delta = 0.5 * (y0 - y2) / denom
            if abs(delta) < 1.0:
                best_lag = ilag + delta

    bpm = 60.0 * fps / best_lag

    # Octave Disambiguation: prevent genuine 150-196 BPM tracks from being collapsed to 75-98 BPM
    if 74.0 <= bpm <= 102.0 and bpm * 2.0 <= 198.0:
        dbl_lag = int(round(best_lag * 0.5))
        base_lag = int(round(best_lag))
        if 2 <= dbl_lag < len(ac) - 2 and base_lag < len(ac) - 1:
            ac_base = max(1e-6, float(np.max(ac[max(1, base_lag - 1) : base_lag + 2])))
            ac_dbl = float(np.max(ac[max(1, dbl_lag - 1) : dbl_lag + 2]))
            hi_ratio = 0.0
            if ac_hi is not None:
                hi_base = max(1e-6, float(np.max(ac_hi[max(1, base_lag - 1) : base_lag + 2])))
                hi_dbl = float(np.max(ac_hi[max(1, dbl_lag - 1) : dbl_lag + 2]))
                hi_ratio = hi_dbl / hi_base
            # Strong rhythmic pulse at half-lag => true tempo is the double-time octave (e.g. 180 BPM, not 90)
            if (ac_dbl / ac_base) >= 0.72 or (hi_ratio >= 0.84 and (ac_dbl / ac_base) >= 0.55):
                bpm *= 2.0
                best_lag *= 0.5

    # Normalize only truly extreme outliers (preserve 74..198 BPM intact!)
    while bpm < 74.0:
        bpm *= 2.0
    while bpm > 198.0:
        bpm *= 0.5
    bpm = round(bpm, 2)

    # Estimate first beat phase (0 .. beat_frames) maximizing onset alignment
    beat_frames = fps * 60.0 / bpm
    onset_pos = np.maximum(0.0, np.diff(low_frames, prepend=low_frames[0]))
    steps = max(8, int(round(beat_frames)))
    best_phase = 0.0
    best_phase_score = -1.0
    for p_idx in range(steps):
        phase = p_idx * (beat_frames / steps)
        idxs = np.round(np.arange(phase, n_frames - 1, beat_frames)).astype(np.int64)
        idxs = idxs[(idxs >= 0) & (idxs < n_frames)]
        if len(idxs) > 0:
            sc = float(np.mean(onset_pos[idxs]))
            if sc > best_phase_score:
                best_phase_score = sc
                best_phase = phase

    # Find first audible beat (avoid dead silence at track start)
    thresh = float(np.percentile(full_frames, 25)) * 0.6
    first_active = 0
    for i, v in enumerate(full_frames):
        if v > thresh:
            first_active = i
            break
    first_beat_frame = best_phase
    while first_beat_frame < first_active:
        first_beat_frame += beat_frames
    first_beat_ms = int(round((first_beat_frame / fps) * 1000.0))
    return bpm, first_beat_ms


def _estimate_key_camelot(samples: np.ndarray, sr: int) -> Tuple[str, str]:
    """Estimate musical key & Camelot code across the full track via STFT chroma correlation."""
    n_fft = 4096
    hop = 2048
    if len(samples) < n_fft:
        return "8A", "A min"

    # Sample up to 180 seconds from the core of the track for speed & accuracy
    max_samples = int(sr * 180)
    if len(samples) > max_samples:
        start = (len(samples) - max_samples) // 2
        seg = samples[start : start + max_samples]
    else:
        seg = samples

    freqs, _times, Zxx = signal.stft(seg, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
    mag = np.abs(Zxx) ** 2

    # Map FFT bins (55 Hz .. 2000 Hz) to 12 pitch classes (C=0..B=11)
    valid = (freqs >= 55.0) & (freqs <= 2000.0)
    v_freqs = freqs[valid]
    v_mag = mag[valid].sum(axis=1)
    midi = np.round(69.0 + 12.0 * np.log2(v_freqs / 440.0)).astype(int)
    chroma = np.zeros(12, dtype=np.float64)
    for m_val, energy in zip(midi, v_mag):
        chroma[m_val % 12] += float(energy)

    if np.linalg.norm(chroma) < 1e-12:
        return "8A", "A min"
    chroma_norm = chroma - chroma.mean()
    norm = np.linalg.norm(chroma_norm)
    if norm > 0:
        chroma_norm /= norm

    best_score = -1e9
    best_pc = 9
    best_is_major = False
    for pc in range(12):
        rot = np.roll(chroma_norm, -pc)
        maj_s = float(np.dot(rot, _MAJOR_PROFILE))
        min_s = float(np.dot(rot, _MINOR_PROFILE))
        if maj_s > best_score:
            best_score = maj_s
            best_pc = pc
            best_is_major = True
        if min_s > best_score:
            best_score = min_s
            best_pc = pc
            best_is_major = False

    if best_is_major:
        return _CAMELOT_MAJOR[best_pc], f"{_PITCH_NAMES[best_pc]} maj"
    return _CAMELOT_MINOR[best_pc], f"{_PITCH_NAMES[best_pc]} min"


PHRASE_LABELS = {
    "intro": "Intro",
    "up": "Build",
    "chorus": "Drop",
    "down": "Break",
    "outro": "Outro",
}

EDM_STYLE_CATALOG: Dict[str, Dict[str, Any]] = {
    "house": {
        "id": "house",
        "name_zh": "House / Tech House",
        "name_en": "House / Tech House",
        "short": "House",
        "bpm_range": [118, 130],
        "default_technique": "house_16bar_bass_swap",
        "color": "#38bdf8",
    },
    "techno": {
        "id": "techno",
        "name_zh": "Techno / Melodic Techno",
        "name_en": "Techno / Melodic Techno",
        "short": "Techno",
        "bpm_range": [128, 145],
        "default_technique": "techno_24bar_sculpt",
        "color": "#a855f7",
    },
    "edm_drop": {
        "id": "edm_drop",
        "name_zh": "EDM / Big Room / Bass House",
        "name_en": "EDM / Big Room / Bass House",
        "short": "EDM Drop",
        "bpm_range": [122, 134],
        "default_technique": "edm_drop_swap",
        "color": "#f97316",
    },
    "trance_prog": {
        "id": "trance_prog",
        "name_zh": "Trance / Progressive",
        "name_en": "Trance / Progressive",
        "short": "Trance/Prog",
        "bpm_range": [126, 142],
        "default_technique": "trance_breakdown_blend",
        "color": "#22d3ee",
    },
    "dnb": {
        "id": "dnb",
        "name_zh": "Drum & Bass / Jungle",
        "name_en": "Drum & Bass / Jungle",
        "short": "DnB",
        "bpm_range": [160, 180],
        "default_technique": "dnb_double_drop_switch",
        "color": "#10b981",
    },
    "bass_trap": {
        "id": "bass_trap",
        "name_zh": "Dubstep / Trap / Bass",
        "name_en": "Dubstep / Trap / Bass",
        "short": "Bass/Trap",
        "bpm_range": [135, 156],
        "default_technique": "bass_echo_drop_slam",
        "color": "#f43f5e",
    },
    "darkwave": {
        "id": "darkwave",
        "name_zh": "Darkwave / Coldwave / Synth",
        "name_en": "Darkwave / Coldwave / Synth",
        "short": "Darkwave",
        "bpm_range": [100, 162],
        "default_technique": "darkwave_vocal_mid_carve",
        "color": "#94a3b8",
    },
}

_STYLE_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "dnb": ("drum & bass", "drum and bass", "dnb", "d&b", "jungle", "liquid funk", "neurofunk", "jump up"),
    "darkwave": (
        "darkwave", "coldwave", "post-punk", "post punk", "goth", "gothic", "synthwave",
        "synth-pop", "synthpop", "new wave", "minimal wave", "minimal synth", "ebm",
        "witch house", "indie dance", "shoegaze", "alternative", "dark synth",
        "lebanon hanover", "hapax", "holygram", "rendez-vous", "molchat doma",
        "crystal castles", "she past away", "boy harsher", "joy division",
        "twin tribes", "drab majesty", "mareux", "clan of xymox", "bauhaus",
    ),
    "bass_trap": ("dubstep", "riddim", "trap", "brostep", "future bass", "bass music", "hip hop", "hip-hop", "halftime", "grime", "hardstyle", "rawstyle", "hardcore"),
    "techno": ("techno", "minimal", "acid", "industrial", "peak time", "driving", "hard techno", "melodic techno", "schranz"),
    "trance_prog": ("trance", "psytrance", "progressive", "uplifting", "melodic house", "organic house", "anjuna"),
    "edm_drop": ("big room", "electro house", "bass house", "future house", "festival", "mainstage", "edm", "slap house", "bounce", "complextro", "melbourne"),
    "house": ("house", "tech house", "deep house", "afro house", "funky house", "jackin", "disco", "nu-disco", "garage", "ukg", "2-step"),
}


def _match_style_from_text(*texts: str) -> str:
    hay = " ".join(str(t or "").lower() for t in texts)
    if not hay.strip():
        return ""
    for style_id in ("dnb", "darkwave", "bass_trap", "edm_drop", "techno", "trance_prog", "house"):
        for kw in _STYLE_KEYWORDS[style_id]:
            if kw in hay:
                return style_id
    return ""


def _compute_four_on_floor_score(low: np.ndarray, sr: int, bpm: float, first_beat_ms: int, duration_sec: float) -> float:
    """Measure how consistently strong kicks land on every quarter-note beat (0..1)."""
    if bpm < 50 or duration_sec < 8.0 or len(low) < sr * 4:
        return 0.65
    beat_sec = 60.0 / bpm
    start_sec = max(0.0, first_beat_ms / 1000.0)
    # Sample up to 64 beats from the energetic middle of the track
    mid_start = max(start_sec, duration_sec * 0.25)
    # Snap to nearest beat
    b0 = int(round((mid_start - start_sec) / beat_sec))
    on_vals = []
    off_vals = []
    win = max(16, int(sr * 0.045))
    n = len(low)
    for k in range(64):
        t_on = start_sec + (b0 + k) * beat_sec
        t_off = t_on + beat_sec * 0.5
        i_on = int(round(t_on * sr))
        i_off = int(round(t_off * sr))
        if i_off + win >= n:
            break
        if i_on - win >= 0:
            on_vals.append(float(np.max(low[max(0, i_on - win // 2) : min(n, i_on + win)])))
            off_vals.append(float(np.mean(low[max(0, i_off - win // 2) : min(n, i_off + win // 2)])))
    if len(on_vals) < 8:
        return 0.65
    on_arr = np.array(on_vals, dtype=np.float64)
    off_arr = np.array(off_vals, dtype=np.float64)
    # Consistency across beats 1,2,3,4 (vs half-time where beats 2/4 or 3 dominate differently)
    mean_on = float(np.mean(on_arr))
    if mean_on < 1e-6:
        return 0.3
    contrast = float(np.clip((mean_on - float(np.mean(off_arr))) / mean_on, 0.0, 1.0))
    cv = float(np.std(on_arr) / mean_on)
    consistency = float(np.clip(1.0 - cv * 0.85, 0.0, 1.0))
    return round(float(np.clip(0.55 * contrast + 0.45 * consistency, 0.0, 1.0)), 3)


def _align_downbeat_and_phrases(
    low: np.ndarray,
    mid: np.ndarray,
    high: np.ndarray,
    full: np.ndarray,
    sr: int,
    bpm: float,
    raw_first_beat_ms: int,
    duration_sec: float,
    lock_first_beat: bool = False,
) -> Tuple[int, List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Rekordbox-style automatic Downbeat (Bar 1.1) + 4/8/16-bar Phrase Structure alignment.

    Returns (aligned_first_beat_ms, phrases, phrase_locked_cues).
    """
    safe_bpm = float(bpm) if bpm and bpm >= 50 else 120.0
    beat_sec = 60.0 / safe_bpm
    beat_ms = beat_sec * 1000.0
    bar_ms = beat_ms * 4.0

    # 1. Extract beat-synchronous 4-band features across full track
    t0_sec = max(0.0, float(raw_first_beat_ms or 0) / 1000.0)
    # Rewind t0_sec within [0, beat_sec) to inspect full beat lattice cleanly
    lattice_start = t0_sec % beat_sec
    n_beats = max(8, int(math.floor((duration_sec - lattice_start) / beat_sec)))
    beat_feats = np.zeros((n_beats, 4), dtype=np.float64)
    n_samples = len(full)
    for b in range(n_beats):
        s0 = int(round((lattice_start + b * beat_sec) * sr))
        s1 = min(n_samples, int(round((lattice_start + (b + 1) * beat_sec) * sr)))
        if s1 > s0:
            beat_feats[b, 0] = float(np.mean(low[s0:s1]))
            beat_feats[b, 1] = float(np.mean(mid[s0:s1]))
            beat_feats[b, 2] = float(np.mean(high[s0:s1]))
            beat_feats[b, 3] = float(np.mean(full[s0:s1]))

    # Normalize feature columns
    col_scale = np.percentile(beat_feats, 95, axis=0)
    col_scale = np.where(col_scale > 1e-6, col_scale, 1.0)
    bf_norm = np.clip(beat_feats / col_scale, 0.0, 1.5)

    # 2. Automatic Bar 1.1 Downbeat phase alignment (pick phase p in 0..3 where structural changes land!)
    aligned_first_beat_ms = max(0, int(round(raw_first_beat_ms)))
    if not lock_first_beat and n_beats >= 16:
        # 4-beat look-ahead vs 4-beat look-behind structural jump novelty
        beat_nov = np.zeros(n_beats, dtype=np.float64)
        win = 4
        for b in range(win, n_beats - win):
            prev_m = bf_norm[b - win : b].mean(axis=0)
            next_m = bf_norm[b : b + win].mean(axis=0)
            beat_nov[b] = float(np.linalg.norm(next_m - prev_m))

        phase_scores = np.zeros(4, dtype=np.float64)
        for p in range(4):
            idxs = np.arange(p, n_beats, 4)
            # Strong structural boundaries + kick downbeat weight
            phase_scores[p] = float(np.sum(beat_nov[idxs] ** 2) * 3.0 + np.mean(bf_norm[idxs, 0]) * 0.8)

        best_p = int(np.argmax(phase_scores))
        # Place first downbeat on the earliest audible bar >= active start
        active_thresh = float(np.percentile(bf_norm[:, 3], 20)) * 0.5
        first_active_b = 0
        for b in range(n_beats):
            if bf_norm[b, 3] > active_thresh:
                first_active_b = b
                break
        first_downbeat_b = best_p
        while first_downbeat_b < first_active_b:
            first_downbeat_b += 4
        aligned_first_beat_ms = int(round((lattice_start + first_downbeat_b * beat_sec) * 1000.0))

    # 3. Build bar-synchronous feature matrix locked to aligned_first_beat_ms
    bar_start_sec = aligned_first_beat_ms / 1000.0
    bar_sec = beat_sec * 4.0
    n_bars = max(2, int(math.floor((duration_sec - bar_start_sec) / bar_sec)))
    bar_feats = np.zeros((n_bars, 4), dtype=np.float64)
    for bar in range(n_bars):
        s0 = int(round((bar_start_sec + bar * bar_sec) * sr))
        s1 = min(n_samples, int(round((bar_start_sec + (bar + 1) * bar_sec) * sr)))
        if s1 > s0:
            bar_feats[bar, 0] = float(np.mean(low[s0:s1]))
            bar_feats[bar, 1] = float(np.mean(mid[s0:s1]))
            bar_feats[bar, 2] = float(np.mean(high[s0:s1]))
            bar_feats[bar, 3] = float(np.mean(full[s0:s1]))

    b_scale = np.percentile(bar_feats, 95, axis=0)
    b_scale = np.where(b_scale > 1e-6, b_scale, 1.0)
    bar_norm = np.clip(bar_feats / b_scale, 0.0, 1.5)

    # 4. Detect phrase boundaries snapped to clean 4-bar / 8-bar DJ phrasing
    if n_bars <= 8:
        boundaries = [0, n_bars]
    else:
        phrase_unit = 8 if n_bars >= 48 else 4
        kernel_w = min(4, max(2, phrase_unit // 2))
        bar_nov = np.zeros(n_bars, dtype=np.float64)
        for i in range(kernel_w, n_bars - kernel_w):
            prev_v = bar_norm[i - kernel_w : i].mean(axis=0)
            next_v = bar_norm[i : i + kernel_w].mean(axis=0)
            bar_nov[i] = float(np.linalg.norm(next_v - prev_v))

        # Find strongest musical transition anchor (usually first big Drop) so all phrase grid lines align to it
        anchor_bar = int(np.argmax(bar_nov)) if np.max(bar_nov) > 0 else 0
        grid_phase = anchor_bar % phrase_unit

        # Pick local novelty peaks aligned to 4/8-bar phrase grid
        cand_bars = [b for b in range(grid_phase, n_bars, phrase_unit) if phrase_unit // 2 <= b <= n_bars - (phrase_unit // 2)]
        nov_thresh = max(0.18, float(np.percentile(bar_nov, 68))) if len(bar_nov) else 0.25

        picked = [0]
        for b in cand_bars:
            # Look +/- 1 bar around the 4/8-bar grid line for energy jump strength
            lo = max(0, b - 1)
            hi = min(n_bars, b + 2)
            local_strength = float(np.max(bar_nov[lo:hi]))
            if local_strength >= nov_thresh and (b - picked[-1]) >= phrase_unit:
                picked.append(b)
        if n_bars - picked[-1] < max(2, phrase_unit // 2) and len(picked) > 1:
            picked[-1] = n_bars
        else:
            picked.append(n_bars)

        # Ensure at least Intro / Main / Outro for full club tracks (> 24 bars)
        if len(picked) <= 2 and n_bars >= 24:
            q1 = max(phrase_unit, (n_bars // 4 // phrase_unit) * phrase_unit)
            q3 = max(q1 + phrase_unit, ((3 * n_bars) // 4 // phrase_unit) * phrase_unit)
            if q3 < n_bars:
                picked = [0, q1, q3, n_bars]
        boundaries = sorted(set(picked))

    # 5. Classify each phrase segment into Rekordbox Club Phrase types
    raw_phrases: List[Dict[str, Any]] = []
    seg_energies = []
    seg_basses = []
    for i in range(len(boundaries) - 1):
        b0, b1 = boundaries[i], boundaries[i + 1]
        if b1 <= b0:
            continue
        e_val = float(np.mean(bar_norm[b0:b1, 3]))
        l_val = float(np.mean(bar_norm[b0:b1, 0]))
        slope = float(bar_norm[b1 - 1, 3] - bar_norm[b0, 3]) if (b1 - b0) >= 2 else 0.0
        seg_energies.append(e_val)
        seg_basses.append(l_val)
        raw_phrases.append({"b0": b0, "b1": b1, "e": e_val, "low": l_val, "slope": slope})

    max_e = max(seg_energies) if seg_energies else 1.0
    max_l = max(seg_basses) if seg_basses else 1.0
    num_seg = len(raw_phrases)

    for idx, seg in enumerate(raw_phrases):
        rel_e = seg["e"] / max(1e-6, max_e)
        rel_l = seg["low"] / max(1e-6, max_l)
        if idx == 0 and num_seg >= 2 and rel_e < 0.88:
            kind = "intro"
        elif idx == num_seg - 1 and num_seg >= 2 and (rel_e < 0.86 or seg["slope"] < -0.05):
            kind = "outro"
        elif rel_e >= 0.74 and rel_l >= 0.66:
            kind = "chorus"  # Drop / Peak Groove
        elif rel_l < 0.56:
            kind = "down"    # Breakdown
        elif seg["slope"] > 0.08:
            kind = "up"      # Build-Up
        else:
            kind = "chorus" if rel_e >= 0.68 else "down"
        seg["kind"] = kind

    # Upgrade a low-bass / rising segment right before a Drop into 'up' (Build-Up)
    for idx in range(num_seg - 1):
        if raw_phrases[idx]["kind"] == "down" and raw_phrases[idx + 1]["kind"] == "chorus":
            if raw_phrases[idx]["slope"] > 0.03:
                raw_phrases[idx]["kind"] = "up"

    # Merge consecutive identical phrase types for a clean Rekordbox ribbon
    merged: List[Dict[str, Any]] = []
    for seg in raw_phrases:
        if merged and merged[-1]["kind"] == seg["kind"]:
            merged[-1]["b1"] = seg["b1"]
        else:
            merged.append(dict(seg))

    phrases: List[Dict[str, Any]] = []
    for idx, seg in enumerate(merged, start=1):
        b0, b1 = int(seg["b0"]), int(seg["b1"])
        kind = seg["kind"]
        seg_e = float(np.mean(bar_norm[b0:b1, 3])) if b1 > b0 else 0.5
        seg_l = float(np.mean(bar_norm[b0:b1, 0])) if b1 > b0 else 0.5
        seg_h = float(np.mean(bar_norm[b0:b1, 2])) if b1 > b0 else 0.5
        rel_e = round(min(1.0, seg_e / max(1e-6, max_e)), 3)
        rel_l = round(min(1.0, seg_l / max(1e-6, max_l)), 3)
        rel_h = round(min(1.0, seg_h / max(1e-6, float(np.max(bar_norm[:, 2])) if len(bar_norm) else 1.0)), 3)
        has_kick = bool(rel_l >= 0.48)

        # Compute Drop impact by comparing first 4 bars of this phrase against preceding 4 bars
        drop_impact = 0.0
        if kind == "chorus" and b0 >= 2:
            pre_a = max(0, b0 - 4)
            post_b = min(n_bars, b0 + min(4, max(1, b1 - b0)))
            pre_low = float(np.mean(bar_norm[pre_a:b0, 0]))
            post_low = float(np.mean(bar_norm[b0:post_b, 0]))
            pre_full = float(np.mean(bar_norm[pre_a:b0, 3]))
            post_full = float(np.mean(bar_norm[b0:post_b, 3]))
            low_jump = max(0.0, (post_low - pre_low) / max(0.15, max_l))
            full_jump = max(0.0, (post_full - pre_full) / max(0.15, max_e))
            drop_impact = round(min(1.0, 0.55 * low_jump + 0.30 * full_jump + 0.25 * rel_l), 3)
        elif kind == "chorus":
            drop_impact = round(min(1.0, 0.5 * rel_e + 0.5 * rel_l), 3)

        phrases.append(
            {
                "index": idx,
                "kind": kind,
                "label": PHRASE_LABELS.get(kind, "Main"),
                "start_bar": b0 + 1,
                "bars": max(1, b1 - b0),
                "start_beat": b0 * 4 + 1,
                "end_beat": b1 * 4 + 1,
                "start_ms": int(round(aligned_first_beat_ms + b0 * bar_ms)),
                "end_ms": int(round(min(duration_sec * 1000.0, aligned_first_beat_ms + b1 * bar_ms))),
                "energy": rel_e,
                "bass_energy": rel_l,
                "high_energy": rel_h,
                "has_kick": has_kick,
                "drop_impact": drop_impact,
            }
        )

    # Annotate Drop index (Drop 1, Drop 2...), main Drop, and preceding Build-Up window
    drop_phrases = [p for p in phrases if p["kind"] == "chorus"]
    if drop_phrases:
        best_drop = max(drop_phrases, key=lambda p: (p.get("drop_impact", 0.0), p.get("energy", 0.0)))
        for d_idx, dp in enumerate(drop_phrases, start=1):
            dp["drop_index"] = d_idx
            dp["is_main_drop"] = dp is best_drop
            dp["label"] = f"Drop {d_idx}" if len(drop_phrases) > 1 else "Drop"
            # Locate Build-Up start right before this Drop (prefer actual 'up'/'down' phrase, else 8 bars prior)
            p_pos = phrases.index(dp)
            if p_pos > 0 and phrases[p_pos - 1]["kind"] in ("up", "down"):
                prev_p = phrases[p_pos - 1]
                # Use the last 8 bars of preceding Build/Break if it's longer than 8 bars
                if prev_p["bars"] > 8:
                    dp["build_start_ms"] = max(prev_p["start_ms"], int(round(dp["start_ms"] - 8 * bar_ms)))
                else:
                    dp["build_start_ms"] = prev_p["start_ms"]
            else:
                dp["build_start_ms"] = max(aligned_first_beat_ms, int(round(dp["start_ms"] - 8 * bar_ms)))

    # 6. Auto-lock Hot Cues A/B/C/D directly to Phrase Bar 1.1 boundaries!
    cues: List[Dict[str, Any]] = []
    intro_p = phrases[0] if phrases else None
    drops = [p for p in phrases if p["kind"] == "chorus"]
    breaks = [p for p in phrases if p["kind"] in ("down", "up")]
    outro_p = next((p for p in reversed(phrases) if p["kind"] == "outro"), None)

    cues.append({"hot_cue": 1, "type": "cue", "time_ms": intro_p["start_ms"] if intro_p else aligned_first_beat_ms, "comment": "Mix In"})
    if drops:
        cues.append({"hot_cue": 2, "type": "cue", "time_ms": drops[0]["start_ms"], "comment": "Drop 1"})
    if breaks:
        cues.append({"hot_cue": 3, "type": "cue", "time_ms": breaks[0]["start_ms"], "comment": breaks[0]["label"]})
    elif len(drops) >= 2:
        cues.append({"hot_cue": 3, "type": "cue", "time_ms": drops[1]["start_ms"], "comment": "Drop 2"})
    if outro_p:
        cues.append({"hot_cue": 4, "type": "cue", "time_ms": outro_p["start_ms"], "comment": "Mix Out"})
    else:
        fallback_out_bar = max(1, n_bars - min(16, max(4, n_bars // 5)))
        cues.append(
            {
                "hot_cue": 4 if len(cues) >= 3 else 3,
                "type": "cue",
                "time_ms": int(round(aligned_first_beat_ms + fallback_out_bar * bar_ms)),
                "comment": "Mix Out",
            }
        )

    return aligned_first_beat_ms, phrases, cues


def _build_drop_profile_and_style(
    low: np.ndarray,
    mid: np.ndarray,
    high: np.ndarray,
    full: np.ndarray,
    sr: int,
    bpm: float,
    first_beat_ms: int,
    duration_sec: float,
    phrases: List[Dict[str, Any]],
    genre_tag: str = "",
    title: str = "",
    artist: str = "",
) -> Tuple[str, Dict[str, Any]]:
    """Build structured Drop cognition profile and classify track into one of 7 DJ EDM styles."""
    bar_ms = (60000.0 / max(50.0, float(bpm or 120.0))) * 4.0
    total_bars = max(1, int(round((duration_sec * 1000.0 - first_beat_ms) / bar_ms)))

    drops_raw = [p for p in phrases if p.get("kind") == "chorus"]
    intro_p = next((p for p in phrases if p.get("kind") == "intro"), phrases[0] if phrases else None)
    outro_p = next((p for p in reversed(phrases) if p.get("kind") == "outro"), phrases[-1] if phrases else None)
    breaks = [p for p in phrases if p.get("kind") in ("down", "up")]

    main_drop = next((p for p in drops_raw if p.get("is_main_drop")), drops_raw[0] if drops_raw else None)
    max_impact = max((float(p.get("drop_impact") or 0.0) for p in drops_raw), default=0.0)
    break_bars = sum(int(p.get("bars") or 0) for p in breaks)
    break_ratio = round(break_bars / max(1, total_bars), 3)

    mean_full = max(1e-6, float(np.mean(full)))
    bass_ratio = round(float(np.mean(low) / mean_full), 3)
    high_ratio = round(float(np.mean(high) / mean_full), 3)
    four_on_floor = _compute_four_on_floor_score(low, sr, bpm, first_beat_ms, duration_sec)

    drops_summary = [
        {
            "index": int(p.get("drop_index") or idx),
            "label": str(p.get("label") or f"Drop {idx}"),
            "start_ms": int(p.get("start_ms") or 0),
            "end_ms": int(p.get("end_ms") or 0),
            "start_bar": int(p.get("start_bar") or 1),
            "bars": int(p.get("bars") or 8),
            "impact": round(float(p.get("drop_impact") or 0.5), 3),
            "energy": round(float(p.get("energy") or 0.8), 3),
            "build_start_ms": int(p.get("build_start_ms") or max(0, int(p.get("start_ms") or 0) - int(round(8 * bar_ms)))),
            "is_main": bool(p.get("is_main_drop")),
        }
        for idx, p in enumerate(drops_raw, start=1)
    ]

    drop_profile: Dict[str, Any] = {
        "drop_count": len(drops_summary),
        "main_drop_ms": int(main_drop["start_ms"]) if main_drop else int(round(duration_sec * 300.0)),
        "main_drop_bar": int(main_drop["start_bar"]) if main_drop else 1,
        "drop_impact": round(max_impact, 3),
        "build_before_drop_ms": int(main_drop.get("build_start_ms", 0)) if main_drop else first_beat_ms,
        "intro_bars": int(intro_p.get("bars") or 0) if intro_p else 0,
        "outro_bars": int(outro_p.get("bars") or 0) if outro_p else 0,
        "intro_has_kick": bool(intro_p.get("has_kick", True)) if intro_p else True,
        "outro_has_kick": bool(outro_p.get("has_kick", True)) if outro_p else True,
        "break_ratio": break_ratio,
        "four_on_floor_score": four_on_floor,
        "bass_ratio": bass_ratio,
        "high_ratio": high_ratio,
        "drops": drops_summary,
    }

    # Style inference: metadata tag first (high confidence), then acoustic DSP voting
    tag_style = _match_style_from_text(genre_tag, title, artist)
    if tag_style:
        return tag_style, drop_profile

    scores: Dict[str, float] = {k: 0.0 for k in EDM_STYLE_CATALOG}
    # 1. BPM prior
    if bpm >= 158.0:
        scores["dnb"] += 5.0
    elif 138.0 <= bpm < 158.0:
        scores["bass_trap"] += 2.6 if four_on_floor < 0.56 else 1.0
        scores["techno"] += 2.4 if four_on_floor >= 0.58 else 0.8
        scores["trance_prog"] += 2.0 if break_ratio >= 0.24 else 0.8
    elif 129.0 <= bpm < 138.0:
        scores["techno"] += 2.6
        scores["trance_prog"] += 2.2
        scores["edm_drop"] += 1.8
        scores["house"] += 1.0
    elif 118.0 <= bpm < 129.0:
        scores["house"] += 2.6
        scores["edm_drop"] += 2.2
        scores["trance_prog"] += 1.2
        scores["techno"] += 0.8
    elif bpm < 105.0:
        scores["bass_trap"] += 3.2
        scores["dnb"] += 1.5 if high_ratio > 0.36 else 0.4
    else:
        scores["house"] += 1.8
        scores["edm_drop"] += 1.4

    # 2. Drop impact & breakdown contrast
    if max_impact >= 0.62:
        scores["edm_drop"] += 2.4
        scores["bass_trap"] += 1.8
    elif max_impact < 0.42:
        scores["techno"] += 1.5
        scores["house"] += 1.4

    # 3. Four-on-the-floor regularity
    if four_on_floor >= 0.62:
        scores["house"] += 1.5
        scores["techno"] += 1.8
        scores["trance_prog"] += 1.0
    elif four_on_floor < 0.48:
        scores["bass_trap"] += 2.0
        scores["dnb"] += 1.6

    # 4. Breakdown & melody proportion (Trance / Progressive / Melodic)
    if break_ratio >= 0.26:
        scores["trance_prog"] += 2.1
        scores["edm_drop"] += 0.9
    elif break_ratio <= 0.12:
        scores["techno"] += 1.6
        scores["house"] += 1.2

    # 5. Spectral tilt (dark sub-heavy Techno/Bass vs bright high-hat DnB/EDM)
    if bass_ratio >= 0.56 and high_ratio < 0.24:
        scores["techno"] += 1.2
        scores["bass_trap"] += 1.0
    if high_ratio >= 0.32:
        scores["dnb"] += 1.0
        scores["edm_drop"] += 0.8

    best_style = max(scores.items(), key=lambda kv: kv[1])[0]
    return best_style, drop_profile


def infer_style_and_drop_from_track(track: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """Fast fallback style & drop-profile inference for legacy tracks already in DB without full re-analysis."""
    bpm = float(track.get("bpm") or 124.0)
    duration = float(track.get("duration") or 180.0)
    first_beat_ms = int(track.get("first_beat_ms") or 0)
    bar_ms = (60000.0 / max(50.0, bpm)) * 4.0
    phrases = track.get("phrases") or []
    existing_profile = track.get("drop_profile") or {}
    existing_style = str(track.get("edm_style") or "").strip()

    if existing_profile and existing_profile.get("drops") is not None:
        dp = dict(existing_profile)
    else:
        drops_raw = [p for p in phrases if p.get("kind") == "chorus"]
        intro_p = next((p for p in phrases if p.get("kind") == "intro"), phrases[0] if phrases else None)
        outro_p = next((p for p in reversed(phrases) if p.get("kind") == "outro"), phrases[-1] if phrases else None)
        drops_summary = []
        for idx, p in enumerate(drops_raw, start=1):
            st_ms = int(p.get("start_ms") or 0)
            drops_summary.append(
                {
                    "index": idx,
                    "label": str(p.get("label") or f"Drop {idx}"),
                    "start_ms": st_ms,
                    "end_ms": int(p.get("end_ms") or min(int(duration * 1000), st_ms + int(16 * bar_ms))),
                    "start_bar": int(p.get("start_bar") or 1),
                    "bars": int(p.get("bars") or 16),
                    "impact": round(float(p.get("drop_impact") or 0.6), 3),
                    "energy": round(float(p.get("energy") or 0.85), 3),
                    "build_start_ms": int(p.get("build_start_ms") or max(first_beat_ms, int(round(st_ms - 8 * bar_ms)))),
                    "is_main": idx == 1,
                }
            )
        main_drop = drops_summary[0] if drops_summary else None
        dp = {
            "drop_count": len(drops_summary),
            "main_drop_ms": main_drop["start_ms"] if main_drop else int(round(first_beat_ms + 16 * bar_ms)),
            "main_drop_bar": main_drop["start_bar"] if main_drop else 17,
            "drop_impact": main_drop["impact"] if main_drop else 0.55,
            "build_before_drop_ms": main_drop["build_start_ms"] if main_drop else int(round(first_beat_ms + 8 * bar_ms)),
            "intro_bars": int(intro_p.get("bars") or 16) if intro_p else 16,
            "outro_bars": int(outro_p.get("bars") or 16) if outro_p else 16,
            "intro_has_kick": bool(intro_p.get("has_kick", True)) if intro_p else True,
            "outro_has_kick": bool(outro_p.get("has_kick", True)) if outro_p else True,
            "break_ratio": 0.2,
            "four_on_floor_score": 0.65,
            "drops": drops_summary,
        }

    if existing_style in EDM_STYLE_CATALOG:
        return existing_style, dp

    tag_style = _match_style_from_text(track.get("genre", ""), track.get("title", ""), track.get("artist", ""), " ".join(track.get("tags") or []))
    if tag_style:
        return tag_style, dp

    if bpm >= 158:
        style = "dnb"
    elif bpm >= 139 or bpm < 105:
        style = "bass_trap"
    elif bpm >= 131:
        style = "techno"
    elif dp.get("drop_impact", 0) >= 0.65:
        style = "edm_drop"
    else:
        style = "house"
    return style, dp


def _classify_timbre_mood(brightness: float, warmth: float, roughness: float, vocal_ratio: float) -> str:
    if brightness < 0.38 and roughness >= 0.48:
        return "工业粗粝"
    if brightness < 0.42 and warmth >= 0.56:
        return "深沉低潜"
    if brightness < 0.46:
        return "冷峻暗调"
    if brightness >= 0.62 and roughness < 0.45:
        return "明亮通透"
    if vocal_ratio >= 0.55:
        return "人声律动"
    if warmth >= 0.55:
        return "温暖厚实"
    return "均衡现代"


def compute_mix_profile(
    samples: np.ndarray,
    sr: int,
    bpm: float,
    first_beat_ms: int,
    duration_sec: float,
) -> Dict[str, Any]:
    """Plan A DSP: Fast STFT-HPSS vocal activity detector, per-4-bar mix density map & 5D timbre fingerprint."""
    if len(samples) < sr * 2 or duration_sec < 4.0:
        return {}

    use_bpm = max(50.0, min(220.0, float(bpm or 124.0)))
    bar_sec = (60.0 / use_bpm) * 4.0
    block_bars = 4
    block_sec = bar_sec * block_bars
    first_sec = max(0.0, int(first_beat_ms or 0) / 1000.0)

    # Downsample to 11025 Hz if needed? 22050 Hz with nperseg=1024, hop=512 is already ~0.18s for a 4-min track!
    freqs, times, zxx = signal.stft(samples, fs=sr, nperseg=1024, noverlap=512, boundary=None)
    mag = np.abs(zxx).astype(np.float32)
    if mag.shape[1] < 16:
        return {}

    # Fast Harmonic-Percussive Source Separation (HPSS) via median filters
    h_spec = ndimage.median_filter(mag, size=(1, 15))
    p_spec = ndimage.median_filter(mag, size=(15, 1))
    h2 = h_spec * h_spec
    p2 = p_spec * p_spec
    mask_h = h2 / (h2 + p2 + 1e-10)
    h_mag = mag * mask_h
    p_mag = mag * (1.0 - mask_h)

    total_e = np.mean(mag, axis=0) + 1e-8

    # Band masks
    kick_mask = (freqs >= 35.0) & (freqs <= 165.0)
    warm_mask = (freqs >= 40.0) & (freqs <= 450.0)
    vocal_mask = (freqs >= 300.0) & (freqs <= 3400.0)
    mel_mask = (freqs >= 180.0) & (freqs <= 5500.0)
    grit_mask = (freqs >= 1800.0) & (freqs <= 6500.0)

    kick_raw = np.mean(p_mag[kick_mask], axis=0) if np.any(kick_mask) else np.zeros(mag.shape[1])
    mel_raw = np.mean(h_mag[mel_mask], axis=0) if np.any(mel_mask) else np.zeros(mag.shape[1])

    # Vocal activity score: harmonic 300-3400Hz energy * syllabic modulation * spectral harmonic peakedness
    v_slice = h_mag[vocal_mask] if np.any(vocal_mask) else h_mag
    v_energy = np.mean(v_slice, axis=0)
    # Spectral peakedness (1 - flatness): vocals have strong formant peaks vs flat noise
    geo_mean = np.exp(np.mean(np.log(v_slice + 1e-7), axis=0))
    peakedness = np.clip(1.0 - geo_mean / (v_energy + 1e-7), 0.0, 1.0)
    # Syllabic modulation (~0.35s sliding std / mean)
    v_smooth = ndimage.uniform_filter1d(v_energy, size=15)
    v_sq_smooth = ndimage.uniform_filter1d(v_energy * v_energy, size=15)
    v_std = np.sqrt(np.maximum(0.0, v_sq_smooth - v_smooth * v_smooth))
    syll_mod = np.clip(v_std / (v_smooth + 1e-7), 0.0, 1.2)
    # Vocal-band dominance vs total spectrum prevents kick-only intros from false-triggering
    v_dom = np.clip((v_energy / total_e - 0.16) / 0.34, 0.0, 1.0)
    vocal_raw = v_energy * (0.40 + 0.60 * peakedness) * (0.45 + 0.55 * np.clip(syll_mod * 1.35, 0.0, 1.0)) * (0.25 + 0.75 * v_dom)

    # Robust 95th-percentile normalization
    def _norm95(arr: np.ndarray, floor: float = 1e-5) -> np.ndarray:
        p95 = float(np.percentile(arr, 95)) if len(arr) else floor
        return np.clip(arr / max(floor, p95), 0.0, 1.0)

    kick_env = _norm95(kick_raw)
    mel_env = _norm95(mel_raw)
    # Gate vocal_env gently by overall harmonic dominance so instrumental tracks stay low
    vocal_scale = max(float(np.percentile(vocal_raw, 96)), float(np.mean(total_e)) * 0.22, 1e-5)
    vocal_env = np.clip(vocal_raw / vocal_scale, 0.0, 1.0)

    # Spectral centroid (brightness), warmth, roughness (flux + high-mid grit)
    centroid_hz = np.sum(mag * freqs[:, None], axis=0) / (np.sum(mag, axis=0) + 1e-8)
    bright_env = np.clip((centroid_hz - 450.0) / 3600.0, 0.0, 1.0)

    warm_ratio = float(np.mean(np.mean(mag[warm_mask], axis=0) / total_e)) if np.any(warm_mask) else 0.5
    warmth = round(float(np.clip((warm_ratio - 0.8) / 2.6, 0.0, 1.0)), 3)

    flux = np.mean(np.maximum(0.0, np.diff(mag, axis=1)), axis=0)
    flux_norm = float(np.mean(flux) / (np.mean(total_e) + 1e-8))
    grit_ratio = float(np.mean(np.mean(mag[grit_mask], axis=0) / total_e)) if np.any(grit_mask) else 0.3
    roughness = round(float(np.clip(flux_norm * 0.95 + grit_ratio * 0.45, 0.0, 1.0)), 3)
    brightness = round(float(np.mean(bright_env)), 3)
    perc_ratio = round(float(np.mean(p_mag) / (np.mean(mag) + 1e-8)), 3)

    # Aggregate into 4-bar DJ blocks aligned to Beatgrid
    n_blocks = max(1, int(math.ceil(max(1.0, duration_sec - first_sec) / block_sec)))
    bars_list: List[Dict[str, Any]] = []
    for b_idx in range(n_blocks):
        t0 = first_sec + b_idx * block_sec
        t1 = min(duration_sec, t0 + block_sec)
        if t1 - t0 < 0.4:
            break
        i0 = int(np.searchsorted(times, t0))
        i1 = int(np.searchsorted(times, t1))
        if i1 <= i0:
            i1 = min(len(times), i0 + 1)
        v_val = round(float(np.mean(vocal_env[i0:i1])), 3)
        k_val = round(float(np.mean(kick_env[i0:i1])), 3)
        m_val = round(float(np.mean(mel_env[i0:i1])), 3)
        br_val = round(float(np.mean(bright_env[i0:i1])), 3)
        bars_list.append(
            {
                "start_bar": b_idx * block_bars + 1,
                "end_bar": (b_idx + 1) * block_bars,
                "start_ms": int(round(t0 * 1000.0)),
                "end_ms": int(round(t1 * 1000.0)),
                "vocal": v_val,
                "kick": k_val,
                "melody": m_val,
                "brightness": br_val,
            }
        )

    # Extract contiguous vocal-active windows for waveform UI overlay
    vocal_thresh = 0.46
    vocal_windows: List[List[int]] = []
    for blk in bars_list:
        if blk["vocal"] >= vocal_thresh:
            if vocal_windows and blk["start_ms"] <= vocal_windows[-1][1] + 500:
                vocal_windows[-1][1] = blk["end_ms"]
            else:
                vocal_windows.append([blk["start_ms"], blk["end_ms"]])

    vocal_bars_cnt = sum(1 for b in bars_list if b["vocal"] >= vocal_thresh)
    vocal_ratio = round(vocal_bars_cnt / max(1, len(bars_list)), 3)
    first_vocal_bar = next((b["start_bar"] for b in bars_list if b["vocal"] >= vocal_thresh), 0)

    # Earliest bar in the back 45% where vocals stay clear (< 0.40) to the end
    clean_outro_bar = bars_list[-1]["start_bar"] if bars_list else 1
    back_start = max(0, int(len(bars_list) * 0.55))
    for i in range(len(bars_list) - 1, back_start - 1, -1):
        if bars_list[i]["vocal"] < 0.40:
            clean_outro_bar = bars_list[i]["start_bar"]
        else:
            break

    mood_tag = _classify_timbre_mood(brightness, warmth, roughness, vocal_ratio)
    return {
        "source": "dsp_hpss",
        "bar_unit": block_bars,
        "bars": bars_list,
        "vocal_windows_ms": vocal_windows,
        "first_vocal_bar": first_vocal_bar,
        "clean_outro_bar": clean_outro_bar,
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


def infer_mix_profile_from_track(track: Dict[str, Any]) -> Dict[str, Any]:
    """Fast fallback mix_profile for legacy DB tracks before full DSP re-analysis."""
    existing = track.get("mix_profile")
    if isinstance(existing, dict) and existing.get("bars") and existing.get("timbre"):
        return existing

    bpm = max(50.0, float(track.get("bpm") or 124.0))
    dur = max(10.0, float(track.get("duration") or 180.0))
    first_ms = int(track.get("first_beat_ms") or 0)
    bar_sec = (60.0 / bpm) * 4.0
    block_sec = bar_sec * 4
    phrases = track.get("phrases") or []
    wf = track.get("waveform_ui") or []
    style = str(track.get("edm_style") or "house")

    # Style-informed fallback timbre priors
    priors = {
        "darkwave": (0.36, 0.56, 0.48, 0.58, 0.44),
        "techno": (0.38, 0.64, 0.54, 0.14, 0.66),
        "house": (0.54, 0.58, 0.34, 0.42, 0.58),
        "edm_drop": (0.66, 0.50, 0.46, 0.40, 0.54),
        "trance_prog": (0.62, 0.48, 0.30, 0.32, 0.48),
        "dnb": (0.60, 0.52, 0.58, 0.28, 0.72),
        "bass_trap": (0.44, 0.70, 0.62, 0.30, 0.62),
    }
    br_p, wm_p, rg_p, vr_p, pr_p = priors.get(style, (0.50, 0.55, 0.40, 0.35, 0.55))

    n_blocks = max(1, int(math.ceil(max(1.0, dur - first_ms / 1000.0) / block_sec)))
    bars_list: List[Dict[str, Any]] = []
    for b_idx in range(n_blocks):
        t0 = first_ms / 1000.0 + b_idx * block_sec
        t1 = min(dur, t0 + block_sec)
        if t1 - t0 < 0.4:
            break
        mid_ms = int(round(((t0 + t1) * 0.5) * 1000.0))
        ph = next((p for p in phrases if int(p.get("start_ms") or 0) <= mid_ms <= int(p.get("end_ms") or 0)), None)
        kind = ph.get("kind") if ph else "chorus"
        # Use waveform_ui mid/low ratios if available
        mid_e = 0.5
        low_e = 0.6
        if len(wf) > 4:
            w0 = max(0, min(len(wf) - 1, int((t0 / dur) * len(wf))))
            w1 = max(w0 + 1, min(len(wf), int((t1 / dur) * len(wf))))
            seg = wf[w0:w1]
            low_e = sum(x[0] for x in seg) / (len(seg) * 100.0)
            mid_e = sum(x[1] for x in seg) / (len(seg) * 100.0)
        v_est = 0.15 if kind in ("intro", "outro") else (min(0.9, mid_e * (1.15 if style in ("darkwave", "house") else 0.72)))
        k_est = 0.25 if kind == "down" else min(0.95, low_e * 1.1)
        m_est = 0.28 if kind in ("intro", "outro") else min(0.95, mid_e * 1.1)
        bars_list.append(
            {
                "start_bar": b_idx * 4 + 1,
                "end_bar": (b_idx + 1) * 4,
                "start_ms": int(round(t0 * 1000.0)),
                "end_ms": int(round(t1 * 1000.0)),
                "vocal": round(v_est, 3),
                "kick": round(k_est, 3),
                "melody": round(m_est, 3),
                "brightness": round(br_p, 3),
            }
        )

    vocal_windows: List[List[int]] = []
    for blk in bars_list:
        if blk["vocal"] >= 0.48:
            if vocal_windows and blk["start_ms"] <= vocal_windows[-1][1] + 500:
                vocal_windows[-1][1] = blk["end_ms"]
            else:
                vocal_windows.append([blk["start_ms"], blk["end_ms"]])

    first_vocal_bar = next((b["start_bar"] for b in bars_list if b["vocal"] >= 0.48), 0)
    clean_outro_bar = bars_list[-1]["start_bar"] if bars_list else 1
    for i in range(len(bars_list) - 1, max(0, int(len(bars_list) * 0.55)) - 1, -1):
        if bars_list[i]["vocal"] < 0.42:
            clean_outro_bar = bars_list[i]["start_bar"]
        else:
            break

    mood_tag = _classify_timbre_mood(br_p, wm_p, rg_p, vr_p)
    return {
        "source": "inferred",
        "bar_unit": 4,
        "bars": bars_list,
        "vocal_windows_ms": vocal_windows,
        "first_vocal_bar": first_vocal_bar,
        "clean_outro_bar": clean_outro_bar,
        "timbre": {
            "brightness": br_p,
            "warmth": wm_p,
            "roughness": rg_p,
            "vocal_ratio": vr_p,
            "perc_ratio": pr_p,
            "mood_tag": mood_tag,
            "vec": [br_p, wm_p, rg_p, vr_p, pr_p],
        },
    }


def compute_timbre_similarity(mp_a: Dict[str, Any], mp_b: Dict[str, Any]) -> Tuple[int, str]:
    """Compute 0..100 timbre/atmosphere compatibility between two tracks using 5D timbre fingerprints."""
    va = (mp_a or {}).get("timbre", {}).get("vec")
    vb = (mp_b or {}).get("timbre", {}).get("vec")
    if not va or not vb or len(va) != len(vb):
        return 82, "音色接近 (82%)"
    # Weighted Euclidean distance across [brightness, warmth, roughness, vocal_ratio, perc_ratio]
    weights = (1.35, 1.0, 1.15, 0.65, 0.85)
    dist = math.sqrt(sum(w * ((float(a) - float(b)) ** 2) for w, a, b in zip(weights, va, vb)) / sum(weights))
    sim = max(25, min(99, int(round((1.0 - dist * 1.45) * 100.0))))
    if sim >= 84:
        lbl = f"音色氛围高度融洽 ({sim}%)"
    elif sim >= 68:
        lbl = f"音色过渡自然 ({sim}%)"
    else:
        lbl = f"音色冷暖跨度较大 ({sim}%)，建议用滤波/Echo 过渡"
    return sim, lbl


def realign_track_grid_and_phrases(
    file_path: str,
    bpm: Optional[float] = None,
    first_beat_ms: Optional[int] = None,
    lock_first_beat: bool = False,
    genre_tag: str = "",
    title: str = "",
) -> Dict[str, Any]:
    """Re-align beatgrid downbeat & song phrase structure for an existing local audio track."""
    samples, sr = decode_mono_pcm(file_path, sr=22050)
    duration_sec = len(samples) / float(sr)
    if duration_sec < 1.0:
        raise RuntimeError("Audio file too short")
    low, mid, high = _compute_three_band_envelopes(samples, sr)
    full = np.abs(samples)

    det_bpm, det_first_ms = _estimate_bpm_and_downbeat(samples, low, sr, high_env=high)
    use_bpm = round(float(bpm), 2) if (bpm and float(bpm) >= 50) else det_bpm
    use_first = int(first_beat_ms) if (first_beat_ms is not None and lock_first_beat) else det_first_ms

    aligned_first_ms, phrases, cues = _align_downbeat_and_phrases(
        low, mid, high, full, sr, use_bpm, use_first, duration_sec, lock_first_beat=lock_first_beat
    )
    edm_style, drop_profile = _build_drop_profile_and_style(
        low, mid, high, full, sr, use_bpm, aligned_first_ms, duration_sec, phrases, genre_tag=genre_tag, title=title
    )
    mix_profile = compute_mix_profile(samples, sr, use_bpm, aligned_first_ms, duration_sec)
    return {
        "bpm": use_bpm,
        "first_beat_ms": aligned_first_ms,
        "duration": round(duration_sec, 2),
        "phrases": phrases,
        "cues": cues,
        "edm_style": edm_style,
        "drop_profile": drop_profile,
        "mix_profile": mix_profile,
    }


def build_pioneer_waveforms_from_bands(
    low: np.ndarray, mid: np.ndarray, high: np.ndarray, duration_sec: float
) -> Dict[str, bytes]:
    """Generate all Pioneer ANLZ waveform byte buffers (PWAV, PWV2, PWV3, PWV4, PWV5, PWV6, PWV7)."""
    # Normalize each band cleanly (99th percentile scaling so transients pop like Rekordbox)
    def norm_band(x: np.ndarray) -> np.ndarray:
        if len(x) == 0:
            return x
        p99 = float(np.percentile(x, 99))
        scale = p99 if p99 > 1e-6 else max(1e-6, float(np.max(x)))
        return np.clip(x / scale, 0.0, 1.0)

    low_n = norm_band(low)
    mid_n = norm_band(mid)
    high_n = norm_band(high)
    full_n = np.clip(0.45 * low_n + 0.35 * mid_n + 0.20 * high_n, 0.0, 1.0)

    # 1. PWAV (400B monochrome preview) & PWV2 (100B tiny preview)
    def encode_mono_bytes(n_bins: int) -> bytes:
        f_b = _downsample_peaks(full_n, n_bins)
        h_b = _downsample_peaks(high_n, n_bins)
        out = bytearray(n_bins)
        for i in range(n_bins):
            height = min(31, max(0, int(round(f_b[i] * 31.0))))
            whiteness = min(7, max(0, int(round(h_b[i] * 7.0))))
            out[i] = (whiteness << 5) | height
        return bytes(out)

    pwav = encode_mono_bytes(400)
    pwv2 = encode_mono_bytes(100)

    # 2. PWV4 (1200 x 6 bytes color preview) & PWV6 (1200 x 3 bytes 3-band preview)
    p_low = _downsample_peaks(low_n, 1200)
    p_mid = _downsample_peaks(mid_n, 1200)
    p_high = _downsample_peaks(high_n, 1200)
    p_full = _downsample_peaks(full_n, 1200)

    pwv4 = bytearray(1200 * 6)
    pwv6 = bytearray(1200 * 3)
    for i in range(1200):
        lv = min(255, int(round(p_low[i] * 255)))
        mv = min(255, int(round(p_mid[i] * 255)))
        hv = min(255, int(round(p_high[i] * 255)))
        # PWV4 6-byte column: [unk, unk, blue_hi, red_lo, green_mid, blue_total]
        b6 = i * 6
        pwv4[b6 + 0] = min(127, int(round(p_full[i] * 127)))
        pwv4[b6 + 1] = min(127, int(round(p_full[i] * 127)))
        pwv4[b6 + 2] = min(127, int(round(p_low[i] * 127)))
        pwv4[b6 + 3] = min(127, int(round(p_low[i] * 127)))    # Red = bass
        pwv4[b6 + 4] = min(127, int(round(p_mid[i] * 127)))    # Green = mid
        pwv4[b6 + 5] = min(127, int(round(p_high[i] * 127)))   # Blue = high
        # PWV6 3-band preview (per Deep Symmetry: byte0=mid, byte1=high, byte2=low)
        b3 = i * 3
        pwv6[b3 + 0] = min(255, mv)
        pwv6[b3 + 1] = min(255, hv)
        pwv6[b3 + 2] = min(255, lv)

    # 3. Scrolling detail waveforms at 150 entries/sec (cap at 900s = 135,000 entries)
    n_scroll = max(150, min(135000, int(round(duration_sec * 150.0))))
    s_low = _downsample_peaks(low_n, n_scroll)
    s_mid = _downsample_peaks(mid_n, n_scroll)
    s_high = _downsample_peaks(high_n, n_scroll)
    s_full = _downsample_peaks(full_n, n_scroll)

    # Vectorized encoding for super fast export (<100ms per full track!)
    h31 = np.clip(np.round(s_full * 31.0), 0, 31).astype(np.uint8)
    w7 = np.clip(np.round(s_high * 7.0), 0, 7).astype(np.uint8)
    pwv3 = ((w7 << 5) | h31).tobytes()

    # PWV5: 2 bytes per entry (big-endian u16): R(3) G(3) B(3) Height(5) Pad(2)
    r3 = np.clip(np.round(s_low * 7.0), 0, 7).astype(np.uint16)
    g3 = np.clip(np.round(s_mid * 7.0), 0, 7).astype(np.uint16)
    b3_v = np.clip(np.round(s_high * 7.0), 0, 7).astype(np.uint16)
    h5 = h31.astype(np.uint16)
    pwv5_u16 = (r3 << 13) | (g3 << 10) | (b3_v << 7) | (h5 << 2)
    pwv5 = pwv5_u16.astype(">u2").tobytes()

    # PWV7: 3 bytes per entry: [mid, high, low]
    pwv7_arr = np.stack(
        [
            np.clip(np.round(s_mid * 255.0), 0, 255).astype(np.uint8),
            np.clip(np.round(s_high * 255.0), 0, 255).astype(np.uint8),
            np.clip(np.round(s_low * 255.0), 0, 255).astype(np.uint8),
        ],
        axis=1,
    )
    pwv7 = pwv7_arr.tobytes()

    return {
        "pwav": pwav,
        "pwv2": pwv2,
        "pwv3": pwv3,
        "pwv4": bytes(pwv4),
        "pwv5": pwv5,
        "pwv6": bytes(pwv6),
        "pwv7": pwv7,
    }


def analyze_full_track(
    file_path: str,
    compute_pioneer_buffers: bool = False,
    genre_tag: str = "",
    title: str = "",
) -> Dict[str, Any]:
    """Run full-track DSP analysis (BPM, first beat, Camelot key, 3-band UI waveform, energy, Drop/EDM style, auto cues)."""
    samples, sr = decode_mono_pcm(file_path, sr=22050)
    duration_sec = len(samples) / float(sr)
    if duration_sec < 1.0:
        raise RuntimeError("Audio file too short to analyze")

    low, mid, high = _compute_three_band_envelopes(samples, sr)
    full = np.abs(samples)

    raw_bpm, raw_first_beat_ms = _estimate_bpm_and_downbeat(samples, low, sr, high_env=high)
    bpm = raw_bpm
    first_beat_ms, phrases, cues = _align_downbeat_and_phrases(
        low, mid, high, full, sr, bpm, raw_first_beat_ms, duration_sec, lock_first_beat=False
    )
    camelot, musical_key = _estimate_key_camelot(samples, sr)
    edm_style, drop_profile = _build_drop_profile_and_style(
        low, mid, high, full, sr, bpm, first_beat_ms, duration_sec, phrases, genre_tag=genre_tag, title=title
    )
    mix_profile = compute_mix_profile(samples, sr, bpm, first_beat_ms, duration_sec)

    # 1200-column high-res 3-band UI waveform (matches Pioneer PWV6 overview resolution): [[low, mid, high], ...] in 0..100
    ui_bins = 1200
    u_low = _downsample_peaks(low, ui_bins)
    u_mid = _downsample_peaks(mid, ui_bins)
    u_high = _downsample_peaks(high, ui_bins)
    scale = max(1e-6, float(np.percentile(u_low + u_mid + u_high, 98)))
    waveform_ui = [
        [
            int(min(100, round((u_low[i] / scale) * 145))),
            int(min(100, round((u_mid[i] / scale) * 145))),
            int(min(100, round((u_high[i] / scale) * 145))),
        ]
        for i in range(ui_bins)
    ]

    # DJ Acoustic Energy (1..5) based on loudness density + BPM + bass weight
    rms = float(np.sqrt(np.mean(samples * samples)))
    bass_ratio = float(np.mean(low) / max(1e-6, np.mean(full)))
    raw_energy = min(1.0, rms * 3.2) * 0.55 + min(1.0, max(0.0, (bpm - 90.0) / 50.0)) * 0.25 + min(1.0, bass_ratio * 1.4) * 0.20
    energy = max(1, min(5, int(round(1 + raw_energy * 4))))

    result: Dict[str, Any] = {
        "duration": round(duration_sec, 2),
        "bpm": bpm,
        "first_beat_ms": first_beat_ms,
        "camelot": camelot,
        "musical_key": musical_key,
        "energy": energy,
        "waveform_ui": waveform_ui,
        "cues": cues,
        "phrases": phrases,
        "edm_style": edm_style,
        "drop_profile": drop_profile,
        "mix_profile": mix_profile,
        "analyzed": True,
    }
    if compute_pioneer_buffers:
        result["pioneer_waveforms"] = build_pioneer_waveforms_from_bands(low, mid, high, duration_sec)
    return result


# ==========================================
# Local Folder Scanner & Fuzzy Track Matcher
# ==========================================
def scan_music_folder(folder_path: str) -> List[Dict[str, Any]]:
    """Recursively scan a local folder for audio files and extract basic metadata."""
    root = Path(folder_path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Directory not found: {folder_path}")

    found: List[Dict[str, Any]] = []
    for dirpath, _dirnames, filenames in os.walk(root):
        # Skip hidden / Pioneer export dirs
        rel_dir = Path(dirpath).relative_to(root)
        if any(part.startswith(".") or part.upper() == "PIONEER" for part in rel_dir.parts):
            continue
        for fname in sorted(filenames):
            if fname.startswith("._") or fname.startswith("."):
                continue
            ext = Path(fname).suffix.lower()
            if ext not in AUDIO_EXTENSIONS:
                continue
            full_p = os.path.join(dirpath, fname)
            found.append(probe_audio_file(full_p))
    return found


def _normalize_for_match(text: str) -> str:
    s = str(text or "").lower()
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]|（[^）]*）|【[^】]*】", " ", s)
    s = re.sub(r"\b(original mix|extended mix|club mix|radio edit|feat\.?|ft\.?|remastered|master|hq|wav|flac|mp3)\b", " ", s)
    s = re.sub(r"[^\w\u4e00-\u9fff\u3040-\u30ff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _tokenize_match(text: str) -> List[str]:
    norm = _normalize_for_match(text)
    return [w for w in norm.split(" ") if len(w) >= 2 or re.search(r"[\u4e00-\u9fff\u3040-\u30ff]", w)]


def match_online_track_to_local(
    online_track: Dict[str, Any], local_files: List[Dict[str, Any]]
) -> Optional[Tuple[Dict[str, Any], float]]:
    """Find the best-matching local audio file for an online discovered track."""
    q_title = str(online_track.get("title") or "")
    q_artist = str(online_track.get("artist") or "")
    title_toks = _tokenize_match(q_title)
    artist_toks = _tokenize_match(q_artist)
    if not title_toks and not artist_toks:
        return None

    best_file: Optional[Dict[str, Any]] = None
    best_score = 0.0

    for lf in local_files:
        hay = _normalize_for_match(f"{lf.get('artist', '')} {lf.get('title', '')} {Path(lf.get('file_name', '')).stem}")
        if not hay:
            continue
        t_hits = sum(1 for tok in title_toks if tok in hay)
        a_hits = sum(1 for tok in artist_toks if tok in hay)
        t_ratio = t_hits / max(1, len(title_toks))
        a_ratio = a_hits / max(1, len(artist_toks)) if artist_toks else 0.5

        score = t_ratio * 0.72 + a_ratio * 0.28
        if t_ratio >= 0.5 and score > best_score:
            best_score = score
            best_file = lf

    if best_file and best_score >= 0.55:
        return best_file, round(best_score, 3)
    return None
