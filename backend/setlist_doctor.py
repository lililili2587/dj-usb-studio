"""Setlist Doctor — Comprehensive DJ Setlist Diagnosis, Bridge-Track Advisor, Rekordbox XML/M3U Importer & One-Click Optimizer."""

from __future__ import annotations

import math
import re
import statistics
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .audio_dsp import (
    EDM_STYLE_CATALOG,
    compute_timbre_similarity,
    infer_mix_profile_from_track,
    shift_camelot_key,
)


def _parse_camelot(code: str) -> Optional[Tuple[int, str]]:
    m = re.match(r"^\s*(\d{1,2})\s*([ABab])\s*$", str(code or ""))
    if not m:
        return None
    n = int(m.group(1))
    if n < 1 or n > 12:
        return None
    return n, m.group(2).upper()


def _camelot_compatible(ca: str, cb: str) -> bool:
    pa = _parse_camelot(ca)
    pb = _parse_camelot(cb)
    if not pa or not pb:
        return True
    na, la = pa
    nb, lb = pb
    cw = (nb - na) % 12
    dist = min(cw, (na - nb) % 12)
    if la == lb and dist <= 1:
        return True
    if la != lb and dist == 0:
        return True
    if la == lb and cw == 2:
        return True
    return False


def _suggest_transpose_semitones(ref_cam: str, target_cam: str) -> Tuple[int, str]:
    if not _parse_camelot(ref_cam) or not _parse_camelot(target_cam):
        return 0, ""
    if _camelot_compatible(ref_cam, target_cam):
        return 0, target_cam
    for delta in (1, -1, 2, -2, 3, -3):
        shifted, _ = shift_camelot_key(target_cam, delta)
        if shifted and _camelot_compatible(ref_cam, shifted):
            return delta, shifted
    return 0, ""


def _best_bpm_match(bpm_a: float, bpm_b: float) -> Dict[str, Any]:
    a = float(bpm_a or 0.0)
    b = float(bpm_b or 0.0)
    if a < 45.0 or b < 45.0:
        return {"pct": 0.0, "mode": "direct", "can_beatmatch": True, "smooth": True}
    cands = [
        ("direct", a / b),
        ("double", a / (b * 2.0)),
        ("half", a / (b * 0.5)),
    ]
    cands.sort(key=lambda x: abs(x[1] - 1.0))
    mode, ratio = cands[0]
    pct = round((ratio - 1.0) * 100.0, 2)
    return {
        "pct": pct,
        "mode": mode,
        "can_beatmatch": abs(pct) <= 10.0,
        "smooth": abs(pct) <= 6.0,
    }


def evaluate_target_bpm_fit(raw_bpm: float, target_bpm: float, tolerance_pct: float = 8.0) -> Dict[str, Any]:
    """Evaluate how cleanly a track can be pitched up/down to a locked Target Set BPM."""
    b = float(raw_bpm or 0.0)
    t = float(target_bpm or 0.0)
    tol = max(3.0, min(12.0, float(tolerance_pct or 8.0)))
    if b < 45.0 or t < 45.0:
        return {
            "raw_bpm": b,
            "target_bpm": t,
            "effective_rate": 1.0,
            "pct_shift": 0.0,
            "mode": "direct",
            "zone": "green",
            "fits": True,
        }
    cands = [
        ("direct", t / b),
        ("double", t / (b * 2.0)),
        ("half", t / (b * 0.5)),
    ]
    cands.sort(key=lambda x: abs(x[1] - 1.0))
    mode, ratio = cands[0]
    pct = round((ratio - 1.0) * 100.0, 2)
    abs_pct = abs(pct)
    zone = "green" if abs_pct <= 4.0 else ("amber" if abs_pct <= tol else "red")
    return {
        "raw_bpm": round(b, 2),
        "target_bpm": round(t, 1),
        "effective_rate": round(max(0.88, min(1.12, ratio)), 5),
        "pct_shift": pct,
        "mode": mode,
        "zone": zone,
        "fits": abs_pct <= tol,
    }


def compute_optimal_target_bpm(tracks: List[Dict[str, Any]], tolerance_pct: float = 8.0) -> float:
    """Find the single Target Set BPM (in 0.5 BPM steps) that locks the most tracks with minimal average pitch stretch."""
    bpms = [float(t.get("bpm") or 0.0) for t in tracks if t.get("file_path") and float(t.get("bpm") or 0.0) >= 45.0]
    if not bpms:
        return 128.0
    if len(bpms) == 1:
        return round(bpms[0] * 2.0) / 2.0

    # Build candidate BPM grid around each track's raw BPM + median
    cands = set()
    for b in bpms:
        base = round(b * 2.0) / 2.0
        for off in (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0):
            v = base + off
            if 75.0 <= v <= 185.0:
                cands.add(v)
    med = round(statistics.median(bpms) * 2.0) / 2.0
    if 75.0 <= med <= 185.0:
        cands.add(med)

    best_bpm = med if 75.0 <= med <= 185.0 else 128.0
    best_score = -1e9
    for cand in sorted(cands):
        fit_cnt = 0
        green_cnt = 0
        stretch_sum = 0.0
        for b in bpms:
            f = evaluate_target_bpm_fit(b, cand, tolerance_pct)
            if f["fits"]:
                fit_cnt += 1
                stretch_sum += abs(f["pct_shift"])
                if f["zone"] == "green":
                    green_cnt += 1
        # Prioritize maximum track coverage, then green-zone count, then smallest average pitch stretch
        sc = fit_cnt * 100.0 + green_cnt * 14.0 - stretch_sum * 1.8 - abs(cand - med) * 0.25
        if sc > best_score:
            best_score = sc
            best_bpm = cand
    return round(float(best_bpm), 1)


