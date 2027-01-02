"""FastAPI backend for DJ USB Studio — full-track audio streaming, DSP, crate sequencer & XDJ-RX3 USB export."""

from __future__ import annotations

import csv
import io
import json
import mimetypes
import os
import platform
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Body, FastAPI, HTTPException, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .audio_dsp import (
    AUDIO_EXTENSIONS,
    EDM_STYLE_CATALOG,
    analyze_full_track,
    check_xdj_rx3_compatibility,
    infer_mix_profile_from_track,
    infer_style_and_drop_from_track,
    match_online_track_to_local,
    probe_audio_file,
    realign_track_grid_and_phrases,
    render_transposed_audio,
    scan_music_folder,
    shift_camelot_key,
)
from .ai_director import (
    coach_pair_with_ai,
    curate_setlist_with_ai,
    get_ai_director_status,
    merge_ai_config,
    test_ai_connection,
)
from .dj_mix_engine import MIX_TECHNIQUES, build_mix_plan, get_techniques_by_style
from .metadata_enricher import enrich_track_metadata, needs_enrichment
from .setlist_doctor import diagnose_setlist, parse_m3u_playlist, parse_rekordbox_xml
from .stem_engine import (
    get_stem_engine_status,
    get_track_stem_paths,
    separate_track_stems,
    track_has_stems,
)
from .db import (
    ARTWORK_CACHE_DIR,
    DATA_DIR,
    TRANSPOSED_AUDIO_DIR,
    add_tracks_to_playlist,
    create_playlist,
    delete_playlist,
    delete_track,
    get_setting,
    get_track,
    init_db,
    list_playlists,
    list_tracks,
    remove_track_from_playlist,
    rename_playlist,
    reorder_playlist,
    set_setting,
    upsert_track,
)
from .usb_exporter import export_to_xdj_rx3_usb, list_usb_drives

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
IMPORTED_AUDIO_DIR = DATA_DIR / "imported_audio"

app = FastAPI(title="DJ USB Studio", version="1.0.0")

# Allow Chrome extension ("Quick Music Preview") and local UI to call API smoothly
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _disable_ui_asset_cache(request: Request, call_next):
    """Prevent macOS WKWebView / Chrome from serving stale cached JS/CSS/HTML after app updates."""
    response = await call_next(request)
    p = request.url.path
    if p == "/" or p.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# Background job registry (analysis & USB export progress)
JOBS: Dict[str, Dict[str, Any]] = {}
SYNC_STATE: Dict[str, Any] = {"revision": 0, "last_event": None}


def _bump_sync_event(event: Dict[str, Any]) -> None:
    SYNC_STATE["revision"] += 1
    SYNC_STATE["last_event"] = {**event, "revision": SYNC_STATE["revision"], "ts": time.time()}


@app.on_event("startup")
def _on_startup() -> None:
    init_db()
    IMPORTED_AUDIO_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/api/health")
def api_health() -> Dict[str, Any]:
    return {
        "ok": True,
        "app": "DJ USB Studio",
        "version": "1.0.0",
        "target": "XDJ-RX3",
        "revision": SYNC_STATE["revision"],
    }


@app.get("/api/sync-status")
def api_sync_status() -> Dict[str, Any]:
    return {"ok": True, **SYNC_STATE}


@app.post("/api/shutdown")
def api_shutdown() -> Dict[str, Any]:
    """Gracefully shut down the single-app desktop server when user clicks Quit."""
    def _terminate() -> None:
        time.sleep(0.25)
        try:
            pid_file = DATA_DIR / "server.pid"
            if pid_file.is_file():
                pid_file.unlink(missing_ok=True)
        except Exception:
            pass
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=_terminate, daemon=True).start()
    return {"ok": True}


# ==========================================
# Native OS Folder / File Pickers
# ==========================================
@app.get("/api/pick-folder")
def api_pick_folder(prompt: str = "选择本地音乐文件夹") -> Dict[str, Any]:
    """Open native OS folder selection dialog so desktop users never have to type paths."""
    sys_name = platform.system()
    selected = ""
    try:
        if sys_name == "Darwin":
            safe_prompt = prompt.replace('"', '\\"')
            script = f'POSIX path of (choose folder with prompt "{safe_prompt}")'
            res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=120)
            if res.returncode == 0:
                selected = res.stdout.strip()
        elif sys_name == "Windows":
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
                f"$f.Description = '{prompt}'; "
                "if ($f.ShowDialog() -eq 'OK') { Write-Output $f.SelectedPath }"
            )
            res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=120)
            if res.returncode == 0:
                selected = res.stdout.strip()
    except Exception:
        pass
    return {"ok": bool(selected), "path": selected}


@app.get("/api/pick-audio-file")
def api_pick_audio_file(prompt: str = "选择要绑定的本地音频文件") -> Dict[str, Any]:
    sys_name = platform.system()
    selected = ""
    try:
        if sys_name == "Darwin":
            safe_prompt = prompt.replace('"', '\\"')
            script = f'POSIX path of (choose file with prompt "{safe_prompt}")'
            res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=120)
            if res.returncode == 0:
                selected = res.stdout.strip()
        elif sys_name == "Windows":
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$f = New-Object System.Windows.Forms.OpenFileDialog; "
                "$f.Filter = 'Audio Files|*.wav;*.aiff;*.aif;*.flac;*.mp3;*.m4a;*.aac;*.ogg'; "
                "if ($f.ShowDialog() -eq 'OK') { Write-Output $f.FileName }"
            )
            res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=120)
            if res.returncode == 0:
                selected = res.stdout.strip()
    except Exception:
        pass
    return {"ok": bool(selected), "path": selected}


def _enrich_track_for_ui(t: Dict[str, Any]) -> Dict[str, Any]:
    if t.get("file_path"):
        ok, msg = check_xdj_rx3_compatibility(t)
        t["xdj_native"] = ok
        t["xdj_note"] = msg
    else:
        t["xdj_native"] = False
        t["xdj_note"] = "未匹配本地文件"
    eff_style, eff_dp = infer_style_and_drop_from_track(t)
    if not t.get("edm_style"):
        t["edm_style"] = eff_style
    if not t.get("drop_profile"):
        t["drop_profile"] = eff_dp
    if not (isinstance(t.get("mix_profile"), dict) and t["mix_profile"].get("bars")):
        t["mix_profile"] = infer_mix_profile_from_track(t)
    t["stems_ready"] = track_has_stems(str(t.get("id") or ""))
    t["stem_source"] = str((t.get("mix_profile") or {}).get("source") or "inferred")
    return t


# ==========================================
# Playlists & Tracks CRUD + Reordering
# ==========================================
@app.get("/api/state")
def api_state(playlist_id: str = "default") -> Dict[str, Any]:
    pls = list_playlists()
    tracks = [_enrich_track_for_ui(t) for t in list_tracks(playlist_id)]
    return {
        "ok": True,
        "playlists": pls,
        "tracks": tracks,
        "music_folders": get_setting("music_folders", []),
        "edm_styles": list(EDM_STYLE_CATALOG.values()),
        "mix_techniques": list(MIX_TECHNIQUES.values()),
        "techniques_by_style": get_techniques_by_style(),
        "stem_engine": get_stem_engine_status(),
        "ai_director": get_ai_director_status(get_setting("ai_director_config", {})),
    }


