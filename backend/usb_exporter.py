"""Cross-platform USB drive detection & Pioneer XDJ-RX3 native USB exporter.

Writes:
  - /Contents/<SafeArtist>/<SafeTrack>.<ext>  (XDJ-RX3 compliant audio, auto-sanitized via FFmpeg)
  - /PIONEER/Artwork/00001/a<id>.jpg          (Album cover art for XDJ-RX3 screen)
  - /PIONEER/USBANLZ/P001/<hex>/ANLZ0000.DAT  (Beatgrid + Mono Preview + Legacy Cues)
  - /PIONEER/USBANLZ/P001/<hex>/ANLZ0000.EXT  (Color Preview/Scroll + Extended Hot Cues A-H)
  - /PIONEER/USBANLZ/P001/<hex>/ANLZ0000.2EX  (XDJ-RX3 / CDJ-3000 3-Band Waveforms)
  - /PIONEER/rekordbox/export.pdb             (DeviceSQL 20-table binary database)
  - /rekordbox.xml                            (Bonus DJ_PLAYLISTS XML backup)
"""

from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .audio_dsp import (
    analyze_full_track,
    check_xdj_rx3_compatibility,
    probe_audio_file,
    transcode_for_xdj_rx3,
)
from .db import ARTWORK_CACHE_DIR
from .pioneer_anlz import verify_anlz_file, write_track_anlz_files
from .pioneer_pdb import build_export_pdb, verify_export_pdb

XDJ_RX3_SUPPORTED_FS = {"fat32", "msdos", "ms-dos", "exfat", "hfs", "hfs+", "apfs_no"}