def _norm_key(title: str, artist: str) -> str:
    s = f"{artist or ''} {title or ''}".lower()
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", s)
    s = re.sub(r"[^\w\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _detect_octave_suspects(tracks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    bpms = [float(t.get("bpm") or 0.0) for t in tracks if t.get("file_path") and float(t.get("bpm") or 0.0) >= 45.0]
    if len(bpms) < 3:
        return []
    med = statistics.median(bpms)
    suspects: List[Dict[str, Any]] = []
    for idx, t in enumerate(tracks):
        bpm = float(t.get("bpm") or 0.0)
        if not t.get("file_path") or bpm < 45.0:
            continue
        # If doubling brings it within 14% of set median and within valid 95..198 BPM
        if bpm <= 102.0 and bpm * 2.0 <= 198.0 and abs(bpm * 2.0 - med) / max(60.0, med) <= 0.14 and abs(bpm - med) / max(60.0, med) >= 0.30:
            suspects.append({
                "index": idx,
                "track": t,
                "action": "double",
                "current_bpm": bpm,
                "suggested_bpm": round(bpm * 2.0, 1),
                "median_bpm": round(med, 1),
            })
        elif bpm >= 158.0 and bpm * 0.5 >= 75.0 and abs(bpm * 0.5 - med) / max(60.0, med) <= 0.14 and abs(bpm - med) / max(60.0, med) >= 0.30:
            suspects.append({
                "index": idx,
                "track": t,
                "action": "half",
                "current_bpm": bpm,
                "suggested_bpm": round(bpm * 0.5, 1),
                "median_bpm": round(med, 1),
            })
    return suspects


def _sequence_tracks(
    tracks: List[Dict[str, Any]],
    curve: str = "warmup",
    target_bpm: Optional[float] = None,
    tolerance_pct: float = 8.0,
) -> List[Dict[str, Any]]:
    if len(tracks) <= 2:
        return list(tracks)

    # 5th Club Mode: Constant Set BPM Lock — all tracks within +/-tolerance_pct of target_bpm
    # share one locked dancefloor tempo, freeing sequencing to focus on Camelot harmony + energy arc!
    if curve == "constant_bpm":
        anchor = float(target_bpm) if (target_bpm and float(target_bpm) >= 50.0) else compute_optimal_target_bpm(tracks, tolerance_pct)
        in_pool: List[Dict[str, Any]] = []
        outliers: List[Dict[str, Any]] = []
        for t in tracks:
            f = evaluate_target_bpm_fit(float(t.get("bpm") or 0.0), anchor, tolerance_pct)
            if f["fits"]:
                in_pool.append(t)
            else:
                outliers.append(t)

        def _order_locked_group(group: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            if len(group) <= 2:
                return list(group)
            pool = list(group)
            pool.sort(key=lambda t: (int(t.get("energy") or 3), abs(evaluate_target_bpm_fit(float(t.get("bpm") or anchor), anchor, tolerance_pct)["pct_shift"])))
            out = [pool.pop(0)]
            total = len(group)
            while pool:
                prev = out[-1]
                pos_frac = len(out) / max(1, total - 1)
                target_e = 1.8 + pos_frac * 3.0
                pa = _parse_camelot(prev.get("camelot", ""))
                best_i = 0
                best_s = -1e9
                for i, cand in enumerate(pool):
                    s = 0.0
                    pb = _parse_camelot(cand.get("camelot", ""))
                    if pa and pb:
                        cw = (pb[0] - pa[0]) % 12
                        dist = min(cw, (pa[0] - pb[0]) % 12)
                        if dist == 0 and pa[1] == pb[1]:
                            s += 62.0
                        elif dist == 0 and pa[1] != pb[1]:
                            s += 56.0
                        elif dist == 1 and pa[1] == pb[1]:
                            s += 50.0
                        elif cw == 2 and pa[1] == pb[1]:
                            s += 30.0
                        else:
                            s -= dist * 9.0
                    # Prefer smooth energy climb + minimal pitch stretch tie-breaker
                    s += 14.0 - abs(float(cand.get("energy") or 3) - target_e) * 4.8
                    fit = evaluate_target_bpm_fit(float(cand.get("bpm") or anchor), anchor, tolerance_pct)
                    s -= abs(fit["pct_shift"]) * 0.9
                    if prev.get("edm_style") and prev.get("edm_style") == cand.get("edm_style"):
                        s += 8.0
                    # Plan A: Timbre continuity reward so cold/dark/warm/bright sonic atmosphere flows naturally
                    t_sim, _ = compute_timbre_similarity(
                        infer_mix_profile_from_track(prev), infer_mix_profile_from_track(cand)
                    )
                    s += (t_sim - 65.0) * 0.25
                    if s > best_s:
                        best_s = s
                        best_i = i
                out.append(pool.pop(best_i))
            return out

        ordered_main = _order_locked_group(in_pool)
        outliers.sort(key=lambda t: float(t.get("bpm") or 0.0))
        return ordered_main + outliers

    pool = list(tracks)
    n = len(pool)

    if curve == "bpm_smooth":
        pool.sort(key=lambda t: (float(t.get("bpm") or 124.0), int(t.get("energy") or 3)))
    elif curve == "harmonic_dark":
        pool.sort(key=lambda t: (int(t.get("energy") or 3), str(t.get("camelot") or "99")))
    else:
        pool.sort(key=lambda t: (int(t.get("energy") or 3), float(t.get("bpm") or 120.0)))

    ordered = [pool.pop(0)]
    while pool:
        prev = ordered[-1]
        pos_frac = len(ordered) / max(1, n - 1)
        if curve == "warmup":
            target_e = 1.6 + pos_frac * 3.2
        elif curve == "peak_wave":
            if pos_frac < 0.35:
                target_e = 2.0 + (pos_frac / 0.35) * 2.8
            elif pos_frac < 0.58:
                target_e = 4.8 - ((pos_frac - 0.35) / 0.23) * 2.0
            elif pos_frac < 0.84:
                target_e = 2.8 + ((pos_frac - 0.58) / 0.26) * 2.2
            else:
                target_e = 5.0 - ((pos_frac - 0.84) / 0.16) * 1.8
        elif curve == "harmonic_dark":
            target_e = 2.6 + math.sin(pos_frac * math.pi) * 1.6
        else:
            target_e = float(prev.get("energy") or 3)

        best_idx = 0
        best_score = -1e9
        pa = _parse_camelot(prev.get("camelot", ""))
        harm_w = 1.55 if curve == "harmonic_dark" else 1.0

        for i, cand in enumerate(pool):
            score = 0.0
            pb = _parse_camelot(cand.get("camelot", ""))
            if pa and pb:
                cw = (pb[0] - pa[0]) % 12
                dist = min(cw, (pa[0] - pb[0]) % 12)
                if dist == 0 and pa[1] == pb[1]:
                    score += 44.0 * harm_w
                elif dist == 0 and pa[1] != pb[1]:
                    score += 40.0 * harm_w
                elif dist == 1 and pa[1] == pb[1]:
                    score += 36.0 * harm_w
                elif cw == 2 and pa[1] == pb[1]:
                    score += 22.0 * harm_w
                else:
                    score -= dist * 6.5 * harm_w

            bpm_a = float(prev.get("bpm") or 0.0)
            bpm_b = float(cand.get("bpm") or 0.0)
            if bpm_a >= 45.0 and bpm_b >= 45.0:
                if curve == "harmonic_dark":
                    bm = _best_bpm_match(bpm_a, bpm_b)
                    score += max(-10.0, 22.0 - abs(bm["pct"]) * 2.1) if bm["can_beatmatch"] else -26.0
                elif curve == "bpm_smooth":
                    pct = abs(bpm_b - bpm_a) / bpm_a * 100.0
                    score += (36.0 - pct * 5.0) if pct <= 4.0 else (-16.0 - pct * 3.5)
                else:
                    diff = abs(bpm_b - bpm_a)
                    score += max(-30.0, 26.0 - diff * 2.2)

            if prev.get("edm_style") and cand.get("edm_style") and prev.get("edm_style") == cand.get("edm_style"):
                score += 6.0
            # Plan A: Timbre atmosphere continuity
            t_sim, _ = compute_timbre_similarity(
                infer_mix_profile_from_track(prev), infer_mix_profile_from_track(cand)
            )
            score += (t_sim - 65.0) * 0.22

            cand_e = float(cand.get("energy") or 3)
            e_gap = abs(cand_e - target_e)
            score += (16.0 - e_gap * 7.0) if curve == "peak_wave" else (10.0 - e_gap * 4.0)

            if score > best_score:
                best_score = score
                best_idx = i
        ordered.append(pool.pop(best_idx))
    return ordered


def _score_setlist_core(
    tracks: List[Dict[str, Any]],
    target_bpm: Optional[float] = None,
    tolerance_pct: float = 8.0,
) -> Dict[str, Any]:
    playable = [t for t in tracks if t.get("file_path")]
    n_total = len(tracks)
    n_play = len(playable)
    if n_play == 0:
        return {
            "overall": 0,
            "grade": "D",
            "subscores": {"harmony": 0, "bpm_flow": 0, "energy_arc": 0, "transition_readiness": 0, "hardware_safety": 0},
            "clashes": 0,
            "cliffs": 0,
            "style_jumps": 0,
        }

    if n_play == 1:
        t = playable[0]
        hw = 100 - (0 if t.get("artwork_file") else 15) - (0 if t.get("xdj_native", True) else 15)
        tr_r = 100 if (t.get("cues") and len(t.get("cues") or []) >= 2) else 65
        overall = int(round(0.30 * 80 + 0.25 * 80 + 0.15 * 80 + 0.15 * tr_r + 0.15 * hw))
        return {
            "overall": overall,
            "grade": "A" if overall >= 85 else "B",
            "subscores": {"harmony": 80, "bpm_flow": 80, "energy_arc": 80, "transition_readiness": tr_r, "hardware_safety": hw},
            "clashes": 0,
            "cliffs": 0,
            "style_jumps": 0,
        }

    n_pairs = n_play - 1
    clashes = 0
    cliffs = 0
    rough_bpms = 0
    style_jumps = 0
    known_key_pairs = 0
    use_locked = bool(target_bpm and float(target_bpm) >= 50.0)
    t_bpm = float(target_bpm or 0.0)

    for i in range(n_pairs):
        a = playable[i]
        b = playable[i + 1]
        if a.get("camelot") and b.get("camelot"):
            known_key_pairs += 1
            if not _camelot_compatible(a["camelot"], b["camelot"]):
                clashes += 1

        if use_locked:
            fa = evaluate_target_bpm_fit(a.get("bpm", 0), t_bpm, tolerance_pct)
            fb = evaluate_target_bpm_fit(b.get("bpm", 0), t_bpm, tolerance_pct)
            if fa["fits"] and fb["fits"]:
                # Both tracks are locked to the exact same Target Set BPM!
                if fa["zone"] == "amber" or fb["zone"] == "amber":
                    rough_bpms += 0.25
            else:
                bm = _best_bpm_match(a.get("bpm", 0), b.get("bpm", 0))
                if not bm["can_beatmatch"]:
                    cliffs += 1
                elif not bm["smooth"]:
                    rough_bpms += 1
        else:
            bm = _best_bpm_match(a.get("bpm", 0), b.get("bpm", 0))
            if not bm["can_beatmatch"]:
                cliffs += 1
            elif not bm["smooth"]:
                rough_bpms += 1

        sa = a.get("edm_style") or ""
        sb = b.get("edm_style") or ""
        if sa and sb and sa != sb:
            bm_check = _best_bpm_match(a.get("bpm", 0), b.get("bpm", 0))
            if {sa, sb} & {"dnb"} and not bm_check["can_beatmatch"]:
                style_jumps += 1

    # 1. Harmony score
    harmony_score = max(0, min(100, int(round(100.0 - (clashes / max(1, n_pairs)) * 88.0))))
    if known_key_pairs == 0:
        harmony_score = 65

    # 2. BPM Flow score
    bpm_penalty = (cliffs * 1.0 + rough_bpms * 0.35) / max(1, n_pairs)
    bpm_score = max(0, min(100, int(round(100.0 - bpm_penalty * 92.0))))

    # 3. Energy Arc score
    energies = [int(t.get("energy") or 3) for t in playable]
    energy_score = 92
    if n_play >= 5 and energies[0] >= 5:
        energy_score -= 14
    max_streak_5 = 0
    cur_streak_5 = 0
    roller_jumps = 0
    for idx_e, ev in enumerate(energies):
        if ev >= 5:
            cur_streak_5 += 1
            max_streak_5 = max(max_streak_5, cur_streak_5)
        else:
            cur_streak_5 = 0
        if idx_e > 0 and abs(ev - energies[idx_e - 1]) >= 3:
            roller_jumps += 1
    if max_streak_5 >= 4:
        energy_score -= min(24, (max_streak_5 - 3) * 10)
    if roller_jumps > 0:
        energy_score -= min(25, roller_jumps * 10)
    if n_play >= 4 and len(set(energies)) == 1:
        energy_score -= 10
    energy_score = max(25, min(100, energy_score))

    # 4. Transition Readiness (Hot Cues + analyzed + style continuity)
    with_cues = sum(1 for t in playable if len(t.get("cues") or []) >= 2)
    analyzed_cnt = sum(1 for t in playable if t.get("analyzed"))
    cue_ratio = with_cues / max(1, n_play)
    ana_ratio = analyzed_cnt / max(1, n_play)
    trans_score = int(round(50.0 * cue_ratio + 40.0 * ana_ratio + 10.0 * max(0.0, 1.0 - style_jumps / max(1, n_pairs))))
    trans_score = max(20, min(100, trans_score))

    # 5. Hardware & Metadata Safety (missing files, artwork, duplicates, E-8305 format)
    missing_files = n_total - n_play
    missing_art = sum(1 for t in playable if not t.get("artwork_file"))
    need_transcode = sum(1 for t in playable if not t.get("xdj_native", True))
    seen_keys = set()
    dup_cnt = 0
    for t in tracks:
        nk = _norm_key(t.get("title", ""), t.get("artist", ""))
        if nk and nk in seen_keys:
            dup_cnt += 1
        elif nk:
            seen_keys.add(nk)

    hw_score = 100
    hw_score -= min(35, missing_files * 12)
    hw_score -= min(20, dup_cnt * 10)
    hw_score -= min(22, int(round((missing_art / max(1, n_play)) * 22)))
    hw_score -= min(18, int(round((need_transcode / max(1, n_play)) * 18)))
    hw_score = max(20, min(100, hw_score))

    overall = int(round(
        0.30 * harmony_score
        + 0.25 * bpm_score
        + 0.15 * energy_score
        + 0.15 * trans_score
        + 0.15 * hw_score
    ))
    grade = "S" if overall >= 92 else "A" if overall >= 82 else "B" if overall >= 70 else "C" if overall >= 56 else "D"

    return {
        "overall": overall,
        "grade": grade,
        "subscores": {
            "harmony": harmony_score,
            "bpm_flow": bpm_score,
            "energy_arc": energy_score,
            "transition_readiness": trans_score,
            "hardware_safety": hw_score,
        },
        "clashes": clashes,
        "cliffs": cliffs,
        "style_jumps": style_jumps,
    }


def diagnose_setlist(
    tracks: List[Dict[str, Any]],
    curve: str = "auto",
    target_bpm: Optional[float] = None,
    tolerance_pct: float = 8.0,
) -> Dict[str, Any]:
    """Run a comprehensive DJ Setlist Doctor diagnosis + Target BPM Lock analysis + Before/After optimization preview."""
    playable = [t for t in tracks if t.get("file_path")]
    tol = max(3.0, min(12.0, float(tolerance_pct or 8.0)))
    auto_best_bpm = compute_optimal_target_bpm(playable, tol)
    active_target_bpm = float(target_bpm) if (target_bpm and float(target_bpm) >= 50.0) else (auto_best_bpm if curve == "constant_bpm" else None)

    core = _score_setlist_core(tracks, target_bpm=active_target_bpm, tolerance_pct=tol)
    issues: List[Dict[str, Any]] = []
    bridge_suggestions: List[Dict[str, Any]] = []

    # Target Set BPM Coverage Analysis (always calculated so DJ can see how cleanly their set locks to one BPM!)
    eval_bpm = active_target_bpm or auto_best_bpm
    tracks_fit: Dict[str, Dict[str, Any]] = {}
    green_cnt = 0
    amber_down_cnt = 0
    amber_up_cnt = 0
    outlier_tracks: List[Tuple[int, Dict[str, Any], Dict[str, Any]]] = []
    for idx_f, t in enumerate(playable):
        fit = evaluate_target_bpm_fit(float(t.get("bpm") or 0.0), eval_bpm, tol)
        tracks_fit[t["id"]] = fit
        if fit["zone"] == "green":
            green_cnt += 1
        elif fit["zone"] == "amber":
            if fit["pct_shift"] < 0:
                amber_down_cnt += 1
            else:
                amber_up_cnt += 1
        else:
            outlier_tracks.append((idx_f, t, fit))

    in_pool_cnt = green_cnt + amber_down_cnt + amber_up_cnt
    coverage_pct = int(round((in_pool_cnt / max(1, len(playable))) * 100)) if playable else 0
    target_bpm_analysis = {
        "locked": bool(active_target_bpm),
        "target_bpm": round(eval_bpm, 1),
        "auto_recommended_bpm": round(auto_best_bpm, 1),
        "tolerance_pct": tol,
        "in_pool_count": in_pool_cnt,
        "green_count": green_cnt,
        "amber_pitchdown_count": amber_down_cnt,
        "amber_pitchup_count": amber_up_cnt,
        "outlier_count": len(outlier_tracks),
        "coverage_pct": coverage_pct,
        "tracks_fit": tracks_fit,
    }

    if active_target_bpm and outlier_tracks:
        for idx_o, tr_o, fit_o in outlier_tracks:
            issues.append({
                "id": f"outlier-{tr_o['id']}",
                "category": "bpm",
                "severity": "warning",
                "title_zh": f"超出主速度 {eval_bpm:.1f} BPM 舒适区：#{idx_o + 1} {tr_o.get('title')} ({float(tr_o.get('bpm') or 0):.1f} BPM)",
                "detail_zh": f"需变速 {fit_o['pct_shift']:+.1f}%（超出 ±{tol:.0f}% 恒速容差），强行拉速会影响音质。",
                "fix_hint_zh": "使用「恒速锁拍流」重排会自动把它归到压轴变速段，或替换为接近主速度的曲目。",
                "track_indices": [idx_o],
                "track_a_id": tr_o["id"],
                "fix_action": "reorder",
                "fix_params": {"curve": "constant_bpm"},
            })

    # 1. Duplicate track detection
    seen: Dict[str, int] = {}
    duplicate_ids: List[str] = []
    for idx, t in enumerate(tracks):
        nk = _norm_key(t.get("title", ""), t.get("artist", ""))
        if not nk:
            continue
        if nk in seen:
            duplicate_ids.append(t["id"])
            issues.append({
                "id": f"dup-{t['id']}",
                "category": "hygiene",
                "severity": "warning",
                "title_zh": f"重复曲目：#{idx + 1} 与 #{seen[nk] + 1} 相同",
                "detail_zh": f"「{t.get('artist')} - {t.get('title')}」在歌单中出现了多次，现场容易误放。",
                "fix_hint_zh": "可一键移除重复项",
                "track_indices": [seen[nk], idx],
                "track_a_id": tracks[seen[nk]]["id"],
                "track_b_id": t["id"],
                "fix_action": "remove_duplicate",
                "fix_params": {"track_id": t["id"]},
            })
        else:
            seen[nk] = idx

    # 2. Missing local files
    missing_files = [t for t in tracks if not t.get("file_path")]
    if missing_files:
        issues.append({
            "id": "missing-files",
            "category": "hardware",
            "severity": "critical",
            "title_zh": f"有 {len(missing_files)} 首曲目缺少本地音频文件",
            "detail_zh": "这些在线导入的曲目尚未绑定本机 WAV/MP3/FLAC，无法在 XDJ-RX3 导出时写入 U 盘。",
            "fix_hint_zh": "点击顶部「扫描本地音乐」或直接将音频拖到对应卡片上绑定。",
            "track_indices": [],
            "fix_action": "info",
            "fix_params": {},
        })

    # 3. Octave BPM suspects (e.g. 180 read as 90 inside a 135-175 BPM set)
    octave_suspects = _detect_octave_suspects(playable)
    for sus in octave_suspects:
        t = sus["track"]
        act = sus["action"]
        lbl = "×2" if act == "double" else "÷2"
        issues.append({
            "id": f"oct-{t['id']}",
            "category": "bpm",
            "severity": "warning",
            "title_zh": f"疑似倍速/半速误判：#{sus['index'] + 1} {t.get('title')}",
            "detail_zh": f"本曲识别为 {sus['current_bpm']:.1f} BPM，与整场中位速度 {sus['median_bpm']:.1f} BPM 相差接近一倍，建议修正为 {sus['suggested_bpm']:.1f} BPM。",
            "fix_hint_zh": f"点击一键 {lbl} 修正并同步重对齐网格",
            "track_indices": [sus["index"]],
            "track_a_id": t["id"],
            "fix_action": f"bpm_{act}",
            "fix_params": {"track_id": t["id"], "action": act},
        })

    # 4. Pairwise transition audit (BPM cliffs + Camelot clashes + Bridge track recipes)
    for i in range(len(playable) - 1):
        a = playable[i]
        b = playable[i + 1]
        bm = _best_bpm_match(a.get("bpm", 0), b.get("bpm", 0))
        both_locked_ok = bool(active_target_bpm and tracks_fit.get(a["id"], {}).get("fits") and tracks_fit.get(b["id"], {}).get("fits"))
        key_ok = _camelot_compatible(a.get("camelot", ""), b.get("camelot", ""))

        if not both_locked_ok and not bm["can_beatmatch"]:
            bpm_a = float(a.get("bpm") or 124.0)
            bpm_b = float(b.get("bpm") or 124.0)
            mid_lo = round(min(bpm_a, bpm_b) + abs(bpm_b - bpm_a) * 0.35)
            mid_hi = round(min(bpm_a, bpm_b) + abs(bpm_b - bpm_a) * 0.65)
            bridge_keys = [k for k in (a.get("camelot"), b.get("camelot")) if k]
            style_hint = EDM_STYLE_CATALOG.get(b.get("edm_style") or "", {}).get("short", "Club")
            issues.append({
                "id": f"cliff-{a['id']}-{b['id']}",
                "category": "bpm",
                "severity": "critical",
                "title_zh": f"BPM 断崖跳变：#{i + 1} → #{i + 2}（{bpm_a:.1f} → {bpm_b:.1f} BPM）",
                "detail_zh": f"「{a.get('title')}」到「{b.get('title')}」速度差达 {bm['pct']:+.1f}%（超出 ±10% 锁拍区间），无法直接长混对拍。",
                "fix_hint_zh": f"建议一键重排消除断崖，或在中间补 1 首 {mid_lo}–{mid_hi} BPM 过桥曲，或用 Echo Out 硬切。",
                "track_indices": [i, i + 1],
                "track_a_id": a["id"],
                "track_b_id": b["id"],
                "fix_action": "audition",
                "fix_params": {"track_a_id": a["id"], "track_b_id": b["id"]},
            })
            bridge_suggestions.append({
                "after_index": i + 1,
                "before_index": i + 2,
                "from_title": a.get("title", ""),
                "to_title": b.get("title", ""),
                "target_bpm_range": f"{mid_lo}–{mid_hi} BPM",
                "target_keys": " / ".join(dict.fromkeys(bridge_keys)) or "任意相近调性",
                "target_style": style_hint,
                "recipe_zh": f"在 #{i + 1}「{a.get('title')}」与 #{i + 2}「{b.get('title')}」之间，建议插入 1 首 {mid_lo}–{mid_hi} BPM · {'/'.join(dict.fromkeys(bridge_keys)) or '相近调性'} 的 {style_hint} 过桥曲。",
            })
        elif not key_ok:
            semi, target_cam = _suggest_transpose_semitones(a.get("camelot", ""), b.get("camelot", ""))
            fix_txt = f"一键将下首改调 {semi:+d}st → {target_cam} 即和谐" if semi else "建议重排顺序，或用 Echo Out / 滤波避开旋律叠轨"
            issues.append({
                "id": f"clash-{a['id']}-{b['id']}",
                "category": "harmony",
                "severity": "warning",
                "title_zh": f"调性碰撞：#{i + 1} ({a.get('camelot')}) → #{i + 2} ({b.get('camelot')})",
                "detail_zh": f"「{a.get('title')}」接「{b.get('title')}」Camelot 跨度较大，旋律叠轨容易不和谐。",
                "fix_hint_zh": fix_txt,
                "track_indices": [i, i + 1],
                "track_a_id": a["id"],
                "track_b_id": b["id"],
                "fix_action": "transpose" if semi else "audition",
                "fix_params": {
                    "track_id": b["id"],
                    "semitones": semi,
                    "target_camelot": target_cam,
                    "track_a_id": a["id"],
                    "track_b_id": b["id"],
                },
            })

        # Plan A: Timbre atmosphere chasm & high vocal-overlap risk audit
        mp_a = infer_mix_profile_from_track(a)
        mp_b = infer_mix_profile_from_track(b)
        t_sim, _ = compute_timbre_similarity(mp_a, mp_b)
        mood_a = (mp_a.get("timbre") or {}).get("mood_tag") or "均衡"
        mood_b = (mp_b.get("timbre") or {}).get("mood_tag") or "均衡"
        if t_sim < 62:
            issues.append({
                "id": f"timbre-{a['id']}-{b['id']}",
                "category": "timbre",
                "severity": "tip",
                "title_zh": f"音色氛围跨度大：#{i + 1} ({mood_a}) → #{i + 2} ({mood_b})",
                "detail_zh": f"「{a.get('title')}」到「{b.get('title')}」音色相似度仅 {t_sim}%，即使同速同调也可能感觉冷暖跳变。",
                "fix_hint_zh": "建议用高通/低通滤波雕塑或冷峻回声雾化过渡，或按音色流微调顺序。",
                "track_indices": [i, i + 1],
                "track_a_id": a["id"],
                "track_b_id": b["id"],
                "fix_action": "audition",
                "fix_params": {"track_a_id": a["id"], "track_b_id": b["id"]},
            })
        bars_a = mp_a.get("bars") or []
        bars_b = mp_b.get("bars") or []
        if len(bars_a) >= 3 and len(bars_b) >= 2:
            tail_v = sum(float(x.get("vocal") or 0) for x in bars_a[-2:]) / 2.0
            head_v = float(bars_b[0].get("vocal") or 0)
            if tail_v >= 0.52 and head_v >= 0.50:
                issues.append({
                    "id": f"vocal-{a['id']}-{b['id']}",
                    "category": "vocal",
                    "severity": "warning",
                    "title_zh": f"高风险人声撞车：#{i + 1} 尾奏有人声 × #{i + 2} 开头直接开口",
                    "detail_zh": f"「{a.get('title')}」尾段持续有人声，而「{b.get('title')}」前 4 小节即有人声进入，常规叠轨易打架。",
                    "fix_hint_zh": "点试听即可自动启用滑窗防撞移位，或选用「人声避让中频雕刻 / Echo Out」。",
                    "track_indices": [i, i + 1],
                    "track_a_id": a["id"],
                    "track_b_id": b["id"],
                    "fix_action": "audition",
                    "fix_params": {"track_a_id": a["id"], "track_b_id": b["id"]},
                })

    # 5. Energy pacing & dancefloor flow analysis
    energies = [int(t.get("energy") or 3) for t in playable]
    if len(playable) >= 5 and energies[0] >= 5:
        issues.append({
            "id": "energy-hot-open",
            "category": "energy",
            "severity": "tip",
            "title_zh": f"开场能量偏满：第 1 首「{playable[0].get('title')}」已是 E5 峰值",
            "detail_zh": "首曲直接满能量开炸会让后续 Set 缺乏爬升空间，建议先用 E2–E3 暖场曲建立律动。",
            "fix_hint_zh": "使用「暖场渐升」或「炸场双峰」曲线一键重排。",
            "track_indices": [0],
            "fix_action": "reorder",
            "fix_params": {"curve": "warmup"},
        })
    streak = 0
    for idx_e, ev in enumerate(energies):
        streak = streak + 1 if ev >= 5 else 0
        if streak == 4:
            issues.append({
                "id": f"energy-fatigue-{idx_e}",
                "category": "energy",
                "severity": "tip",
                "title_zh": f"高能连续轰炸：#{idx_e - 2}–#{idx_e + 1} 连续 4 首 E5 峰值",
                "detail_zh": "舞池持续高能容易审美疲劳，建议穿插 1 首 E3 缓冲/Break 曲拉出呼吸感。",
                "fix_hint_zh": "选择「炸场双峰」曲线自动安排峰值与缓冲呼吸。",
                "track_indices": [idx_e - 3, idx_e - 2, idx_e - 1, idx_e],
                "fix_action": "reorder",
                "fix_params": {"curve": "peak_wave"},
            })
            break

    # 6. Hot Cue coverage, artwork & XDJ-RX3 hardware safety
    missing_cues_cnt = sum(1 for t in playable if len(t.get("cues") or []) < 2)
    if missing_cues_cnt > 0:
        issues.append({
            "id": "missing-cues",
            "category": "readiness",
            "severity": "tip",
            "title_zh": f"{missing_cues_cnt} 首曲目尚未写入完整混音 Hot Cue",
            "detail_zh": "提前写入每首衔接的 Mix Out (Cue D) 与 Mix In (Cue A)，插上 XDJ-RX3 即可盲操踩拍进场。",
            "fix_hint_zh": "勾选「自动写入全单 Mix Out / Mix In Hot Cue」一键补齐。",
            "track_indices": [],
            "fix_action": "write_cues",
            "fix_params": {},
        })

    missing_art_cnt = sum(1 for t in playable if not t.get("artwork_file"))
    if missing_art_cnt > 0:
        issues.append({
            "id": "missing-art",
            "category": "hygiene",
            "severity": "tip",
            "title_zh": f"{missing_art_cnt} 首曲目缺少封面图片",
            "detail_zh": "无封面曲目在 XDJ-RX3 触屏浏览时辨识度较低，一键联网可自动补齐 600px 高清封面与专辑信息。",
            "fix_hint_zh": "点击下方「一键补全封面」自动匹配。",
            "track_indices": [],
            "fix_action": "enrich",
            "fix_params": {},
        })

    risky_fmt = [t for t in playable if not t.get("xdj_native", True)]
    if risky_fmt:
        issues.append({
            "id": "xdj-format-risk",
            "category": "hardware",
            "severity": "tip",
            "title_zh": f"{len(risky_fmt)} 首曲目为高危格式（真机可能报 E-8305）",
            "detail_zh": "检测到非 16-bit 44.1kHz 标准音频（如 32-bit float WAV / 96kHz / OGG / ALAC）。好消息：使用本软件导出 XDJ-RX3 U 盘时会自动无损转码保护。",
            "fix_hint_zh": "导出 U 盘时自动转码，无需手工处理。",
            "track_indices": [],
            "fix_action": "info",
            "fix_params": {},
        })

    # 7. Simulate optimal re-order & compute exact Before -> After score preview
    dark_cnt = sum(1 for t in playable if t.get("edm_style") == "darkwave")
    candidate_curves = ["constant_bpm", "warmup", "peak_wave", "harmonic_dark", "bpm_smooth"] if curve == "auto" else [curve]

    # Build virtual post-fix playable tracks (deduped + octave-fixed + cues filled) for accurate After score
    dup_set = set(duplicate_ids)
    oct_map = {s["track"]["id"]: s["suggested_bpm"] for s in octave_suspects}
    sim_base = []
    for t in playable:
        if t["id"] in dup_set:
            continue
        tc = dict(t)
        if tc["id"] in oct_map:
            tc["bpm"] = oct_map[tc["id"]]
        if len(tc.get("cues") or []) < 2:
            tc["cues"] = [{"hot_cue": 1, "time_ms": 0}, {"hot_cue": 4, "time_ms": 60000}]
        sim_base.append(tc)

    best_curve = "constant_bpm" if active_target_bpm else ("harmonic_dark" if (curve == "auto" and playable and dark_cnt / len(playable) >= 0.4) else candidate_curves[0])
    best_ordered = _sequence_tracks(sim_base, best_curve, target_bpm=eval_bpm, tolerance_pct=tol)
    best_after = _score_setlist_core(best_ordered, target_bpm=eval_bpm if best_curve == "constant_bpm" else active_target_bpm, tolerance_pct=tol)

    if curve == "auto" and len(sim_base) >= 3:
        for cv in candidate_curves:
            cand_ord = _sequence_tracks(sim_base, cv, target_bpm=eval_bpm, tolerance_pct=tol)
            cand_sc = _score_setlist_core(cand_ord, target_bpm=eval_bpm if cv == "constant_bpm" else active_target_bpm, tolerance_pct=tol)
            bias = 2 if (cv == "harmonic_dark" and dark_cnt / max(1, len(playable)) >= 0.4) else 0
            best_bias = 2 if (best_curve == "harmonic_dark" and dark_cnt / max(1, len(playable)) >= 0.4) else 0
            if cand_sc["overall"] + bias > best_after["overall"] + best_bias:
                best_curve = cv
                best_ordered = cand_ord
                best_after = cand_sc

    # Preserve any unmatched tracks at the end of optimized_track_ids
    opt_ids = [t["id"] for t in best_ordered] + [t["id"] for t in missing_files if t["id"] not in dup_set]

    sev_rank = {"critical": 0, "warning": 1, "tip": 2}
    issues.sort(key=lambda x: sev_rank.get(x["severity"], 9))

    total_sec = sum(float(t.get("duration") or 0.0) for t in playable)
    style_counts: Dict[str, int] = {}
    for t in playable:
        s = t.get("edm_style") or "house"
        style_counts[s] = style_counts.get(s, 0) + 1

    return {
        "ok": True,
        "track_count": len(tracks),
        "playable_count": len(playable),
        "total_duration_min": round(total_sec / 60.0, 1),
        "style_distribution": style_counts,
        "overall_score": core["overall"],
        "grade": core["grade"],
        "subscores": core["subscores"],
        "issues": issues,
        "bridge_suggestions": bridge_suggestions,
        "target_bpm_analysis": target_bpm_analysis,
        "preview": {
            "recommended_curve": best_curve,
            "before_score": core["overall"],
            "after_score": max(core["overall"], best_after["overall"]),
            "score_delta": max(0, best_after["overall"] - core["overall"]),
            "clashes_before": core["clashes"],
            "clashes_after": best_after["clashes"],
            "cliffs_before": core["cliffs"],
            "cliffs_after": best_after["cliffs"],
            "octave_fix_count": len(octave_suspects),
            "duplicate_count": len(duplicate_ids),
            "missing_cue_count": missing_cues_cnt,
            "missing_artwork_count": missing_art_cnt,
            "optimized_track_ids": opt_ids,
        },
        "octave_suspects": [
            {"track_id": s["track"]["id"], "action": s["action"], "suggested_bpm": s["suggested_bpm"]}
            for s in octave_suspects
        ],
        "duplicate_ids": duplicate_ids,
    }


def parse_rekordbox_xml(xml_text: str) -> Optional[Dict[str, Any]]:
    """Parse Pioneer Rekordbox XML export into crates + local file paths for instant DJ USB Studio import."""
    stripped = xml_text.lstrip("\ufeff").strip()
    if "<DJ_PLAYLISTS" not in stripped and "<COLLECTION" not in stripped:
        return None
    try:
        root = ET.fromstring(stripped)
    except Exception:
        return None

    collection: Dict[str, Dict[str, Any]] = {}
    col_node = root.find("COLLECTION")
    if col_node is not None:
        for tr in col_node.findall("TRACK"):
            tid = tr.attrib.get("TrackID", "")
            loc = tr.attrib.get("Location", "")
            local_path = ""
            if loc.startswith("file://"):
                parsed_url = urllib.parse.urlparse(loc)
                decoded = urllib.parse.unquote(parsed_url.path)
                # Windows Rekordbox XML uses /C:/Music/... -> strip leading slash
                if re.match(r"^/[A-Za-z]:/", decoded):
                    decoded = decoded[1:]
                local_path = decoded
            try:
                bpm_val = float(tr.attrib.get("AverageBpm") or 0)
            except Exception:
                bpm_val = 0.0
            try:
                rating_raw = int(tr.attrib.get("Rating") or 0)
                energy_val = min(5, max(0, round(rating_raw / 51.0))) if rating_raw > 5 else rating_raw
            except Exception:
                energy_val = 0

            item = {
                "title": tr.attrib.get("Name", "").strip(),
                "artist": tr.attrib.get("Artist", "").strip(),
                "album": tr.attrib.get("Album", "").strip(),
                "genre": tr.attrib.get("Genre", "").strip(),
                "bpm": bpm_val,
                "camelot": tr.attrib.get("Tonality", "").strip(),
                "energy": energy_val,
                "comment": tr.attrib.get("Comments", "").strip(),
                "local_file": local_path,
            }
            if tid:
                collection[tid] = item

    crates: List[Dict[str, Any]] = []
    pl_root = root.find("PLAYLISTS")
    if pl_root is not None:
        def _walk_nodes(node: ET.Element) -> None:
            ntype = node.attrib.get("Type", "")
            name = (node.attrib.get("Name") or "").strip()
            if ntype == "1" and name:
                items = []
                for ref in node.findall("TRACK"):
                    k = ref.attrib.get("Key", "")
                    if k in collection:
                        items.append(collection[k])
                if items:
                    crates.append({"name": name, "tracks": items})
            for child in node.findall("NODE"):
                _walk_nodes(child)

        for child in pl_root.findall("NODE"):
            _walk_nodes(child)

    if crates:
        return {"crates": crates, "source": "rekordbox_xml"}
    if collection:
        return {"playlist_name": "Rekordbox Import", "tracks": list(collection.values()), "source": "rekordbox_xml"}
    return None


def parse_m3u_playlist(m3u_text: str) -> Optional[List[Dict[str, Any]]]:
    """Parse .m3u / .m3u8 playlists preserving local file paths and #EXTINF metadata."""
    lines = [ln.strip() for ln in m3u_text.lstrip("\ufeff").splitlines() if ln.strip()]
    if not lines:
        return None
    has_m3u_marker = lines[0].upper().startswith("#EXTM3U") or any(
        re.search(r"\.(wav|aiff|aif|flac|mp3|m4a|aac|ogg|opus|wma)$", ln, re.I) for ln in lines
    )
    if not has_m3u_marker:
        return None

    items: List[Dict[str, Any]] = []
    pending_artist = ""
    pending_title = ""

    for ln in lines:
        if ln.upper().startswith("#EXTM3U"):
            continue
        if ln.upper().startswith("#EXTINF:"):
            info = ln.split(",", 1)[1].strip() if "," in ln else ""
            if " - " in info:
                pending_artist, pending_title = [x.strip() for x in info.split(" - ", 1)]
            else:
                pending_artist, pending_title = "", info
            continue
        if ln.startswith("#"):
            continue

        loc = ln
        if loc.startswith("file://"):
            loc = urllib.parse.unquote(urllib.parse.urlparse(loc).path)
            if re.match(r"^/[A-Za-z]:/", loc):
                loc = loc[1:]
        p = Path(loc)
        stem = p.stem
        if not pending_title:
            if " - " in stem:
                pending_artist, pending_title = [x.strip() for x in stem.split(" - ", 1)]
            else:
                pending_title = stem
        items.append({
            "artist": pending_artist,
            "title": pending_title or stem,
            "local_file": loc if Path(loc).is_file() else "",
        })
        pending_artist = ""
        pending_title = ""

    return items if items else None