@app.post("/api/playlists")
def api_create_playlist(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Playlist name required")
    pl = create_playlist(name)
    return {"ok": True, "playlist": pl}


@app.patch("/api/playlists/{playlist_id}")
def api_rename_playlist(playlist_id: str, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    pl = rename_playlist(playlist_id, name)
    if not pl:
        raise HTTPException(404, "Playlist not found")
    return {"ok": True, "playlist": pl}


@app.delete("/api/playlists/{playlist_id}")
def api_delete_playlist(playlist_id: str) -> Dict[str, Any]:
    ok = delete_playlist(playlist_id)
    if not ok:
        raise HTTPException(400, "Cannot delete default or missing playlist")
    return {"ok": True}


@app.post("/api/playlists/{playlist_id}/reorder")
def api_reorder_playlist(playlist_id: str, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    ids = payload.get("track_ids") or []
    reorder_playlist(playlist_id, [str(x) for x in ids])
    return {"ok": True}


@app.post("/api/playlists/{playlist_id}/add-tracks")
def api_add_tracks_to_playlist(playlist_id: str, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    ids = [str(x) for x in (payload.get("track_ids") or [])]
    add_tracks_to_playlist(playlist_id, ids)
    return {"ok": True}


@app.delete("/api/playlists/{playlist_id}/tracks/{track_id}")
def api_remove_track_from_playlist(playlist_id: str, track_id: str) -> Dict[str, Any]:
    remove_track_from_playlist(playlist_id, track_id)
    return {"ok": True}


@app.patch("/api/tracks/{track_id}")
def api_update_track(track_id: str, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    existing = get_track(track_id)
    if not existing:
        raise HTTPException(404, "Track not found")
    allowed = {
        "title", "artist", "album", "genre", "label", "year", "comment",
        "rating", "energy", "color_id", "tags", "bpm", "first_beat_ms",
        "camelot", "musical_key", "cues", "phrases", "edm_style", "drop_profile",
    }
    patch = {k: v for k, v in payload.items() if k in allowed}
    patch["id"] = track_id
    updated = upsert_track(patch)
    return {"ok": True, "track": updated}


@app.post("/api/tracks/{track_id}/grid-align")
def api_grid_align_track(track_id: str, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Rekordbox-style Beatgrid & Song Structure auto-alignment or manual Bar 1.1 / BPM snap."""
    tr = get_track(track_id)
    if not tr:
        raise HTTPException(404, "Track not found")
    fpath = str(tr.get("file_path") or "").strip()
    if not fpath or not Path(fpath).is_file():
        raise HTTPException(400, "此曲目尚未绑定本地音频文件")

    action = str(payload.get("action") or "auto")  # 'auto' | 'set_downbeat' | 'nudge' | 'shift_beat' | 'set_bpm' | 'double' | 'half'
    cur_bpm = float(tr.get("bpm") or 120.0)
    cur_first = int(tr.get("first_beat_ms") or 0)
    beat_ms = 60000.0 / max(45.0, cur_bpm)

    lock_first = False
    target_bpm: Optional[float] = None
    target_first: Optional[int] = None

    if action == "auto":
        lock_first = False
    elif action == "set_downbeat":
        target_bpm = cur_bpm
        target_first = max(0, int(round(float(payload.get("time_ms") or 0))))
        lock_first = True
    elif action == "nudge":
        delta_ms = int(round(float(payload.get("delta_ms") or 0)))
        target_bpm = cur_bpm
        target_first = max(0, cur_first + delta_ms)
        lock_first = True
    elif action == "shift_beat":
        delta_beats = int(round(float(payload.get("delta_beats") or 0)))
        target_bpm = cur_bpm
        target_first = max(0, int(round(cur_first + delta_beats * beat_ms)))
        lock_first = True
    elif action == "double":
        target_bpm = min(240.0, round(cur_bpm * 2.0, 2))
        target_first = cur_first
        lock_first = True
    elif action == "half":
        target_bpm = max(45.0, round(cur_bpm * 0.5, 2))
        target_first = cur_first
        lock_first = True
    elif action == "set_bpm":
        target_bpm = max(45.0, min(240.0, float(payload.get("bpm") or cur_bpm)))
        target_first = cur_first
        lock_first = True

    aligned = realign_track_grid_and_phrases(
        fpath,
        bpm=target_bpm,
        first_beat_ms=target_first,
        lock_first_beat=lock_first,
        genre_tag=str(tr.get("genre") or ""),
        title=str(tr.get("title") or ""),
    )
    patch = {
        "id": track_id,
        "bpm": aligned["bpm"],
        "first_beat_ms": aligned["first_beat_ms"],
        "phrases": aligned["phrases"],
        "drop_profile": aligned.get("drop_profile", {}),
        "mix_profile": aligned.get("mix_profile", {}),
        "analyzed": True,
    }
    # Keep original_bpm synced when track isn't varispeed-transposed
    if int(tr.get("transpose_semitones") or 0) == 0:
        patch["original_bpm"] = aligned["bpm"]
    if action in ("double", "half", "set_bpm", "auto") or not tr.get("edm_style"):
        patch["edm_style"] = aligned.get("edm_style", "")
    if payload.get("update_cues", True):
        patch["cues"] = aligned["cues"]
    updated = upsert_track(patch)
    return {"ok": True, "track": updated}


# ==========================================
# Style-Aware Real-DJ Auto-Mix Blueprint API
# ==========================================
@app.post("/api/mix/plan")
def api_build_mix_plan(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Compute a bar-locked, Drop-aware DJ transition blueprint for Track A -> Track B."""
    id_a = str(payload.get("track_a_id") or "").strip()
    id_b = str(payload.get("track_b_id") or "").strip()
    tr_a = get_track(id_a)
    tr_b = get_track(id_b)
    if not tr_a or not tr_b:
        raise HTTPException(404, "Deck A 或 Deck B 曲目不存在")
    tr_a = _enrich_track_for_ui(tr_a)
    tr_b = _enrich_track_for_ui(tr_b)
    style = str(payload.get("style") or "auto").strip()
    technique = str(payload.get("technique") or "auto").strip()
    tb_raw = payload.get("target_bpm")
    target_bpm = float(tb_raw) if (tb_raw is not None and str(tb_raw).strip() != "" and float(tb_raw) >= 50.0) else None
    return build_mix_plan(tr_a, tr_b, style_override=style, technique_override=technique, target_bpm=target_bpm)


@app.post("/api/mix/apply-cues")
def api_apply_mix_cues(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Write the auditioned Mix Out (Cue D on A) & Mix In (Cue A on B) directly into track Hot Cues for XDJ-RX3 export."""
    id_a = str(payload.get("track_a_id") or "").strip()
    id_b = str(payload.get("track_b_id") or "").strip()
    cue_a = payload.get("track_a_out")
    cue_b = payload.get("track_b_in")
    tr_a = get_track(id_a) if id_a else None
    tr_b = get_track(id_b) if id_b else None
    updated_a = None
    updated_b = None

    if tr_a and isinstance(cue_a, dict):
        slot_a = int(cue_a.get("hot_cue") or 4)
        cues_a = [c for c in (tr_a.get("cues") or []) if int(c.get("hot_cue") or 0) != slot_a]
        cues_a.append(
            {
                "hot_cue": slot_a,
                "type": "cue",
                "time_ms": max(0, int(round(float(cue_a.get("time_ms") or 0)))),
                "comment": str(cue_a.get("comment") or "Mix Out")[:32],
            }
        )
        cues_a.sort(key=lambda c: int(c.get("hot_cue") or 99))
        updated_a = upsert_track({"id": id_a, "cues": cues_a})

    if tr_b and isinstance(cue_b, dict):
        slot_b = int(cue_b.get("hot_cue") or 1)
        cues_b = [c for c in (tr_b.get("cues") or []) if int(c.get("hot_cue") or 0) != slot_b]
        cues_b.append(
            {
                "hot_cue": slot_b,
                "type": "cue",
                "time_ms": max(0, int(round(float(cue_b.get("time_ms") or 0)))),
                "comment": str(cue_b.get("comment") or "Mix In")[:32],
            }
        )
        cues_b.sort(key=lambda c: int(c.get("hot_cue") or 99))
        updated_b = upsert_track({"id": id_b, "cues": cues_b})

    return {"ok": True, "track_a": updated_a, "track_b": updated_b}


# ==========================================
# Setlist Doctor — Full-Set Diagnosis & One-Click Polish
# ==========================================
@app.post("/api/setlist/diagnose")
def api_setlist_diagnose(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Run comprehensive 5-dimension DJ setlist health check + Target BPM Lock analysis + Before/After optimization preview."""
    playlist_id = str(payload.get("playlist_id") or "default").strip()
    curve = str(payload.get("curve") or "auto").strip()
    tb_raw = payload.get("target_bpm")
    target_bpm = float(tb_raw) if (tb_raw is not None and str(tb_raw).strip() != "" and float(tb_raw) >= 50.0) else None
    tolerance_pct = float(payload.get("tolerance_pct") or 8.0)
    raw_tracks = list_tracks(playlist_id)
    enriched_tracks = [_enrich_track_for_ui(t) for t in raw_tracks]
    return diagnose_setlist(enriched_tracks, curve=curve, target_bpm=target_bpm, tolerance_pct=tolerance_pct)


@app.post("/api/setlist/optimize")
def api_setlist_optimize(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """One-click setlist perfection: fix octave BPMs, deduplicate, reorder to optimal curve (or Target BPM Lock), and write all transition Hot Cues."""
    playlist_id = str(payload.get("playlist_id") or "default").strip()
    curve = str(payload.get("curve") or "auto").strip()
    tb_raw = payload.get("target_bpm")
    target_bpm = float(tb_raw) if (tb_raw is not None and str(tb_raw).strip() != "" and float(tb_raw) >= 50.0) else None
    tolerance_pct = float(payload.get("tolerance_pct") or 8.0)
    do_octave = bool(payload.get("fix_octave_bpm", True))
    do_dedup = bool(payload.get("remove_duplicates", True))
    do_reorder = bool(payload.get("reorder", True))
    do_cues = bool(payload.get("write_all_cues", True))

    before_tracks = [_enrich_track_for_ui(t) for t in list_tracks(playlist_id)]
    before_report = diagnose_setlist(before_tracks, curve=curve, target_bpm=target_bpm, tolerance_pct=tolerance_pct)
    actions_taken: List[str] = []

    # 1. Fix suspect half/double BPM tracks
    octave_fixed = 0
    if do_octave and before_report.get("octave_suspects"):
        for sus in before_report["octave_suspects"]:
            tid = sus["track_id"]
            act = sus["action"]
            tr = get_track(tid)
            if not tr or not tr.get("file_path") or not Path(tr["file_path"]).is_file():
                continue
            try:
                cur_bpm = float(tr.get("bpm") or 120.0)
                target_bpm = min(240.0, round(cur_bpm * 2.0, 2)) if act == "double" else max(45.0, round(cur_bpm * 0.5, 2))
                aligned = realign_track_grid_and_phrases(
                    tr["file_path"],
                    bpm=target_bpm,
                    first_beat_ms=int(tr.get("first_beat_ms") or 0),
                    lock_first_beat=True,
                    genre_tag=str(tr.get("genre") or ""),
                    title=str(tr.get("title") or ""),
                )
                patch = {
                    "id": tid,
                    "bpm": aligned["bpm"],
                    "first_beat_ms": aligned["first_beat_ms"],
                    "phrases": aligned["phrases"],
                    "drop_profile": aligned.get("drop_profile", {}),
                    "edm_style": aligned.get("edm_style", tr.get("edm_style", "")),
                    "analyzed": True,
                }
                if int(tr.get("transpose_semitones") or 0) == 0:
                    patch["original_bpm"] = aligned["bpm"]
                upsert_track(patch)
                octave_fixed += 1
            except Exception:
                pass
        if octave_fixed:
            actions_taken.append(f"修正 {octave_fixed} 首倍速/半速误差 BPM")

    # 2. Remove duplicate tracks from this playlist
    dedup_cnt = 0
    if do_dedup and playlist_id != "all" and before_report.get("duplicate_ids"):
        for dup_id in before_report["duplicate_ids"]:
            try:
                remove_track_from_playlist(playlist_id, dup_id)
                dedup_cnt += 1
            except Exception:
                pass
        if dedup_cnt:
            actions_taken.append(f"清理 {dedup_cnt} 首重复曲目")

    # 3. Re-diagnose with updated BPM/dedup state and reorder playlist to optimal curve
    mid_tracks = [_enrich_track_for_ui(t) for t in list_tracks(playlist_id)]
    mid_report = diagnose_setlist(mid_tracks, curve=curve, target_bpm=target_bpm, tolerance_pct=tolerance_pct)
    chosen_curve = mid_report["preview"]["recommended_curve"]
    eff_target_bpm = target_bpm if target_bpm else (mid_report["target_bpm_analysis"]["target_bpm"] if chosen_curve == "constant_bpm" else None)
    if do_reorder and playlist_id != "all":
        opt_ids = mid_report["preview"].get("optimized_track_ids") or []
        if opt_ids:
            reorder_playlist(playlist_id, opt_ids)
            if chosen_curve == "constant_bpm" and eff_target_bpm:
                actions_taken.append(f"按恒速锁拍流 ({eff_target_bpm:.1f} BPM) 优化排歌顺序")
            else:
                actions_taken.append(f"按「{chosen_curve}」曲线优化排歌顺序")

    # 4. Write Mix Out (Cue D) & Mix In (Cue A) for every adjacent playable transition across the entire set!
    cues_written_pairs = 0
    if do_cues:
        ordered_tracks = [_enrich_track_for_ui(t) for t in list_tracks(playlist_id)]
        playable = [t for t in ordered_tracks if t.get("file_path")]
        for idx in range(len(playable) - 1):
            tr_a = playable[idx]
            tr_b = playable[idx + 1]
            try:
                plan = build_mix_plan(tr_a, tr_b, style_override="auto", technique_override="auto", target_bpm=eff_target_bpm)
                sc = plan.get("suggested_cues") or {}
                out_c = sc.get("track_a_out")
                in_c = sc.get("track_b_in")
                if out_c:
                    fresh_a = get_track(tr_a["id"]) or tr_a
                    cues_a = [c for c in (fresh_a.get("cues") or []) if int(c.get("hot_cue") or 0) != int(out_c.get("hot_cue") or 4)]
                    cues_a.append({
                        "hot_cue": int(out_c.get("hot_cue") or 4),
                        "type": "cue",
                        "time_ms": max(0, int(round(float(out_c.get("time_ms") or 0)))),
                        "comment": str(out_c.get("comment") or "Mix Out")[:32],
                    })
                    cues_a.sort(key=lambda c: int(c.get("hot_cue") or 99))
                    upsert_track({"id": tr_a["id"], "cues": cues_a})
                if in_c:
                    fresh_b = get_track(tr_b["id"]) or tr_b
                    cues_b = [c for c in (fresh_b.get("cues") or []) if int(c.get("hot_cue") or 0) != int(in_c.get("hot_cue") or 1)]
                    cues_b.append({
                        "hot_cue": int(in_c.get("hot_cue") or 1),
                        "type": "cue",
                        "time_ms": max(0, int(round(float(in_c.get("time_ms") or 0)))),
                        "comment": str(in_c.get("comment") or "Mix In")[:32],
                    })
                    cues_b.sort(key=lambda c: int(c.get("hot_cue") or 99))
                    upsert_track({"id": tr_b["id"], "cues": cues_b})
                cues_written_pairs += 1
            except Exception:
                pass
        if cues_written_pairs:
            actions_taken.append(f"自动写入 {cues_written_pairs} 处衔接的 Mix Out (Cue D) & Mix In (Cue A)")

    after_tracks = [_enrich_track_for_ui(t) for t in list_tracks(playlist_id)]
    after_report = diagnose_setlist(after_tracks, curve=chosen_curve, target_bpm=eff_target_bpm, tolerance_pct=tolerance_pct)
    return {
        "ok": True,
        "chosen_curve": chosen_curve,
        "locked_target_bpm": eff_target_bpm,
        "actions_taken": actions_taken,
        "before_score": before_report["overall_score"],
        "after_score": after_report["overall_score"],
        "report": after_report,
    }


@app.post("/api/tracks/{track_id}/bind-file")
def api_bind_local_file(track_id: str, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    existing = get_track(track_id)
    if not existing:
        raise HTTPException(404, "Track not found")
    file_path = str(payload.get("file_path") or "").strip()
    if not file_path or not Path(file_path).is_file():
        raise HTTPException(400, "Audio file does not exist")
    probe = probe_audio_file(file_path)
    patch = {
        "id": track_id,
        "file_path": probe["file_path"],
        "file_name": probe["file_name"],
        "file_size": probe["file_size"],
        "file_mtime": probe["file_mtime"],
        "codec": probe["codec"],
        "sample_rate": probe["sample_rate"],
        "sample_depth": probe["sample_depth"],
        "bitrate": probe["bitrate"],
        "duration": probe["duration"],
        "artwork_file": probe["artwork_file"] or existing.get("artwork_file") or "",
        "match_status": "manual",
        "match_score": 1.0,
        "analyzed": False,
    }
    updated = upsert_track(patch)
    if payload.get("auto_analyze", True):
        try:
            dsp = analyze_full_track(
                file_path,
                compute_pioneer_buffers=False,
                genre_tag=str(probe.get("genre") or existing.get("genre") or ""),
                title=str(probe.get("title") or existing.get("title") or ""),
            )
            dsp["id"] = track_id
            dsp["original_file_path"] = probe["file_path"]
            dsp["original_bpm"] = dsp["bpm"]
            dsp["original_camelot"] = dsp["camelot"]
            dsp["original_musical_key"] = dsp["musical_key"]
            dsp["transpose_semitones"] = 0
            updated = upsert_track(dsp)
        except Exception:
            pass
    # Auto-enrich missing cover artwork & album/genre/year for tagless WAVs!
    if payload.get("auto_enrich", True) and updated and needs_enrichment(updated):
        try:
            enr = enrich_track_metadata(updated, force=False)
            if enr.get("matched") and enr.get("patch"):
                enr_patch = dict(enr["patch"])
                enr_patch["id"] = track_id
                updated = upsert_track(enr_patch)
        except Exception:
            pass
    return {"ok": True, "track": updated}


@app.post("/api/tracks/{track_id}/transpose")
def api_transpose_track(track_id: str, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Non-destructively transpose a local full track (-6..+6 st), update its Camelot key/BPM/waveform, and cache WAV."""
    tr = get_track(track_id)
    if not tr:
        raise HTTPException(404, "Track not found")

    semitones = max(-6, min(6, int(round(float(payload.get("semitones", 0))))))
    mode = "varispeed" if str(payload.get("mode") or "") == "varispeed" else "preserve_tempo"

    # Resolve untouched original master audio & original analysis metadata
    orig_path = str(tr.get("original_file_path") or "").strip()
    if not orig_path or not Path(orig_path).is_file():
        orig_path = str(tr.get("file_path") or "").strip()
    if not orig_path or not Path(orig_path).is_file():
        raise HTTPException(400, "此曲目尚未绑定本地音频文件，无法改调")

    # Ensure original BPM & Camelot are captured before shifting
    orig_bpm = float(tr.get("original_bpm") or 0) or float(tr.get("bpm") or 0)
    orig_cam = str(tr.get("original_camelot") or "").strip() or str(tr.get("camelot") or "").strip()
    orig_key = str(tr.get("original_musical_key") or "").strip() or str(tr.get("musical_key") or "").strip()
    orig_probe = probe_audio_file(orig_path)

    if not orig_cam or not orig_bpm:
        try:
            orig_dsp = analyze_full_track(orig_path, compute_pioneer_buffers=False)
            if not orig_bpm:
                orig_bpm = float(orig_dsp["bpm"])
            if not orig_cam:
                orig_cam = str(orig_dsp["camelot"])
                orig_key = str(orig_dsp["musical_key"])
        except Exception:
            pass

    # Case 1: Reset back to original pitch (0 st)
    if semitones == 0:
        dsp_orig = analyze_full_track(orig_path, compute_pioneer_buffers=False)
        patch = {
            "id": track_id,
            "file_path": orig_probe["file_path"],
            "file_name": orig_probe["file_name"],
            "file_size": orig_probe["file_size"],
            "file_mtime": orig_probe["file_mtime"],
            "codec": orig_probe["codec"],
            "sample_rate": orig_probe["sample_rate"],
            "sample_depth": orig_probe["sample_depth"],
            "bitrate": orig_probe["bitrate"],
            "duration": orig_probe["duration"] or dsp_orig["duration"],
            "bpm": orig_bpm or dsp_orig["bpm"],
            "first_beat_ms": dsp_orig["first_beat_ms"],
            "camelot": orig_cam or dsp_orig["camelot"],
            "musical_key": orig_key or dsp_orig["musical_key"],
            "waveform_ui": dsp_orig["waveform_ui"],
            "phrases": dsp_orig.get("phrases", []),
            "original_file_path": orig_probe["file_path"],
            "original_bpm": orig_bpm or dsp_orig["bpm"],
            "original_camelot": orig_cam or dsp_orig["camelot"],
            "original_musical_key": orig_key or dsp_orig["musical_key"],
            "transpose_semitones": 0,
            "transpose_mode": mode,
            "analyzed": True,
        }
        updated = upsert_track(patch)
        return {"ok": True, "track": updated}

    # Case 2: Render full-track transposed XDJ-RX3 native WAV
    sign = f"p{semitones}" if semitones > 0 else f"m{abs(semitones)}"
    safe_stem = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", Path(orig_path).stem)[:48].strip(" .") or track_id
    out_wav = TRANSPOSED_AUDIO_DIR / f"{safe_stem}__{track_id[:8]}_{mode}_{sign}.wav"
    bit_depth = 24 if int(orig_probe.get("sample_depth") or 16) >= 24 else 16
    rendered_path = render_transposed_audio(orig_path, out_wav, semitones, mode=mode, bit_depth=bit_depth)

    rendered_probe = probe_audio_file(str(rendered_path))
    rendered_dsp = analyze_full_track(str(rendered_path), compute_pioneer_buffers=False)

    # Exact mathematical Camelot key update from original key (guarantees musical consistency!)
    new_cam, new_key = shift_camelot_key(orig_cam, semitones)
    if not new_cam:
        new_cam = rendered_dsp["camelot"]
        new_key = rendered_dsp["musical_key"]

    ratio = 2.0 ** (semitones / 12.0)
    if mode == "varispeed" and orig_bpm > 0:
        new_bpm = round(orig_bpm * ratio, 2)
    else:
        new_bpm = round(orig_bpm, 2) if orig_bpm > 0 else rendered_dsp["bpm"]

    # Scale existing cue points proportionally if varispeed changed duration
    prev_semi = int(tr.get("transpose_semitones") or 0)
    prev_mode = str(tr.get("transpose_mode") or "preserve_tempo")
    prev_dur_factor = (2.0 ** (-prev_semi / 12.0)) if (prev_semi != 0 and prev_mode == "varispeed") else 1.0
    new_dur_factor = (1.0 / ratio) if mode == "varispeed" else 1.0
    cue_scale = new_dur_factor / max(1e-6, prev_dur_factor)
    updated_cues = []
    for c in tr.get("cues") or []:
        c_copy = dict(c)
        c_copy["time_ms"] = max(0, int(round(float(c.get("time_ms") or 0) * cue_scale)))
        if c_copy.get("loop_time_ms"):
            c_copy["loop_time_ms"] = max(0, int(round(float(c_copy["loop_time_ms"]) * cue_scale)))
        updated_cues.append(c_copy)

    patch = {
        "id": track_id,
        "file_path": rendered_probe["file_path"],
        "file_name": rendered_probe["file_name"],
        "file_size": rendered_probe["file_size"],
        "file_mtime": rendered_probe["file_mtime"],
        "codec": rendered_probe["codec"],
        "sample_rate": rendered_probe["sample_rate"],
        "sample_depth": rendered_probe["sample_depth"],
        "bitrate": rendered_probe["bitrate"],
        "duration": rendered_probe["duration"] or rendered_dsp["duration"],
        "bpm": new_bpm,
        "first_beat_ms": rendered_dsp["first_beat_ms"],
        "camelot": new_cam,
        "musical_key": new_key,
        "waveform_ui": rendered_dsp["waveform_ui"],
        "cues": updated_cues or rendered_dsp["cues"],
        "phrases": rendered_dsp.get("phrases", []),
        "original_file_path": orig_probe["file_path"],
        "original_bpm": orig_bpm,
        "original_camelot": orig_cam,
        "original_musical_key": orig_key,
        "transpose_semitones": semitones,
        "transpose_mode": mode,
        "drop_profile": rendered_dsp.get("drop_profile", {}),
        "analyzed": True,
    }
    updated = upsert_track(patch)
    return {"ok": True, "track": updated}


# ==========================================
# Import Local Music Folder / Online Tracklist / Chrome Extension Sync
# ==========================================
@app.post("/api/import/folder")
def api_import_folder(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    folder_path = str(payload.get("folder_path") or "").strip()
    playlist_id = str(payload.get("playlist_id") or "default")
    mode = str(payload.get("mode") or "match_and_import")  # 'match_only' | 'import_all' | 'match_and_import'
    if not folder_path or not Path(folder_path).is_dir():
        raise HTTPException(400, f"目录不存在：{folder_path}")

    # Remember scanned folders
    folders: List[str] = list(get_setting("music_folders", []))
    norm_f = str(Path(folder_path).expanduser().resolve())
    if norm_f not in folders:
        folders.append(norm_f)
        set_setting("music_folders", folders)

    local_files = scan_music_folder(norm_f)
    matched_count = 0
    imported_count = 0

    # First try matching any unmatched online tracks already in library
    existing_tracks = list_tracks("all")
    used_file_paths = {t["file_path"] for t in existing_tracks if t.get("file_path")}

    for tr in existing_tracks:
        if tr.get("file_path") and Path(tr["file_path"]).is_file():
            continue
        hit = match_online_track_to_local(tr, local_files)
        if hit:
            lf, score = hit
            patch = {
                "id": tr["id"],
                "file_path": lf["file_path"],
                "file_name": lf["file_name"],
                "file_size": lf["file_size"],
                "file_mtime": lf["file_mtime"],
                "codec": lf["codec"],
                "sample_rate": lf["sample_rate"],
                "sample_depth": lf["sample_depth"],
                "bitrate": lf["bitrate"],
                "duration": lf["duration"],
                "artwork_file": lf["artwork_file"] or tr.get("artwork_file") or "",
                "album": tr.get("album") or lf.get("album") or "",
                "genre": tr.get("genre") or lf.get("genre") or "",
                "year": tr.get("year") or lf.get("year") or 0,
                "match_status": "matched",
                "match_score": score,
            }
            upsert_track(patch)
            used_file_paths.add(lf["file_path"])
            matched_count += 1

    # Optionally import remaining local files directly into playlist
    if mode in ("import_all", "match_and_import"):
        for lf in local_files:
            if lf["file_path"] in used_file_paths and mode == "match_and_import":
                # Still ensure it's in the target playlist if user imported into a specific playlist
                continue
            lf["match_status"] = "local"
            lf["match_score"] = 1.0
            upsert_track(lf, playlist_id=playlist_id)
            imported_count += 1

    return {
        "ok": True,
        "scanned_files": len(local_files),
        "matched_online": matched_count,
        "imported_new": imported_count,
    }


def _gather_local_pool() -> List[Dict[str, Any]]:
    pool: List[Dict[str, Any]] = []
    seen_paths = set()
    for folder in get_setting("music_folders", []):
        if Path(folder).is_dir():
            try:
                for lf in scan_music_folder(folder):
                    if lf["file_path"] not in seen_paths:
                        seen_paths.add(lf["file_path"])
                        pool.append(lf)
            except Exception:
                pass
    if IMPORTED_AUDIO_DIR.is_dir():
        try:
            for lf in scan_music_folder(str(IMPORTED_AUDIO_DIR)):
                if lf["file_path"] not in seen_paths:
                    seen_paths.add(lf["file_path"])
                    pool.append(lf)
        except Exception:
            pass
    return pool


def _import_single_crate_items(
    playlist_id: str, raw_tracks: List[Dict[str, Any]], local_pool: List[Dict[str, Any]]
) -> Dict[str, Any]:
    imported = 0
    auto_matched = 0
    ordered_ids: List[str] = []
    matched_ids_to_analyze: List[str] = []

    for item in raw_tracks:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        artist = str(item.get("artist") or "").strip()
        if not title and not artist:
            continue
        analysis = item.get("analysis") or {}
        track_data: Dict[str, Any] = {
            "title": title or "Untitled",
            "artist": artist or "Unknown Artist",
            "album": str(item.get("album") or ""),
            "genre": str(item.get("genre") or ""),
            "comment": str(item.get("note") or item.get("comment") or ""),
            "energy": int(item.get("energy") or analysis.get("energy") or 0),
            "rating": int(item.get("rating") or item.get("energy") or analysis.get("energy") or 0),
            "tags": item.get("tags") if isinstance(item.get("tags"), list) else [],
            "bpm": float(item.get("bpm") or analysis.get("bpm") or 0),
            "camelot": str(item.get("camelot") or analysis.get("camelot") or ""),
            "musical_key": str(item.get("key") or analysis.get("key") or ""),
            "source_url": str(item.get("externalUrl") or item.get("listenUrl") or item.get("source_url") or ""),
            "match_status": "unmatched",
        }

        explicit_path = str(item.get("local_file") or item.get("file_path") or "").strip()
        if explicit_path and Path(explicit_path).is_file():
            probe = probe_audio_file(explicit_path)
            track_data.update(
                {
                    k: probe[k]
                    for k in ("file_path", "file_name", "file_size", "file_mtime", "codec", "sample_rate", "sample_depth", "bitrate", "duration", "artwork_file")
                }
            )
            track_data["match_status"] = "matched"
            track_data["match_score"] = 1.0
            auto_matched += 1
        elif local_pool:
            hit = match_online_track_to_local(track_data, local_pool)
            if hit:
                lf, score = hit
                track_data.update(
                    {
                        k: lf[k]
                        for k in ("file_path", "file_name", "file_size", "file_mtime", "codec", "sample_rate", "sample_depth", "bitrate", "duration", "artwork_file")
                    }
                )
                track_data["match_status"] = "matched"
                track_data["match_score"] = score
                auto_matched += 1

        saved = upsert_track(track_data, playlist_id=playlist_id)
        ordered_ids.append(saved["id"])
        if saved.get("file_path") and not saved.get("analyzed"):
            matched_ids_to_analyze.append(saved["id"])
        imported += 1

    if ordered_ids and playlist_id != "all":
        reorder_playlist(playlist_id, ordered_ids)

    return {
        "imported": imported,
        "auto_matched": auto_matched,
        "matched_ids_to_analyze": matched_ids_to_analyze,
    }


@app.post("/api/import/extension")
def api_import_from_extension(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Receive single crate or multi-crate .djusb.json directly from Quick Music Preview Chrome extension."""
    local_pool = _gather_local_pool()
    total_imported = 0
    total_matched = 0
    all_to_analyze: List[str] = []
    target_pl_id = ""
    target_pl_name = ""

    # Support multi-crate bundle ({ crates: [{ name, tracks }, ...] })
    crates_payload = payload.get("crates")
    if isinstance(crates_payload, list) and len(crates_payload) > 0:
        existing_by_name = {p["name"].strip().lower(): p["id"] for p in list_playlists()}
        for cr in crates_payload:
            if not isinstance(cr, dict):
                continue
            cname = str(cr.get("name") or "").strip() or "Synced Crate"
            cid = existing_by_name.get(cname.lower())
            if not cid:
                pl = create_playlist(cname)
                cid = pl["id"]
                existing_by_name[cname.lower()] = cid
            res = _import_single_crate_items(cid, cr.get("tracks") or [], local_pool)
            total_imported += res["imported"]
            total_matched += res["auto_matched"]
            all_to_analyze.extend(res["matched_ids_to_analyze"])
            if not target_pl_id:
                target_pl_id = cid
                target_pl_name = cname
    else:
        playlist_name = str(payload.get("playlist_name") or "").strip()
        playlist_id = str(payload.get("playlist_id") or "").strip()
        raw_tracks = payload.get("tracks") or []

        if not playlist_id:
            if playlist_name:
                existing = next((p for p in list_playlists() if p["name"].strip().lower() == playlist_name.lower()), None)
                if existing:
                    playlist_id = existing["id"]
                else:
                    pl = create_playlist(playlist_name)
                    playlist_id = pl["id"]
            else:
                playlist_id = "default"
        target_pl_id = playlist_id
        target_pl_name = playlist_name or next((p["name"] for p in list_playlists() if p["id"] == playlist_id), "Main Set")
        res = _import_single_crate_items(playlist_id, raw_tracks, local_pool)
        total_imported = res["imported"]
        total_matched = res["auto_matched"]
        all_to_analyze = res["matched_ids_to_analyze"]

    analyze_job_id = ""
    if payload.get("auto_analyze", True) and all_to_analyze:
        job_res = api_start_analyze({"track_ids": all_to_analyze, "force": False})
        analyze_job_id = job_res.get("job_id", "")

    _bump_sync_event(
        {
            "source": str(payload.get("source") or "extension"),
            "playlist_id": target_pl_id,
            "playlist_name": target_pl_name,
            "imported": total_imported,
            "auto_matched": total_matched,
            "analyze_job_id": analyze_job_id,
        }
    )

    return {
        "ok": True,
        "playlist_id": target_pl_id,
        "playlist_name": target_pl_name,
        "imported": total_imported,
        "auto_matched": total_matched,
        "analyze_job_id": analyze_job_id,
    }


@app.post("/api/rematch")
def api_rematch_missing() -> Dict[str, Any]:
    """Re-scan all indexed local music folders and auto-match every currently unmatched track."""
    local_pool = _gather_local_pool()
    if not local_pool:
        return {"ok": True, "scanned": 0, "matched": 0, "analyze_job_id": ""}

    existing = list_tracks("all")
    matched_ids: List[str] = []
    for tr in existing:
        if tr.get("file_path") and Path(tr["file_path"]).is_file():
            continue
        hit = match_online_track_to_local(tr, local_pool)
        if hit:
            lf, score = hit
            patch = {
                "id": tr["id"],
                "file_path": lf["file_path"],
                "file_name": lf["file_name"],
                "file_size": lf["file_size"],
                "file_mtime": lf["file_mtime"],
                "codec": lf["codec"],
                "sample_rate": lf["sample_rate"],
                "sample_depth": lf["sample_depth"],
                "bitrate": lf["bitrate"],
                "duration": lf["duration"],
                "artwork_file": lf["artwork_file"] or tr.get("artwork_file") or "",
                "album": tr.get("album") or lf.get("album") or "",
                "genre": tr.get("genre") or lf.get("genre") or "",
                "year": tr.get("year") or lf.get("year") or 0,
                "match_status": "matched",
                "match_score": score,
            }
            upsert_track(patch)
            matched_ids.append(tr["id"])

    analyze_job_id = ""
    if matched_ids:
        job_res = api_start_analyze({"track_ids": matched_ids, "force": False})
        analyze_job_id = job_res.get("job_id", "")

    return {
        "ok": True,
        "scanned": len(local_pool),
        "matched": len(matched_ids),
        "analyze_job_id": analyze_job_id,
    }


@app.post("/api/folders/remove")
def api_remove_folder(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    target = str(payload.get("folder_path") or "").strip()
    folders = [f for f in get_setting("music_folders", []) if f != target]
    set_setting("music_folders", folders)
    return {"ok": True, "music_folders": folders}


async def _save_uploaded_audio(upload: UploadFile) -> Path:
    orig_name = Path(upload.filename or "track.wav").name
    ext = Path(orig_name).suffix.lower()
    if ext not in AUDIO_EXTENSIONS:
        raise HTTPException(400, f"不支持的音频格式：{ext}")
    IMPORTED_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", Path(orig_name).stem).strip(" .") or "track"
    dest = IMPORTED_AUDIO_DIR / f"{safe_stem}{ext}"
    if dest.exists():
        dest = IMPORTED_AUDIO_DIR / f"{safe_stem}_{uuid.uuid4().hex[:6]}{ext}"
    content = await upload.read()
    dest.write_bytes(content)
    return dest


@app.post("/api/tracks/{track_id}/upload-audio")
async def api_upload_audio_to_track(track_id: str, file: UploadFile = File(...)) -> Dict[str, Any]:
    """Bind a dragged-and-dropped local audio file directly to an unmatched track card."""
    existing = get_track(track_id)
    if not existing:
        raise HTTPException(404, "Track not found")
    saved_path = await _save_uploaded_audio(file)
    return api_bind_local_file(track_id, {"file_path": str(saved_path), "auto_analyze": True})


@app.post("/api/playlists/{playlist_id}/upload-audio")
async def api_upload_audio_to_playlist(playlist_id: str, file: UploadFile = File(...)) -> Dict[str, Any]:
    """Handle local audio file dropped anywhere onto the DJ USB Studio window (auto-match missing track or add new)."""
    saved_path = await _save_uploaded_audio(file)
    probe = probe_audio_file(str(saved_path))

    # First check if this dropped audio matches an unmatched track in the active playlist!
    pl_tracks = list_tracks(playlist_id)
    unmatched = [t for t in pl_tracks if not (t.get("file_path") and Path(t["file_path"]).is_file())]
    for tr in unmatched:
        hit = match_online_track_to_local(tr, [probe])
        if hit:
            res = api_bind_local_file(tr["id"], {"file_path": str(saved_path), "auto_analyze": True})
            return {"ok": True, "bound_existing": True, "track": res["track"]}

    # Otherwise add as a new track in the target playlist and analyze it
    target_pl = "default" if playlist_id == "all" else playlist_id
    probe["match_status"] = "local"
    probe["match_score"] = 1.0
    saved = upsert_track(probe, playlist_id=target_pl)
    try:
        dsp = analyze_full_track(
            str(saved_path),
            compute_pioneer_buffers=False,
            genre_tag=str(probe.get("genre") or ""),
            title=str(probe.get("title") or ""),
        )
        dsp["id"] = saved["id"]
        saved = upsert_track(dsp)
    except Exception:
        pass
    # Auto-fetch high-res cover artwork & album/genre/year for tagless WAV/audio drops!
    enriched_info = None
    if saved and needs_enrichment(saved):
        try:
            enr = enrich_track_metadata(saved, force=False)
            if enr.get("matched") and enr.get("patch"):
                enr_patch = dict(enr["patch"])
                enr_patch["id"] = saved["id"]
                saved = upsert_track(enr_patch)
                enriched_info = {"provider": enr.get("provider"), "fields": list(enr["patch"].keys())}
        except Exception:
            pass
    return {"ok": True, "bound_existing": False, "track": saved, "enriched": enriched_info}


@app.post("/api/import/text-or-csv")
def api_import_text_or_csv(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Parse pasted tracklist text, Quick Music Preview CSV, or .djusb.json bundle into a playlist."""
    raw = str(payload.get("content") or "").strip()
    playlist_id = str(payload.get("playlist_id") or "default")
    playlist_name = str(payload.get("playlist_name") or "").strip()
    if not raw:
        raise HTTPException(400, "Empty content")

    # Auto-detect .djusb.json / JSON payload
    stripped_bom = raw.lstrip("\ufeff")
    if stripped_bom.startswith("{") or stripped_bom.startswith("["):
        try:
            obj = json.loads(stripped_bom)
            if isinstance(obj, dict) and (isinstance(obj.get("tracks"), list) or isinstance(obj.get("crates"), list)):
                if playlist_name and not obj.get("playlist_name"):
                    obj["playlist_name"] = playlist_name
                return api_import_from_extension(obj)
            if isinstance(obj, list):
                return api_import_from_extension(
                    {"playlist_id": playlist_id if not playlist_name else "", "playlist_name": playlist_name, "tracks": obj}
                )
        except Exception:
            pass

    # Auto-detect Pioneer Rekordbox XML export (imports crates + local audio file paths!)
    if "<DJ_PLAYLISTS" in stripped_bom or "<COLLECTION" in stripped_bom:
        xml_obj = parse_rekordbox_xml(stripped_bom)
        if xml_obj:
            if playlist_name and not xml_obj.get("crates"):
                xml_obj["playlist_name"] = playlist_name
            return api_import_from_extension(xml_obj)

    # Auto-detect .m3u / .m3u8 playlists (preserves local audio paths + #EXTINF metadata!)
    m3u_items = parse_m3u_playlist(stripped_bom)
    if m3u_items:
        return api_import_from_extension(
            {"playlist_id": playlist_id if not playlist_name else "", "playlist_name": playlist_name, "tracks": m3u_items}
        )

    parsed: List[Dict[str, Any]] = []
    # Detect CSV header (from Quick Music Preview CSV export)
    first_line = stripped_bom.splitlines()[0]
    if "Title" in first_line and "Artist" in first_line and "," in first_line:
        reader = csv.DictReader(io.StringIO(stripped_bom))
        for row in reader:
            title = (row.get("Title") or "").strip()
            artist = (row.get("Artist") or "").strip()
            if not title and not artist:
                continue
            parsed.append(
                {
                    "title": title,
                    "artist": artist,
                    "album": (row.get("Album") or "").strip(),
                    "bpm": float(row.get("BPM") or 0) if (row.get("BPM") or "").replace(".", "", 1).isdigit() else 0,
                    "camelot": (row.get("Camelot") or "").strip(),
                    "key": (row.get("Musical_Key") or "").strip(),
                    "energy": int(row.get("Energy") or 0) if (row.get("Energy") or "").isdigit() else 0,
                    "tags": [x.strip() for x in (row.get("Tags") or "").split(";") if x.strip()],
                    "note": (row.get("Note") or "").strip(),
                    "local_file": (row.get("Local_File") or "").strip(),
                    "source_url": (row.get("Primary_URL") or "").strip(),
                }
            )
    else:
        for line in raw.splitlines():
            clean = line.strip()
            if not clean or clean.startswith("#") or clean.startswith("==="):
                continue
            # Strip leading timestamps / track numbers
            clean = re.sub(r"^(?:\[\d{1,2}:\d{2}(?::\d{2})?\]|\d{1,2}:\d{2}(?::\d{2})?|[A-Za-z]?\d{1,2}[.):\-–—])\s+", "", clean)
            # Strip metadata prefixes like "128 BPM | 8A | "
            if " | " in clean:
                segs = [s.strip() for s in clean.split(" | ") if s.strip()]
                for seg in segs:
                    if " - " in seg:
                        clean = seg
                        break
            if " - " in clean:
                artist, title = clean.split(" - ", 1)
                parsed.append({"artist": artist.strip(), "title": title.strip()})
            else:
                parsed.append({"artist": "", "title": clean})

    return api_import_from_extension(
        {"playlist_id": playlist_id if not playlist_name else "", "playlist_name": playlist_name, "tracks": parsed}
    )


# ==========================================
# Full-Track Batch DSP Analysis Job
# ==========================================
@app.post("/api/analyze")
def api_start_analyze(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    track_ids = payload.get("track_ids") or []
    playlist_id = payload.get("playlist_id")
    force = bool(payload.get("force", False))

    if track_ids:
        targets = [get_track(str(tid)) for tid in track_ids]
        targets = [t for t in targets if t and t.get("file_path") and Path(t["file_path"]).is_file()]
    else:
        targets = [
            t
            for t in list_tracks(playlist_id or "all")
            if t.get("file_path") and Path(t["file_path"]).is_file() and (
                force
                or not t.get("analyzed")
                or not t.get("phrases")
                or not (isinstance(t.get("mix_profile"), dict) and t["mix_profile"].get("source") in ("dsp_hpss", "demucs"))
            )
        ]

    job_id = f"job-{uuid.uuid4().hex[:10]}"
    JOBS[job_id] = {
        "id": job_id,
        "type": "analyze",
        "status": "running",
        "current": 0,
        "total": len(targets),
        "message": "正在准备整曲声学分析…",
        "errors": [],
    }

    def _run() -> None:
        try:
            for idx, tr in enumerate(targets, start=1):
                JOBS[job_id]["current"] = idx
                JOBS[job_id]["message"] = f"[{idx}/{len(targets)}] 正在分析：{tr.get('artist')} - {tr.get('title')}"
                try:
                    dsp = analyze_full_track(
                        tr["file_path"],
                        compute_pioneer_buffers=False,
                        genre_tag=str(tr.get("genre") or ""),
                        title=str(tr.get("title") or ""),
                    )
                    patch = {
                        "id": tr["id"],
                        "duration": dsp["duration"],
                        "bpm": dsp["bpm"],
                        "first_beat_ms": dsp["first_beat_ms"],
                        "camelot": dsp["camelot"],
                        "musical_key": dsp["musical_key"],
                        "waveform_ui": dsp["waveform_ui"],
                        "phrases": dsp.get("phrases", []),
                        "drop_profile": dsp.get("drop_profile", {}),
                        "mix_profile": dsp.get("mix_profile", {}),
                        "analyzed": True,
                    }
                    if force or not tr.get("edm_style"):
                        patch["edm_style"] = dsp.get("edm_style", "")
                    if not tr.get("energy"):
                        patch["energy"] = dsp["energy"]
                    if not tr.get("cues"):
                        patch["cues"] = dsp["cues"]
                    saved_tr = upsert_track(patch)
                    # Auto-enrich missing cover artwork & catalog metadata during batch analysis
                    if saved_tr and needs_enrichment(saved_tr):
                        try:
                            enr = enrich_track_metadata(saved_tr, force=False)
                            if enr.get("matched") and enr.get("patch"):
                                ep = dict(enr["patch"])
                                ep["id"] = tr["id"]
                                upsert_track(ep)
                        except Exception:
                            pass
                except Exception as exc:
                    JOBS[job_id]["errors"].append(f"{tr.get('title')}: {exc}")
            JOBS[job_id]["status"] = "done"
            JOBS[job_id]["message"] = f"整曲分析与封面补全完成（{len(targets)} 首）"
        except Exception as exc:
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["message"] = str(exc)

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "job_id": job_id, "total": len(targets)}


# ==========================================
# Plan B: Local Demucs v4 (htdemucs) 4-Stem Engine API
# ==========================================
@app.get("/api/stems/status")
def api_stems_status() -> Dict[str, Any]:
    return {"ok": True, **get_stem_engine_status()}


@app.post("/api/stems/separate")
def api_start_stem_separation(payload: Dict[str, Any] = Body(default={})) -> Dict[str, Any]:
    """Run local Demucs v4 4-stem separation for selected track_ids or an entire playlist."""
    status = get_stem_engine_status()
    if not status["available"]:
        raise HTTPException(
            400,
            f"本地未安装 Demucs 分轨引擎（缺少 {', '.join(status['missing'])}）。请在终端执行：{status['install_hint']}",
        )

    track_ids = (payload or {}).get("track_ids") or []
    playlist_id = (payload or {}).get("playlist_id")
    force = bool((payload or {}).get("force", False))

    if track_ids:
        raw_targets = [get_track(str(tid)) for tid in track_ids]
        targets = [
            t
            for t in raw_targets
            if t
            and t.get("file_path")
            and Path(t["file_path"]).is_file()
            and (
                force
                or not track_has_stems(t["id"])
                or (t.get("mix_profile") or {}).get("source") != "demucs"
            )
        ]
    else:
        targets = [
            t
            for t in list_tracks(playlist_id or "all")
            if t.get("file_path")
            and Path(t["file_path"]).is_file()
            and (
                force
                or not track_has_stems(t["id"])
                or (t.get("mix_profile") or {}).get("source") != "demucs"
            )
        ]

    job_id = f"stems-{uuid.uuid4().hex[:10]}"
    JOBS[job_id] = {
        "id": job_id,
        "type": "stems",
        "status": "running",
        "current": 0,
        "total": len(targets),
        "device": status["device"],
        "device_label": status["device_label"],
        "message": f"正在准备 Demucs 四分轨（{status['device_label']}）…",
        "errors": [],
    }

    if not targets:
        JOBS[job_id]["status"] = "done"
        JOBS[job_id]["message"] = "所选曲目均已完成 Demucs 四分轨分离，可直接开启「去人声 / 纯人声」混音。"
        return {"ok": True, "job_id": job_id, "total": 0}

    def _run() -> None:
        done_cnt = 0
        try:
            for idx, tr in enumerate(targets, start=1):
                JOBS[job_id]["current"] = idx
                label = f"{tr.get('artist') or ''} - {tr.get('title') or tr.get('file_name') or ''}".strip(" -")

                def _cb(stage_msg: str) -> None:
                    JOBS[job_id]["message"] = f"[{idx}/{len(targets)}] {label} · {stage_msg}"

                _cb("启动 Demucs 分轨…")
                try:
                    res = separate_track_stems(tr, save_audio=True, progress_cb=_cb)
                    upsert_track({"id": tr["id"], "mix_profile": res["mix_profile"]})
                    done_cnt += 1
                except Exception as exc:
                    JOBS[job_id]["errors"].append(f"{tr.get('title')}: {exc}")

            JOBS[job_id]["status"] = "done"
            JOBS[job_id]["message"] = (
                f"Demucs 四分轨完成（{done_cnt}/{len(targets)} 首 · {status['device_label']}），"
                "已升级真声源人声热区并解锁「去人声 / 纯人声」实时混音！"
            )
        except Exception as exc:
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["message"] = f"分轨失败：{exc}"

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "job_id": job_id, "total": len(targets), "device": status["device"]}


# ==========================================
# Plan C+: Multi-Provider AI Music Director & Pair Coach API
# ==========================================
@app.get("/api/ai/status")
def api_ai_status() -> Dict[str, Any]:
    saved = get_setting("ai_director_config", {})
    return {"ok": True, **get_ai_director_status(saved)}


@app.post("/api/ai/config")
def api_ai_save_config(payload: Dict[str, Any] = Body(default={})) -> Dict[str, Any]:
    """Save multi-provider AI Director settings (Ollama, Codex CLI, Antigravity CLI, Gemini/Claude CLI, OpenAI/Gemini API)."""
    prev = get_setting("ai_director_config", {})
    merged = merge_ai_config(prev, payload or {})
    set_setting("ai_director_config", merged)
    return {"ok": True, **get_ai_director_status(merged)}


@app.post("/api/ai/test")
def api_ai_test_connection(payload: Dict[str, Any] = Body(default={})) -> Dict[str, Any]:
    """Test live connectivity for the selected AI provider & credentials."""
    prev = get_setting("ai_director_config", {})
    body = payload or {}
    merged = merge_ai_config(prev, body)
    provider = str(body.get("provider") or merged.get("provider") or "ollama").strip()
    model = str(body.get("model") or "").strip()
    try:
        return test_ai_connection(saved_config=merged, provider_override=provider, model_override=model)
    except Exception as exc:
        raise HTTPException(502, str(exc))


@app.post("/api/ai/curate")
def api_ai_curate_setlist(payload: Dict[str, Any] = Body(default={})) -> Dict[str, Any]:
    """Use active AI Music Director provider to craft a narrative DJ set order, chapters & transition notes."""
    body = payload or {}
    playlist_id = str(body.get("playlist_id") or "default").strip()
    brief = str(body.get("brief") or "").strip()
    provider = str(body.get("provider") or "").strip()
    model = str(body.get("model") or "").strip()
    tb_raw = body.get("target_bpm")
    target_bpm = float(tb_raw) if (tb_raw is not None and str(tb_raw).strip() != "" and float(tb_raw) >= 50.0) else None
    tolerance_pct = float(body.get("tolerance_pct") or 8.0)

    saved = get_setting("ai_director_config", {})
    tracks = [_enrich_track_for_ui(t) for t in list_tracks(playlist_id)]
    try:
        return curate_setlist_with_ai(
            tracks=tracks,
            brief=brief,
            target_bpm=target_bpm,
            tolerance_pct=tolerance_pct,
            model=model,
            provider=provider,
            saved_config=saved,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(502, str(exc))


@app.post("/api/ai/coach-pair")
def api_ai_coach_pair(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Use active AI provider to give bespoke DJ transition guidance for Deck A -> Deck B."""
    id_a = str(payload.get("track_a_id") or "").strip()
    id_b = str(payload.get("track_b_id") or "").strip()
    provider = str(payload.get("provider") or "").strip()
    model = str(payload.get("model") or "").strip()
    style = str(payload.get("style") or "auto").strip()
    technique = str(payload.get("technique") or "auto").strip()
    tb_raw = payload.get("target_bpm")
    target_bpm = float(tb_raw) if (tb_raw is not None and str(tb_raw).strip() != "" and float(tb_raw) >= 50.0) else None

    tr_a = get_track(id_a)
    tr_b = get_track(id_b)
    if not tr_a or not tr_b:
        raise HTTPException(404, "Deck A 或 Deck B 曲目不存在")
    tr_a = _enrich_track_for_ui(tr_a)
    tr_b = _enrich_track_for_ui(tr_b)
    mix_plan = build_mix_plan(tr_a, tr_b, style_override=style, technique_override=technique, target_bpm=target_bpm)
    saved = get_setting("ai_director_config", {})
    try:
        return coach_pair_with_ai(
            tr_a,
            tr_b,
            mix_plan,
            model=model,
            provider=provider,
            saved_config=saved,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(502, str(exc))


# ==========================================
# Online Artwork & Metadata Auto-Enrichment API
# ==========================================
@app.post("/api/tracks/{track_id}/enrich")
def api_enrich_single_track(track_id: str, payload: Dict[str, Any] = Body(default={})) -> Dict[str, Any]:
    """Match high-res cover artwork, album, genre & release year online for a single track (great for tagless WAVs)."""
    tr = get_track(track_id)
    if not tr:
        raise HTTPException(404, "Track not found")
    force = bool((payload or {}).get("force", False))
    enr = enrich_track_metadata(tr, force=force)
    updated = tr
    if enr.get("matched") and enr.get("patch"):
        ep = dict(enr["patch"])
        ep["id"] = track_id
        updated = upsert_track(ep)
    return {
        "ok": True,
        "matched": bool(enr.get("matched")),
        "provider": enr.get("provider", ""),
        "score": enr.get("score", 0.0),
        "updated_fields": list((enr.get("patch") or {}).keys()),
        "track": updated,
    }


@app.post("/api/enrich")
def api_batch_enrich(payload: Dict[str, Any] = Body(default={})) -> Dict[str, Any]:
    """Batch-enrich missing cover artwork & catalog metadata for all tracks in a playlist."""
    playlist_id = str((payload or {}).get("playlist_id") or "all")
    force = bool((payload or {}).get("force", False))
    targets = [t for t in list_tracks(playlist_id) if force or needs_enrichment(t)]

    job_id = f"enrich-{uuid.uuid4().hex[:10]}"
    JOBS[job_id] = {
        "id": job_id,
        "type": "enrich",
        "status": "running",
        "current": 0,
        "total": len(targets),
        "matched_count": 0,
        "message": "正在联网匹配缺封面与缺失信息…",
        "errors": [],
    }

    def _run() -> None:
        matched_cnt = 0
        try:
            for idx, tr in enumerate(targets, start=1):
                JOBS[job_id]["current"] = idx
                JOBS[job_id]["message"] = f"[{idx}/{len(targets)}] 正在匹配封面与专辑：{tr.get('artist')} - {tr.get('title')}"
                try:
                    enr = enrich_track_metadata(tr, force=force)
                    if enr.get("matched") and enr.get("patch"):
                        ep = dict(enr["patch"])
                        ep["id"] = tr["id"]
                        upsert_track(ep)
                        matched_cnt += 1
                        JOBS[job_id]["matched_count"] = matched_cnt
                except Exception as exc:
                    JOBS[job_id]["errors"].append(f"{tr.get('title')}: {exc}")
            JOBS[job_id]["status"] = "done"
            JOBS[job_id]["message"] = f"封面与信息补全完成：成功匹配 {matched_cnt} / {len(targets)} 首"
        except Exception as exc:
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["message"] = str(exc)

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "job_id": job_id, "total": len(targets)}


# ==========================================
# USB Drive Detection & XDJ-RX3 Native Export Job
# ==========================================
@app.get("/api/usb/drives")
def api_usb_drives() -> Dict[str, Any]:
    return {"ok": True, "drives": list_usb_drives()}


@app.post("/api/usb/export")
def api_usb_export(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    usb_path = str(payload.get("usb_path") or "").strip()
    playlist_ids = payload.get("playlist_ids") or []
    clean_pioneer = bool(payload.get("clean_pioneer", True))

    if not usb_path:
        raise HTTPException(400, "请选择目标 U 盘或导出目录")

    all_pls = list_playlists()
    selected_pls = [p for p in all_pls if (not playlist_ids or p["id"] in playlist_ids)]
    playlists_with_tracks = []
    for pl in selected_pls:
        trks = list_tracks(pl["id"])
        if trks:
            playlists_with_tracks.append({"id": pl["id"], "name": pl["name"], "tracks": trks})

    if not playlists_with_tracks:
        raise HTTPException(400, "所选歌单为空")

    job_id = f"usb-{uuid.uuid4().hex[:10]}"
    JOBS[job_id] = {
        "id": job_id,
        "type": "usb_export",
        "status": "running",
        "stage": "init",
        "current": 0,
        "total": 1,
        "message": "正在初始化 Pioneer XDJ-RX3 U 盘导出…",
        "result": None,
        "error": "",
    }

    def _on_progress(upd: Dict[str, Any]) -> None:
        JOBS[job_id].update(upd)

    def _run() -> None:
        try:
            res = export_to_xdj_rx3_usb(
                usb_root_path=usb_path,
                playlists_with_tracks=playlists_with_tracks,
                progress_cb=_on_progress,
                clean_pioneer_dir=clean_pioneer,
            )
            JOBS[job_id]["status"] = "done"
            JOBS[job_id]["result"] = res
            JOBS[job_id]["message"] = (
                f"导出并自检通过！已写入 {res['exported_tracks']} 首曲目、"
                f"{res['exported_playlists']} 个歌单到 XDJ-RX3 U 盘。"
            )
        except Exception as exc:
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["error"] = str(exc)
            JOBS[job_id]["message"] = f"导出失败：{exc}"

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "job_id": job_id}


@app.get("/api/jobs/{job_id}")
def api_job_status(job_id: str) -> Dict[str, Any]:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {"ok": True, "job": job}


# ==========================================
# Full-Track Audio Streaming (HTTP Range Support) & Artwork
# ==========================================
@app.get("/api/audio/{track_id}")
def api_stream_audio(track_id: str, request: Request, stem: str = "full"):
    tr = get_track(track_id)
    if not tr or not tr.get("file_path") or not Path(tr["file_path"]).is_file():
        raise HTTPException(404, "Local audio file not found")

    stem_clean = str(stem or "full").strip().lower()
    file_path = Path(tr["file_path"])
    if stem_clean in ("instrumental", "vocals"):
        stem_path = get_track_stem_paths(track_id).get(stem_clean)
        if stem_path and stem_path.is_file():
            file_path = stem_path

    file_size = file_path.stat().st_size
    mime_type, _ = mimetypes.guess_type(str(file_path))
    if not mime_type:
        ext = file_path.suffix.lower()
        mime_type = {
            ".flac": "audio/flac",
            ".wav": "audio/wav",
            ".aiff": "audio/aiff",
            ".aif": "audio/aiff",
            ".mp3": "audio/mpeg",
            ".m4a": "audio/mp4",
            ".ogg": "audio/ogg",
        }.get(ext, "application/octet-stream")

    range_header = request.headers.get("range")
    if not range_header:
        return FileResponse(str(file_path), media_type=mime_type, headers={"Accept-Ranges": "bytes"})

    m = re.match(r"bytes=(\d*)-(\d*)", range_header)
    if not m:
        return FileResponse(str(file_path), media_type=mime_type, headers={"Accept-Ranges": "bytes"})

    start = int(m.group(1)) if m.group(1) else 0
    # For open-ended ranges ("bytes=start-"), stream cleanly to EOF so macOS WebKit/AVFoundation
    # never stalls or drops audio at an arbitrary 2MB boundary during long playback or seeks.
    end = int(m.group(2)) if m.group(2) else (file_size - 1)
    end = min(end, file_size - 1)
    if start >= file_size:
        raise HTTPException(416, "Requested range not satisfiable")

    chunk_len = end - start + 1

    def _iter_file():
        with open(file_path, "rb") as f:
            f.seek(start)
            remaining = chunk_len
            while remaining > 0:
                data = f.read(min(65536, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(
        _iter_file(),
        status_code=206,
        media_type=mime_type,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(chunk_len),
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/artwork/{filename}")
def api_artwork(filename: str):
    safe = Path(filename).name
    target = ARTWORK_CACHE_DIR / safe
    if not target.is_file():
        raise HTTPException(404, "Artwork not found")
    return FileResponse(str(target), media_type="image/jpeg")


# Serve desktop web UI
if UI_DIR.exists():
    app.mount("/", StaticFiles(directory=str(UI_DIR), html=True), name="ui")
