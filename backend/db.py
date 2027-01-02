"""SQLite persistence layer for DJ USB Studio (tracks, playlists, cues, analysis cache)."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ARTWORK_CACHE_DIR = DATA_DIR / "artwork"
TRANSPOSED_AUDIO_DIR = DATA_DIR / "transposed_audio"
STEMS_CACHE_DIR = DATA_DIR / "stems"
DB_PATH = DATA_DIR / "library.db"


def ensure_data_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ARTWORK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    TRANSPOSED_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    STEMS_CACHE_DIR.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_conn():
    ensure_data_dirs()
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tracks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '',
                artist TEXT NOT NULL DEFAULT '',
                album TEXT NOT NULL DEFAULT '',
                genre TEXT NOT NULL DEFAULT '',
                label TEXT NOT NULL DEFAULT '',
                year INTEGER NOT NULL DEFAULT 0,
                comment TEXT NOT NULL DEFAULT '',
                rating INTEGER NOT NULL DEFAULT 0,
                energy INTEGER NOT NULL DEFAULT 0,
                color_id INTEGER NOT NULL DEFAULT 0,
                tags_json TEXT NOT NULL DEFAULT '[]',
                file_path TEXT NOT NULL DEFAULT '',
                file_name TEXT NOT NULL DEFAULT '',
                file_size INTEGER NOT NULL DEFAULT 0,
                file_mtime REAL NOT NULL DEFAULT 0,
                codec TEXT NOT NULL DEFAULT '',
                sample_rate INTEGER NOT NULL DEFAULT 44100,
                sample_depth INTEGER NOT NULL DEFAULT 16,
                bitrate INTEGER NOT NULL DEFAULT 320,
                duration REAL NOT NULL DEFAULT 0,
                bpm REAL NOT NULL DEFAULT 0,
                first_beat_ms INTEGER NOT NULL DEFAULT 0,
                musical_key TEXT NOT NULL DEFAULT '',
                camelot TEXT NOT NULL DEFAULT '',
                artwork_file TEXT NOT NULL DEFAULT '',
                source_url TEXT NOT NULL DEFAULT '',
                match_status TEXT NOT NULL DEFAULT 'unmatched',
                match_score REAL NOT NULL DEFAULT 0,
                analyzed INTEGER NOT NULL DEFAULT 0,
                waveform_ui_json TEXT NOT NULL DEFAULT '[]',
                cues_json TEXT NOT NULL DEFAULT '[]',
                phrases_json TEXT NOT NULL DEFAULT '[]',
                edm_style TEXT NOT NULL DEFAULT '',
                drop_profile_json TEXT NOT NULL DEFAULT '{}',
                mix_profile_json TEXT NOT NULL DEFAULT '{}',
                original_file_path TEXT NOT NULL DEFAULT '',
                original_bpm REAL NOT NULL DEFAULT 0,
                original_camelot TEXT NOT NULL DEFAULT '',
                original_musical_key TEXT NOT NULL DEFAULT '',
                transpose_semitones INTEGER NOT NULL DEFAULT 0,
                transpose_mode TEXT NOT NULL DEFAULT 'preserve_tempo',
                created_at REAL NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS playlists (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS playlist_tracks (
                playlist_id TEXT NOT NULL,
                track_id TEXT NOT NULL,
                position INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (playlist_id, track_id),
                FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE CASCADE,
                FOREIGN KEY (track_id) REFERENCES tracks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_tracks_file_path ON tracks(file_path);
            CREATE INDEX IF NOT EXISTS idx_pt_playlist_pos ON playlist_tracks(playlist_id, position);
            """
        )

        # Safe live schema migration for existing library.db files
        existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(tracks)").fetchall()}
        migrations = [
            ("phrases_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("edm_style", "TEXT NOT NULL DEFAULT ''"),
            ("drop_profile_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("mix_profile_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("original_file_path", "TEXT NOT NULL DEFAULT ''"),
            ("original_bpm", "REAL NOT NULL DEFAULT 0"),
            ("original_camelot", "TEXT NOT NULL DEFAULT ''"),
            ("original_musical_key", "TEXT NOT NULL DEFAULT ''"),
            ("transpose_semitones", "INTEGER NOT NULL DEFAULT 0"),
            ("transpose_mode", "TEXT NOT NULL DEFAULT 'preserve_tempo'"),
        ]
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE tracks ADD COLUMN {col_name} {col_def}")

        # Ensure default playlist exists
        row = conn.execute("SELECT id FROM playlists WHERE id = 'default'").fetchone()
        if not row:
            now = time.time()
            conn.execute(
                "INSERT INTO playlists (id, name, sort_order, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                ("default", "默认排歌单 / Main Set", 0, now, now),
            )


def _row_to_track(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    for json_field, out_field, default in (
        ("tags_json", "tags", []),
        ("waveform_ui_json", "waveform_ui", []),
        ("cues_json", "cues", []),
        ("phrases_json", "phrases", []),
        ("drop_profile_json", "drop_profile", {}),
        ("mix_profile_json", "mix_profile", {}),
    ):
        raw = d.pop(json_field, None)
        try:
            d[out_field] = json.loads(raw) if raw else default
        except Exception:
            d[out_field] = default
    d["analyzed"] = bool(d.get("analyzed"))
    return d


def list_playlists() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT p.*, COUNT(pt.track_id) AS track_count
            FROM playlists p
            LEFT JOIN playlist_tracks pt ON p.id = pt.playlist_id
            GROUP BY p.id
            ORDER BY p.sort_order ASC, p.created_at ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def create_playlist(name: str, playlist_id: Optional[str] = None) -> Dict[str, Any]:
    clean = (name or "").strip()[:48] or "Untitled Set"
    pid = playlist_id or f"pl-{uuid.uuid4().hex[:10]}"
    now = time.time()
    with get_conn() as conn:
        max_order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM playlists").fetchone()[0]
        conn.execute(
            "INSERT OR REPLACE INTO playlists (id, name, sort_order, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (pid, clean, int(max_order) + 1, now, now),
        )
        row = conn.execute("SELECT * FROM playlists WHERE id = ?", (pid,)).fetchone()
        out = dict(row)
        out["track_count"] = 0
        return out


def rename_playlist(playlist_id: str, name: str) -> Optional[Dict[str, Any]]:
    clean = (name or "").strip()[:48]
    if not clean:
        return None
    with get_conn() as conn:
        conn.execute(
            "UPDATE playlists SET name = ?, updated_at = ? WHERE id = ?",
            (clean, time.time(), playlist_id),
        )
        row = conn.execute("SELECT * FROM playlists WHERE id = ?", (playlist_id,)).fetchone()
        return dict(row) if row else None


def delete_playlist(playlist_id: str) -> bool:
    if playlist_id == "default":
        return False
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
        return cur.rowcount > 0


def list_tracks(playlist_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if playlist_id and playlist_id != "all":
            rows = conn.execute(
                """
                SELECT t.*, pt.position AS playlist_position
                FROM tracks t
                INNER JOIN playlist_tracks pt ON t.id = pt.track_id
                WHERE pt.playlist_id = ?
                ORDER BY pt.position ASC, t.created_at ASC
                """,
                (playlist_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT t.*, 0 AS playlist_position FROM tracks t ORDER BY t.created_at DESC"
            ).fetchall()

        track_ids = [r["id"] for r in rows]
        pl_map: Dict[str, List[str]] = {tid: [] for tid in track_ids}
        if track_ids:
            placeholders = ",".join("?" for _ in track_ids)
            pt_rows = conn.execute(
                f"SELECT track_id, playlist_id FROM playlist_tracks WHERE track_id IN ({placeholders})",
                track_ids,
            ).fetchall()
            for pt in pt_rows:
                pl_map[pt["track_id"]].append(pt["playlist_id"])

        result = []
        for r in rows:
            item = _row_to_track(r)
            item["playlist_ids"] = pl_map.get(item["id"], [])
            result.append(item)
        return result


def get_track(track_id: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
        if not row:
            return None
        item = _row_to_track(row)
        pt_rows = conn.execute(
            "SELECT playlist_id FROM playlist_tracks WHERE track_id = ?", (track_id,)
        ).fetchall()
        item["playlist_ids"] = [r["playlist_id"] for r in pt_rows]
        return item


def upsert_track(data: Dict[str, Any], playlist_id: Optional[str] = None) -> Dict[str, Any]:
    now = time.time()
    tid = data.get("id") or f"trk-{uuid.uuid4().hex[:12]}"
    with get_conn() as conn:
        existing = conn.execute("SELECT * FROM tracks WHERE id = ?", (tid,)).fetchone()
        if not existing and data.get("file_path"):
            existing = conn.execute(
                "SELECT * FROM tracks WHERE file_path = ?", (data["file_path"],)
            ).fetchone()
            if existing:
                tid = existing["id"]

        merged = _row_to_track(existing) if existing else {}
        merged.update({k: v for k, v in data.items() if v is not None})
        merged["id"] = tid

        tags_json = json.dumps(merged.get("tags") or [], ensure_ascii=False)
        wf_json = json.dumps(merged.get("waveform_ui") or [], ensure_ascii=False)
        cues_json = json.dumps(merged.get("cues") or [], ensure_ascii=False)
        phrases_json = json.dumps(merged.get("phrases") or [], ensure_ascii=False)
        drop_profile_json = json.dumps(merged.get("drop_profile") or {}, ensure_ascii=False)
        mix_profile_json = json.dumps(merged.get("mix_profile") or {}, ensure_ascii=False)

        conn.execute(
            """
            INSERT INTO tracks (
                id, title, artist, album, genre, label, year, comment, rating, energy,
                color_id, tags_json, file_path, file_name, file_size, file_mtime,
                codec, sample_rate, sample_depth, bitrate, duration, bpm, first_beat_ms,
                musical_key, camelot, artwork_file, source_url, match_status, match_score,
                analyzed, waveform_ui_json, cues_json, phrases_json,
                edm_style, drop_profile_json, mix_profile_json,
                original_file_path, original_bpm, original_camelot, original_musical_key,
                transpose_semitones, transpose_mode,
                created_at, updated_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?,
                ?, ?
            )
            ON CONFLICT(id) DO UPDATE SET
                title=excluded.title,
                artist=excluded.artist,
                album=excluded.album,
                genre=excluded.genre,
                label=excluded.label,
                year=excluded.year,
                comment=excluded.comment,
                rating=excluded.rating,
                energy=excluded.energy,
                color_id=excluded.color_id,
                tags_json=excluded.tags_json,
                file_path=excluded.file_path,
                file_name=excluded.file_name,
                file_size=excluded.file_size,
                file_mtime=excluded.file_mtime,
                codec=excluded.codec,
                sample_rate=excluded.sample_rate,
                sample_depth=excluded.sample_depth,
                bitrate=excluded.bitrate,
                duration=excluded.duration,
                bpm=excluded.bpm,
                first_beat_ms=excluded.first_beat_ms,
                musical_key=excluded.musical_key,
                camelot=excluded.camelot,
                artwork_file=excluded.artwork_file,
                source_url=excluded.source_url,
                match_status=excluded.match_status,
                match_score=excluded.match_score,
                analyzed=excluded.analyzed,
                waveform_ui_json=excluded.waveform_ui_json,
                cues_json=excluded.cues_json,
                phrases_json=excluded.phrases_json,
                edm_style=excluded.edm_style,
                drop_profile_json=excluded.drop_profile_json,
                mix_profile_json=excluded.mix_profile_json,
                original_file_path=excluded.original_file_path,
                original_bpm=excluded.original_bpm,
                original_camelot=excluded.original_camelot,
                original_musical_key=excluded.original_musical_key,
                transpose_semitones=excluded.transpose_semitones,
                transpose_mode=excluded.transpose_mode,
                updated_at=excluded.updated_at
            """,
            (
                tid,
                str(merged.get("title") or ""),
                str(merged.get("artist") or ""),
                str(merged.get("album") or ""),
                str(merged.get("genre") or ""),
                str(merged.get("label") or ""),
                int(merged.get("year") or 0),
                str(merged.get("comment") or ""),
                max(0, min(5, int(merged.get("rating") or 0))),
                max(0, min(5, int(merged.get("energy") or 0))),
                max(0, min(8, int(merged.get("color_id") or 0))),
                tags_json,
                str(merged.get("file_path") or ""),
                str(merged.get("file_name") or ""),
                int(merged.get("file_size") or 0),
                float(merged.get("file_mtime") or 0),
                str(merged.get("codec") or ""),
                int(merged.get("sample_rate") or 44100),
                int(merged.get("sample_depth") or 16),
                int(merged.get("bitrate") or 320),
                float(merged.get("duration") or 0),
                float(merged.get("bpm") or 0),
                int(merged.get("first_beat_ms") or 0),
                str(merged.get("musical_key") or ""),
                str(merged.get("camelot") or ""),
                str(merged.get("artwork_file") or ""),
                str(merged.get("source_url") or ""),
                str(merged.get("match_status") or ("matched" if merged.get("file_path") else "unmatched")),
                float(merged.get("match_score") or 0),
                1 if merged.get("analyzed") else 0,
                wf_json,
                cues_json,
                phrases_json,
                str(merged.get("edm_style") or ""),
                drop_profile_json,
                mix_profile_json,
                str(merged.get("original_file_path") or ""),
                float(merged.get("original_bpm") or 0),
                str(merged.get("original_camelot") or ""),
                str(merged.get("original_musical_key") or ""),
                max(-6, min(6, int(merged.get("transpose_semitones") or 0))),
                str(merged.get("transpose_mode") or "preserve_tempo"),
                float(merged.get("created_at") or now),
                now,
            ),
        )

        if playlist_id and playlist_id != "all":
            # Ensure playlist exists
            if not conn.execute("SELECT id FROM playlists WHERE id = ?", (playlist_id,)).fetchone():
                conn.execute(
                    "INSERT INTO playlists (id, name, sort_order, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                    (playlist_id, playlist_id, 99, now, now),
                )
            already = conn.execute(
                "SELECT 1 FROM playlist_tracks WHERE playlist_id = ? AND track_id = ?",
                (playlist_id, tid),
            ).fetchone()
            if not already:
                max_pos = conn.execute(
                    "SELECT COALESCE(MAX(position), -1) FROM playlist_tracks WHERE playlist_id = ?",
                    (playlist_id,),
                ).fetchone()[0]
                conn.execute(
                    "INSERT INTO playlist_tracks (playlist_id, track_id, position) VALUES (?, ?, ?)",
                    (playlist_id, tid, int(max_pos) + 1),
                )

    return get_track(tid) or merged


def add_tracks_to_playlist(playlist_id: str, track_ids: List[str]) -> None:
    if not playlist_id or playlist_id == "all":
        return
    with get_conn() as conn:
        max_pos = conn.execute(
            "SELECT COALESCE(MAX(position), -1) FROM playlist_tracks WHERE playlist_id = ?",
            (playlist_id,),
        ).fetchone()[0]
        pos = int(max_pos) + 1
        for tid in track_ids:
            exists = conn.execute(
                "SELECT 1 FROM playlist_tracks WHERE playlist_id = ? AND track_id = ?",
                (playlist_id, tid),
            ).fetchone()
            if not exists:
                conn.execute(
                    "INSERT INTO playlist_tracks (playlist_id, track_id, position) VALUES (?, ?, ?)",
                    (playlist_id, tid, pos),
                )
                pos += 1


def remove_track_from_playlist(playlist_id: str, track_id: str) -> None:
    with get_conn() as conn:
        if playlist_id == "all":
            conn.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
        else:
            conn.execute(
                "DELETE FROM playlist_tracks WHERE playlist_id = ? AND track_id = ?",
                (playlist_id, track_id),
            )
            _compact_playlist_positions(conn, playlist_id)


def reorder_playlist(playlist_id: str, ordered_track_ids: List[str]) -> None:
    if not playlist_id or playlist_id == "all":
        return
    with get_conn() as conn:
        seen = set()
        pos = 0
        for tid in ordered_track_ids:
            if tid in seen:
                continue
            seen.add(tid)
            conn.execute(
                "INSERT OR REPLACE INTO playlist_tracks (playlist_id, track_id, position) VALUES (?, ?, ?)",
                (playlist_id, tid, pos),
            )
            pos += 1


def _compact_playlist_positions(conn: sqlite3.Connection, playlist_id: str) -> None:
    rows = conn.execute(
        "SELECT track_id FROM playlist_tracks WHERE playlist_id = ? ORDER BY position ASC",
        (playlist_id,),
    ).fetchall()
    for idx, r in enumerate(rows):
        conn.execute(
            "UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND track_id = ?",
            (idx, playlist_id, r["track_id"]),
        )


def delete_track(track_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
        return cur.rowcount > 0


def get_setting(key: str, default: Any = None) -> Any:
    with get_conn() as conn:
        row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value_json"])
        except Exception:
            return default


def set_setting(key: str, value: Any) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value_json) VALUES (?, ?)",
            (key, json.dumps(value, ensure_ascii=False)),
        )