def _safe_usb_name(name: str, max_len: int = 60, fallback: str = "Track") -> str:
    """Make a FAT32 / XDJ-RX3 safe filename/folder name."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", str(name or "").strip())
    s = re.sub(r"\s+", " ", s).strip(" .")
    if not s:
        return fallback
    return s[:max_len].strip(" .") or fallback


def list_usb_drives() -> List[Dict[str, Any]]:
    """Detect mounted removable USB drives (macOS & Windows) with XDJ-RX3 filesystem check."""
    drives: List[Dict[str, Any]] = []
    sys_name = platform.system()

    if sys_name == "Darwin":
        vol_root = Path("/Volumes")
        if vol_root.exists():
            for entry in sorted(vol_root.iterdir()):
                if not entry.is_dir() or entry.is_symlink():
                    continue
                if entry.name in ("Macintosh HD", "Macintosh HD - Data", "Recovery", "Preboot", "VM"):
                    continue
                info = _inspect_macos_volume(entry)
                if info:
                    drives.append(info)
    elif sys_name == "Windows":
        drives.extend(_inspect_windows_volumes())
    else:
        for base in (Path("/media"), Path("/mnt")):
            if base.exists():
                for entry in sorted(base.iterdir()):
                    if entry.is_dir():
                        usage = shutil.disk_usage(entry)
                        drives.append(
                            {
                                "name": entry.name,
                                "path": str(entry),
                                "filesystem": "UNKNOWN",
                                "xdj_compatible": True,
                                "warning": "",
                                "total_gb": round(usage.total / (1024**3), 1),
                                "free_gb": round(usage.free / (1024**3), 1),
                                "removable": True,
                            }
                        )
    return drives


def _inspect_macos_volume(vol_path: Path) -> Optional[Dict[str, Any]]:
    try:
        res = subprocess.run(["diskutil", "info", str(vol_path)], capture_output=True, text=True, timeout=5)
        out = res.stdout or ""
        fs_match = re.search(r"File System Personality:\s*(.+)", out)
        fs_raw = (fs_match.group(1).strip() if fs_match else "Unknown")
        fs_low = fs_raw.lower()
        internal = bool(re.search(r"Device Location:\s*Internal", out, re.I))
        removable = not internal

        usage = shutil.disk_usage(vol_path)
        compatible = True
        warning = ""
        if "ntfs" in fs_low:
            compatible = False
            warning = "NTFS 不被 XDJ-RX3 支持！请在「磁盘工具」格式化为 FAT32 (MS-DOS) 或 exFAT / Mac OS 扩展 (HFS+)。"
        elif "apfs" in fs_low:
            compatible = False
            warning = "APFS 不被 XDJ-RX3 支持！请格式化为 FAT32 (MS-DOS)、exFAT 或 Mac OS 扩展日志式 (HFS+)。"

        return {
            "name": vol_path.name,
            "path": str(vol_path),
            "filesystem": fs_raw,
            "xdj_compatible": compatible,
            "warning": warning,
            "total_gb": round(usage.total / (1024**3), 1),
            "free_gb": round(usage.free / (1024**3), 1),
            "removable": removable,
        }
    except Exception:
        return None


def _inspect_windows_volumes() -> List[Dict[str, Any]]:
    out_list: List[Dict[str, Any]] = []
    try:
        ps_cmd = (
            "Get-Volume | Where-Object {$_.DriveLetter -and $_.DriveType -eq 'Removable'} | "
            "Select-Object DriveLetter,FileSystemLabel,FileSystem,Size,SizeRemaining | ConvertTo-Json"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=6)
        if res.returncode == 0 and res.stdout.strip():
            import json
            raw = json.loads(res.stdout)
            items = raw if isinstance(raw, list) else [raw]
            for it in items:
                letter = it.get("DriveLetter")
                if not letter:
                    continue
                fs_raw = str(it.get("FileSystem") or "Unknown")
                fs_low = fs_raw.lower()
                compatible = fs_low in ("fat32", "exfat", "fat")
                warning = "" if compatible else f"{fs_raw} 不被 XDJ-RX3 支持，请格式化为 FAT32 或 exFAT。"
                out_list.append(
                    {
                        "name": f"{it.get('FileSystemLabel') or 'USB'} ({letter}:)",
                        "path": f"{letter}:\\",
                        "filesystem": fs_raw,
                        "xdj_compatible": compatible,
                        "warning": warning,
                        "total_gb": round(float(it.get("Size") or 0) / (1024**3), 1),
                        "free_gb": round(float(it.get("SizeRemaining") or 0) / (1024**3), 1),
                        "removable": True,
                    }
                )
    except Exception:
        pass
    return out_list


def export_to_xdj_rx3_usb(
    usb_root_path: str,
    playlists_with_tracks: List[Dict[str, Any]],
    progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
    clean_pioneer_dir: bool = True,
) -> Dict[str, Any]:
    """Export ordered playlists & local tracks directly to a Pioneer XDJ-RX3 USB drive (or folder).

    Args:
        usb_root_path: Root path of target USB volume (or local output folder for preview/testing).
        playlists_with_tracks: [{"id": str, "name": str, "tracks": [track_dict, ...]}, ...]
        progress_cb: optional callback receiving live status updates.
    """
    root = Path(usb_root_path).expanduser().resolve()
    if not root.exists():
        root.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise ValueError(f"Target path is not a directory: {usb_root_path}")

    def emit(stage: str, current: int, total: int, message: str) -> None:
        if progress_cb:
            progress_cb({"stage": stage, "current": current, "total": total, "message": message})

    # Deduplicate tracks across selected playlists while preserving playlist track ordering
    unique_tracks: List[Dict[str, Any]] = []
    track_id_to_pdb_id: Dict[str, int] = {}
    skipped_unmatched: List[str] = []

    for pl in playlists_with_tracks:
        for t in pl.get("tracks") or []:
            fpath = str(t.get("file_path") or "").strip()
            if not fpath or not Path(fpath).is_file():
                skipped_unmatched.append(f"{t.get('artist', '')} - {t.get('title', '')}".strip(" -"))
                continue
            tid = str(t["id"])
            if tid not in track_id_to_pdb_id:
                pdb_id = len(unique_tracks) + 1
                track_id_to_pdb_id[tid] = pdb_id
                copy_t = dict(t)
                copy_t["pdb_id"] = pdb_id
                unique_tracks.append(copy_t)

    if not unique_tracks:
        raise ValueError("所选歌单中没有已匹配本机音频文件的曲目，无法导出到 U 盘。")

    pioneer_dir = root / "PIONEER"
    contents_dir = root / "Contents"
    if clean_pioneer_dir and pioneer_dir.exists():
        shutil.rmtree(pioneer_dir, ignore_errors=True)
    pioneer_dir.mkdir(parents=True, exist_ok=True)
    contents_dir.mkdir(parents=True, exist_ok=True)

    total_steps = len(unique_tracks) + 3
    pdb_tracks: List[Dict[str, Any]] = []
    converted_files: List[str] = []
    verified_anlz_count = 0

    for idx, t in enumerate(unique_tracks, start=1):
        pdb_id = t["pdb_id"]
        src_path = Path(t["file_path"])
        safe_artist = _safe_usb_name(t.get("artist") or "Unknown Artist", max_len=40, fallback="Artist")
        safe_album = _safe_usb_name(t.get("album") or "DJ Set", max_len=40, fallback="Set")
        safe_title = _safe_usb_name(f"{pdb_id:03d} {t.get('title') or src_path.stem}", max_len=64, fallback=f"Track_{pdb_id:03d}")

        emit("audio", idx, total_steps, f"[{idx}/{len(unique_tracks)}] 处理音频与三频波形：{t.get('artist')} - {t.get('title')}")

        # 1. Check XDJ-RX3 compatibility & copy or transcode to /Contents/<Artist>/<Album>/<File>
        compat, reason = check_xdj_rx3_compatibility(t)
        dest_dir = contents_dir / safe_artist / safe_album
        dest_dir.mkdir(parents=True, exist_ok=True)

        if compat:
            dest_file = dest_dir / f"{safe_title}{src_path.suffix.lower()}"
            shutil.copy2(src_path, dest_file)
        else:
            dest_file = transcode_for_xdj_rx3(str(src_path), dest_dir / safe_title, bit_depth=16)
            converted_files.append(f"{src_path.name} → {dest_file.name} ({reason})")

        # Re-probe exported file for exact file_size, sample_rate, sample_depth, bitrate, duration
        exported_probe = probe_audio_file(str(dest_file))
        rel_audio_path = "/" + dest_file.relative_to(root).as_posix()

        # 2. Export album artwork to /PIONEER/Artwork/00001/a{pdb_id}.jpg
        artwork_usb_path = ""
        art_cache_name = str(t.get("artwork_file") or "")
        if art_cache_name and (ARTWORK_CACHE_DIR / art_cache_name).is_file():
            art_dir = pioneer_dir / "Artwork" / "00001"
            art_dir.mkdir(parents=True, exist_ok=True)
            art_dest = art_dir / f"a{pdb_id}.jpg"
            shutil.copy2(ARTWORK_CACHE_DIR / art_cache_name, art_dest)
            artwork_usb_path = f"/PIONEER/Artwork/00001/a{pdb_id}.jpg"

        # 3. Full-track 3-band waveform + beatgrid + Hot Cues -> ANLZ0000.DAT/.EXT/.2EX
        dsp = analyze_full_track(str(dest_file), compute_pioneer_buffers=True)
        bpm = float(t.get("bpm") or dsp["bpm"] or 120.0)
        first_beat_ms = int(t.get("first_beat_ms") or dsp["first_beat_ms"] or 0)
        duration_sec = float(exported_probe.get("duration") or dsp["duration"] or t.get("duration") or 180.0)
        cues = t.get("cues") if (isinstance(t.get("cues"), list) and len(t["cues"]) > 0) else dsp["cues"]
        phrases = t.get("phrases") if (isinstance(t.get("phrases"), list) and len(t["phrases"]) > 0) else dsp.get("phrases", [])

        hash_hex = hashlib.md5(f"{pdb_id}:{rel_audio_path}".encode("utf-8")).hexdigest()[:8].upper()
        anlz_rel_dir = f"/PIONEER/USBANLZ/P001/{hash_hex}"
        anlz_dir = root / anlz_rel_dir.lstrip("/")
        anlz_files = write_track_anlz_files(
            out_dir=anlz_dir,
            track_usb_path=rel_audio_path,
            bpm=bpm,
            duration_sec=duration_sec,
            first_beat_ms=first_beat_ms,
            cues=cues,
            waveforms=dsp["pioneer_waveforms"],
            phrases=phrases,
        )

        # Verify all 3 ANLZ files immediately
        for f_key in ("dat", "ext", "2ex"):
            verify_anlz_file(anlz_files[f_key])
        verified_anlz_count += 1

        tags_list = t.get("tags") if isinstance(t.get("tags"), list) else []
        comment_parts = []
        if t.get("comment"):
            comment_parts.append(str(t["comment"]).strip())
        if tags_list:
            comment_parts.append(" ".join(f"#{tg}" for tg in tags_list))

        pdb_tracks.append(
            {
                "pdb_id": pdb_id,
                "title": t.get("title") or exported_probe["title"],
                "artist": t.get("artist") or exported_probe["artist"],
                "album": t.get("album") or exported_probe["album"],
                "genre": t.get("genre") or exported_probe["genre"],
                "label": t.get("label") or exported_probe["label"],
                "year": int(t.get("year") or exported_probe["year"] or 0),
                "comment": " | ".join(comment_parts),
                "rating": int(t.get("rating") or t.get("energy") or 0),
                "energy": int(t.get("energy") or 0),
                "color_id": int(t.get("color_id") or 0),
                "camelot": t.get("camelot") or dsp["camelot"],
                "musical_key": t.get("musical_key") or dsp["musical_key"],
                "bpm": bpm,
                "duration": duration_sec,
                "sample_rate": int(exported_probe["sample_rate"]),
                "sample_depth": int(exported_probe["sample_depth"]),
                "bitrate": int(exported_probe["bitrate"]),
                "file_size": int(exported_probe["file_size"]),
                "filename": dest_file.name,
                "file_path": rel_audio_path,
                "analyze_path": f"{anlz_rel_dir}/ANLZ0000.DAT",
                "artwork_usb_path": artwork_usb_path,
                "cues": cues,
                "first_beat_ms": first_beat_ms,
            }
        )

    # 4. Build playlists list using PDB integer IDs
    pdb_playlists: List[Dict[str, Any]] = []
    for pl_idx, pl in enumerate(playlists_with_tracks, start=1):
        pl_track_pdb_ids = [
            track_id_to_pdb_id[str(t["id"])]
            for t in (pl.get("tracks") or [])
            if str(t["id"]) in track_id_to_pdb_id
        ]
        if pl_track_pdb_ids:
            pdb_playlists.append(
                {
                    "pdb_id": pl_idx,
                    "name": str(pl.get("name") or f"Set {pl_idx}")[:48],
                    "track_ids": pl_track_pdb_ids,
                }
            )

    # 5. Write /PIONEER/rekordbox/export.pdb
    emit("pdb", len(unique_tracks) + 1, total_steps, "正在写入 Pioneer DeviceSQL 数据库 (export.pdb)…")
    pdb_path = pioneer_dir / "rekordbox" / "export.pdb"
    pdb_meta = build_export_pdb(pdb_tracks, pdb_playlists, pdb_path)

    # 6. Write /rekordbox.xml backup right on USB root
    emit("xml", len(unique_tracks) + 2, total_steps, "正在生成 rekordbox.xml 备份文件…")
    xml_path = root / "rekordbox.xml"
    _write_rekordbox_xml_backup(xml_path, root, pdb_tracks, pdb_playlists)

    # 7. Independent binary round-trip verification!
    emit("verify", total_steps, total_steps, "正在对 export.pdb 与 ANLZ 波形/Cue 文件执行二进制自检…")
    verification = verify_export_pdb(pdb_path)
    if len(verification["tracks"]) != len(pdb_tracks):
        raise RuntimeError(f"PDB verification track count mismatch: {len(verification['tracks'])} vs {len(pdb_tracks)}")
    if len(verification["playlists"]) != len(pdb_playlists):
        raise RuntimeError("PDB verification playlist count mismatch")

    return {
        "ok": True,
        "usb_root": str(root),
        "pdb_path": str(pdb_path),
        "xml_path": str(xml_path),
        "exported_tracks": len(pdb_tracks),
        "exported_playlists": len(pdb_playlists),
        "verified_anlz_tracks": verified_anlz_count,
        "pdb_pages": pdb_meta["pages"],
        "converted_files": converted_files,
        "skipped_unmatched": skipped_unmatched,
    }


def _write_rekordbox_xml_backup(
    xml_path: Path, usb_root: Path, tracks: List[Dict[str, Any]], playlists: List[Dict[str, Any]]
) -> None:
    root_el = ET.Element("DJ_PLAYLISTS", {"Version": "1.0.0"})
    ET.SubElement(root_el, "PRODUCT", {"Name": "DJ USB Studio", "Version": "1.0.0", "Company": "DJ USB Studio"})
    coll = ET.SubElement(root_el, "COLLECTION", {"Entries": str(len(tracks))})

    for t in tracks:
        abs_audio = (usb_root / t["file_path"].lstrip("/")).as_posix()
        loc_uri = "file://localhost" + urllib.parse.quote(abs_audio if abs_audio.startswith("/") else "/" + abs_audio, safe="/:")
        trk_el = ET.SubElement(
            coll,
            "TRACK",
            {
                "TrackID": str(t["pdb_id"]),
                "Name": str(t["title"]),
                "Artist": str(t["artist"]),
                "Album": str(t["album"]),
                "Genre": str(t["genre"]),
                "TotalTime": str(int(round(t["duration"]))),
                "AverageBpm": f"{float(t['bpm']):.2f}",
                "Tonality": str(t["camelot"] or t["musical_key"]),
                "Rating": str(int(t["rating"]) * 51),
                "Comments": str(t["comment"]),
                "SampleRate": str(int(t["sample_rate"])),
                "BitRate": str(int(t["bitrate"])),
                "Size": str(int(t["file_size"])),
                "Location": loc_uri,
            },
        )
        ET.SubElement(
            trk_el,
            "TEMPO",
            {
                "Inizio": f"{float(t.get('first_beat_ms') or 0) / 1000.0:.3f}",
                "Bpm": f"{float(t['bpm']):.2f}",
                "Metro": "4/4",
                "Battito": "1",
            },
        )
        for c in t.get("cues") or []:
            hc = int(c.get("hot_cue") or 0)
            ET.SubElement(
                trk_el,
                "POSITION_MARK",
                {
                    "Name": str(c.get("comment") or ""),
                    "Type": "0",
                    "Start": f"{float(c.get('time_ms') or 0) / 1000.0:.3f}",
                    "Num": str(hc - 1 if hc >= 1 else -1),
                },
            )

    pl_root = ET.SubElement(root_el, "PLAYLISTS")
    root_node = ET.SubElement(pl_root, "NODE", {"Type": "0", "Name": "ROOT", "Count": str(len(playlists))})
    for pl in playlists:
        pl_node = ET.SubElement(
            root_node,
            "NODE",
            {
                "Name": pl["name"],
                "Type": "1",
                "KeyType": "0",
                "Entries": str(len(pl["track_ids"])),
            },
        )
        for tid in pl["track_ids"]:
            ET.SubElement(pl_node, "TRACK", {"Key": str(tid)})

    tree = ET.ElementTree(root_el)
    ET.indent(tree, space="  ")
    tree.write(xml_path, encoding="utf-8", xml_declaration=True)
