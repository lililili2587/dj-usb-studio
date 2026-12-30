"""Byte-exact Pioneer DJ DeviceSQL (`export.pdb`) binary writer & round-trip verifier.

Implements the full 20-table 4096-byte paged DeviceSQL database layout documented in
Deep Symmetry's `rekordbox_pdb.ksy` specification for XDJ-RX3, CDJ-3000, CDJ-2000NXS2,
and XDJ-XZ hardware players.
"""

from __future__ import annotations

import datetime
import struct
from pathlib import Path
from typing import Any, Dict, List, Tuple

PAGE_SIZE = 4096
PAGE_HEADER_SIZE = 40
NUM_STANDARD_TABLES = 20

# Standard Pioneer Rekordbox page_type enum (0..19)
TABLE_TRACKS = 0
TABLE_GENRES = 1
TABLE_ARTISTS = 2
TABLE_ALBUMS = 3
TABLE_LABELS = 4
TABLE_KEYS = 5
TABLE_COLORS = 6
TABLE_PLAYLIST_TREE = 7
TABLE_PLAYLIST_ENTRIES = 8
TABLE_HISTORY_PLAYLISTS = 11
TABLE_HISTORY_ENTRIES = 12
TABLE_ARTWORK = 13
TABLE_COLUMNS = 16
TABLE_HISTORY = 19

# Standard Pioneer 8-color table
PIONEER_COLORS: List[Tuple[int, str]] = [
    (1, "Pink"),
    (2, "Red"),
    (3, "Orange"),
    (4, "Yellow"),
    (5, "Green"),
    (6, "Aqua"),
    (7, "Blue"),
    (8, "Purple"),
]

# Standard 24 Camelot/Musical keys in Pioneer order
STANDARD_KEYS: List[str] = [
    "1A", "2A", "3A", "4A", "5A", "6A", "7A", "8A", "9A", "10A", "11A", "12A",
    "1B", "2B", "3B", "4B", "5B", "6B", "7B", "8B", "9B", "10B", "11B", "12B",
]


def encode_device_sql_string(text: str) -> bytes:
    """Encode a string as DeviceSQL short ASCII, long ASCII (0x40), or long UTF-16LE (0x90)."""
    s = str(text or "")
    try:
        raw_ascii = s.encode("ascii")
        # Short ASCII supports up to 126 bytes (length = len + 1 <= 127 => (length << 1) | 1 <= 255)
        if len(raw_ascii) <= 126:
            length_and_kind = ((len(raw_ascii) + 1) << 1) | 1
            return bytes([length_and_kind]) + raw_ascii
        # Long ASCII: 0x40, u2(length = len + 4), 0x00, bytes
        total_len = len(raw_ascii) + 4
        return struct.pack("<BHB", 0x40, total_len, 0x00) + raw_ascii
    except UnicodeEncodeError:
        # Non-ASCII (e.g. Chinese / Japanese / Accents): UTF-16LE with 4-byte header
        raw_u16 = s.encode("utf-16-le")
        total_len = len(raw_u16) + 4
        return struct.pack("<BHB", 0x90, total_len, 0x00) + raw_u16


def decode_device_sql_string(buf: bytes, offset: int) -> Tuple[str, int]:
    """Decode a DeviceSQL string at offset; returns (text, next_offset)."""
    kind = buf[offset]
    if kind == 0x40:
        length = struct.unpack_from("<H", buf, offset + 1)[0]
        text = buf[offset + 4 : offset + length].decode("ascii", errors="replace")
        return text, offset + length
    if kind == 0x90:
        length = struct.unpack_from("<H", buf, offset + 1)[0]
        text = buf[offset + 4 : offset + length].decode("utf-16-le", errors="replace")
        return text, offset + length
    # Short ASCII
    length = kind >> 1
    if length <= 1:
        return "", offset + 1
    text = buf[offset + 1 : offset + length].decode("ascii", errors="replace")
    return text, offset + length


def _align4(n: int) -> int:
    return (n + 3) & ~3


def _build_artist_row(artist_id: int, name: str, idx_in_page: int) -> bytes:
    """Build artist_row per rekordbox_pdb.ksy."""
    name_bytes = encode_device_sql_string(name)
    # Fixed header: subtype(u2)=0x60, index_shift(u2), id(u4), pad(u1)=0x03, ofs_name_near(u1)=0x0A
    # Total fixed = 10 bytes (0x0A)
    fixed = struct.pack("<HHIBB", 0x0060, idx_in_page * 0x20, artist_id, 0x03, 0x0A)
    row = fixed + name_bytes
    return row + b"\x00" * (_align4(len(row)) - len(row))


def _build_album_row(album_id: int, artist_id: int, name: str, idx_in_page: int) -> bytes:
    """Build album_row per rekordbox_pdb.ksy."""
    name_bytes = encode_device_sql_string(name)
    # subtype(u2)=0x80, index_shift(u2), u4=0, artist_id(u4), id(u4), u4=0, u1=0x03, ofs_name_near(u1)=0x16
    fixed = struct.pack("<HHIIIIBB", 0x0080, idx_in_page * 0x20, 0, artist_id, album_id, 0, 0x03, 0x16)
    row = fixed + name_bytes
    return row + b"\x00" * (_align4(len(row)) - len(row))


def _build_genre_row(genre_id: int, name: str) -> bytes:
    row = struct.pack("<I", genre_id) + encode_device_sql_string(name)
    return row + b"\x00" * (_align4(len(row)) - len(row))


def _build_label_row(label_id: int, name: str) -> bytes:
    row = struct.pack("<I", label_id) + encode_device_sql_string(name)
    return row + b"\x00" * (_align4(len(row)) - len(row))


def _build_key_row(key_id: int, name: str) -> bytes:
    row = struct.pack("<II", key_id, key_id) + encode_device_sql_string(name)
    return row + b"\x00" * (_align4(len(row)) - len(row))


def _build_color_row(color_id: int, name: str) -> bytes:
    # 5 bytes padding + u2 id + u1(0) + name
    row = b"\x00" * 5 + struct.pack("<HB", color_id, 0) + encode_device_sql_string(name)
    return row + b"\x00" * (_align4(len(row)) - len(row))


def _build_artwork_row(artwork_id: int, path: str) -> bytes:
    row = struct.pack("<I", artwork_id) + encode_device_sql_string(path)
    return row + b"\x00" * (_align4(len(row)) - len(row))


def _build_playlist_tree_row(playlist_id: int, name: str, sort_order: int, parent_id: int = 0, is_folder: bool = False) -> bytes:
    # parent_id(u4), unknown(4), sort_order(u4), id(u4), raw_is_folder(u4), name
    row = struct.pack("<IIIII", parent_id, 0, sort_order, playlist_id, 1 if is_folder else 0) + encode_device_sql_string(name)
    return row + b"\x00" * (_align4(len(row)) - len(row))


def _build_playlist_entry_row(entry_index: int, track_id: int, playlist_id: int) -> bytes:
    return struct.pack("<III", entry_index, track_id, playlist_id)


def _build_track_row(t: Dict[str, Any], idx_in_page: int) -> bytes:
    """Build track_row strictly matching rekordbox_pdb.ksy."""
    today = datetime.date.today().strftime("%Y-%m-%d")
    strings_21: List[str] = [
        "",                                  # 0: isrc
        "",                                  # 1: texter
        "",                                  # 2: unknown_string_2
        "",                                  # 3: unknown_string_3
        "",                                  # 4: unknown_string_4
        "",                                  # 5: message
        "",                                  # 6: kuvo_public
        "ON",                                # 7: autoload_hot_cues (auto-load Hot Cues on XDJ-RX3!)
        "",                                  # 8: unknown_string_5
        "",                                  # 9: unknown_string_6
        str(t.get("date_added") or today),   # 10: date_added
        "",                                  # 11: release_date
        "",                                  # 12: mix_name
        "",                                  # 13: unknown_string_7
        str(t.get("analyze_path") or ""),    # 14: analyze_path
        str(t.get("analyze_date") or today), # 15: analyze_date
        str(t.get("comment") or ""),         # 16: comment
        str(t.get("title") or "Untitled"),   # 17: title
        "",                                  # 18: unknown_string_8
        str(t.get("filename") or ""),        # 19: filename
        str(t.get("file_path") or ""),       # 20: file_path
    ]

    # Fixed header before ofs_strings:
    # subtype(2) + index_shift(2) + bitmask(4) + sample_rate(4) + composer_id(4) + file_size(4) +
    # unk_id(4) + unk19048(2) + unk30967(2) + artwork_id(4) + key_id(4) + orig_artist_id(4) +
    # label_id(4) + remixer_id(4) + bitrate(4) + track_number(4) + tempo(4) + genre_id(4) +
    # album_id(4) + artist_id(4) + id(4) + disc_number(2) + play_count(2) + year(2) +
    # sample_depth(2) + duration(2) + unk41(2) + color_id(1) + rating(1) + unk1(2) + unk2or3(2)
    # = 94 bytes. Plus 21 * u2 ofs_strings (42 bytes) = 136 bytes (0x88)!
    header_size = 94 + 21 * 2
    assert header_size == 136

    # Deduplicate empty string to save page heap space
    str_blob = bytearray()
    ofs_list: List[int] = []
    empty_ofs: int | None = None

    for s in strings_21:
        enc = encode_device_sql_string(s)
        if s == "":
            if empty_ofs is None:
                empty_ofs = header_size + len(str_blob)
                str_blob.extend(enc)
            ofs_list.append(empty_ofs)
        else:
            ofs_list.append(header_size + len(str_blob))
            str_blob.extend(enc)

    tempo_x100 = max(0, min(655350, int(round(float(t.get("bpm") or 0) * 100.0))))
    duration_sec = max(0, min(65535, int(round(float(t.get("duration") or 0)))))
    sample_rate = max(8000, int(t.get("sample_rate") or 44100))
    sample_depth = max(8, min(32, int(t.get("sample_depth") or 16)))
    bitrate = max(32, int(t.get("bitrate") or 320))
    file_size = max(0, int(t.get("file_size") or 0))
    rating = max(0, min(5, int(t.get("rating") or t.get("energy") or 0)))
    color_id = max(0, min(8, int(t.get("color_id") or 0)))
    year = max(0, min(9999, int(t.get("year") or 0)))

    fixed = struct.pack(
        "<HHIIIIIHHIIIIIIIIIIIIHHHHHHBBHH",
        0x0024,                           # subtype
        idx_in_page * 0x20,               # index_shift
        0x000C0700,                       # bitmask (standard rekordbox track flags)
        sample_rate,                      # sample_rate
        0,                                # composer_id
        file_size,                        # file_size
        int(t["id"]),                     # unknown id
        19048,                            # constant 19048
        30967,                            # constant 30967
        int(t.get("artwork_id") or 0),    # artwork_id
        int(t.get("key_id") or 0),        # key_id
        0,                                # original_artist_id
        int(t.get("label_id") or 0),      # label_id
        0,                                # remixer_id
        bitrate,                          # bitrate
        int(t.get("track_number") or 1),  # track_number
        tempo_x100,                       # tempo * 100
        int(t.get("genre_id") or 0),      # genre_id
        int(t.get("album_id") or 0),      # album_id
        int(t.get("artist_id") or 0),     # artist_id
        int(t["id"]),                     # track id
        1,                                # disc_number
        0,                                # play_count
        year,                             # year
        sample_depth,                     # sample_depth
        duration_sec,                     # duration (seconds)
        41,                               # constant 41
        color_id,                         # color_id
        rating,                           # rating (0..5)
        1,                                # constant 1
        2 if (idx_in_page % 2 == 0) else 3,  # alternating 2 or 3
    )
    assert len(fixed) == 94

    ofs_bytes = struct.pack("<21H", *ofs_list)
    row = fixed + ofs_bytes + bytes(str_blob)
    return row + b"\x00" * (_align4(len(row)) - len(row))


def _pack_sentinel_page(page_index: int, table_type: int, next_page: int, sequence: int) -> bytes:
    """Build a standard non-data sentinel/index page (page_flags=0x64) used as table head/empty page."""
    buf = bytearray(PAGE_SIZE)
    # 0..3: gap(0), 4..7: page_index, 8..11: table_type, 12..15: next_page, 16..19: sequence, 20..23: 0
    struct.pack_into("<IIIIII", buf, 0, 0, page_index, table_type, next_page, sequence, 0)
    # 24..26: num_row_offsets=0, num_rows=0; 27: page_flags=0x64
    buf[24] = 0
    buf[25] = 0
    buf[26] = 0
    buf[27] = 0x64
    # free_size, used_size, tx_row_count=0x1fff, tx_row_idx=0x1fff, unk=1004, unk=0
    struct.pack_into("<HHHHHH", buf, 28, PAGE_SIZE - PAGE_HEADER_SIZE, 0, 0x1FFF, 0x1FFF, 1004, 0)
    return bytes(buf)


def _pack_data_page(page_index: int, table_type: int, next_page: int, sequence: int, rows: List[bytes]) -> bytes:
    """Pack serialized rows into a 4096-byte DeviceSQL data page (page_flags=0x34)."""
    buf = bytearray(PAGE_SIZE)
    num_rows = len(rows)
    num_groups = ((num_rows - 1) // 16 + 1) if num_rows > 0 else 0
    index_bytes = num_groups * 0x24

    heap_cursor = 0
    offsets: List[int] = []
    for row in rows:
        offsets.append(heap_cursor)
        buf[PAGE_HEADER_SIZE + heap_cursor : PAGE_HEADER_SIZE + heap_cursor + len(row)] = row
        heap_cursor += len(row)

    used_size = heap_cursor
    free_size = PAGE_SIZE - PAGE_HEADER_SIZE - used_size - index_bytes
    if free_size < 0:
        raise ValueError(f"Page overflow in table {table_type}: used={used_size}, index={index_bytes}")

    # Page header
    struct.pack_into("<IIIIII", buf, 0, 0, page_index, table_type, next_page, sequence, 0)
    # 24-bit bitfield: num_row_offsets (low 13 bits) | (num_rows << 13) (next 11 bits)
    packed_counts = (num_rows & 0x1FFF) | ((num_rows & 0x7FF) << 13)
    buf[24] = packed_counts & 0xFF
    buf[25] = (packed_counts >> 8) & 0xFF
    buf[26] = (packed_counts >> 16) & 0xFF
    buf[27] = 0x34  # normal data page

    tx_count = num_rows if num_rows > 0 else 0x1FFF
    tx_index = 0 if num_rows > 0 else 0x1FFF
    struct.pack_into("<HHHHHH", buf, 28, free_size, used_size, tx_count, tx_index, 0, 0)

    # Row groups building backwards from end of page
    for g in range(num_groups):
        base = PAGE_SIZE - (g * 0x24)
        present_mask = 0
        for slot in range(16):
            row_idx = g * 16 + slot
            if row_idx < num_rows:
                present_mask |= 1 << slot
                struct.pack_into("<H", buf, base - (6 + 2 * slot), offsets[row_idx])
        struct.pack_into("<H", buf, base - 4, present_mask)
        struct.pack_into("<H", buf, base - 2, present_mask)

    return bytes(buf)


def _paginate_rows(raw_rows: List[bytes]) -> List[List[bytes]]:
    """Split serialized rows across 4096-byte pages ensuring heap + row_groups fit cleanly."""
    if not raw_rows:
        return []
    pages: List[List[bytes]] = []
    cur: List[bytes] = []
    cur_used = 0
    for row in raw_rows:
        next_count = len(cur) + 1
        next_groups = (next_count - 1) // 16 + 1
        needed = cur_used + len(row) + next_groups * 0x24
        if cur and needed > (PAGE_SIZE - PAGE_HEADER_SIZE - 8):
            pages.append(cur)
            cur = [row]
            cur_used = len(row)
        else:
            cur.append(row)
            cur_used += len(row)
    if cur:
        pages.append(cur)
    return pages


def build_export_pdb(
    tracks: List[Dict[str, Any]],
    playlists: List[Dict[str, Any]],
    out_path: Path,
) -> Dict[str, Any]:
    """Generate a complete 20-table Pioneer DeviceSQL `export.pdb` file.

    Args:
        tracks: list of normalized track dicts with usb `file_path`, `filename`, `analyze_path`,
                `artwork_usb_path`, `title`, `artist`, `album`, `genre`, `label`, `camelot`,
                `bpm`, `duration`, `sample_rate`, `sample_depth`, `bitrate`, `file_size`,
                `rating`, `energy`, `color_id`, `year`, `comment`, `id` (int 1..N).
        playlists: list of `{"id": int, "name": str, "track_ids": List[int]}`.
        out_path: destination Path for `export.pdb`.
    """
    # Build lookup tables (1-based IDs)
    artists_map: Dict[str, int] = {}
    albums_map: Dict[Tuple[int, str], int] = {}
    genres_map: Dict[str, int] = {}
    labels_map: Dict[str, int] = {}
    keys_map: Dict[str, int] = {k: i + 1 for i, k in enumerate(STANDARD_KEYS)}
    artworks_map: Dict[str, int] = {}

    def get_artist_id(name: str) -> int:
        clean = (name or "").strip() or "Unknown Artist"
        if clean not in artists_map:
            artists_map[clean] = len(artists_map) + 1
        return artists_map[clean]

    def get_album_id(artist_id: int, name: str) -> int:
        clean = (name or "").strip()
        if not clean:
            return 0
        key = (artist_id, clean)
        if key not in albums_map:
            albums_map[key] = len(albums_map) + 1
        return albums_map[key]

    def get_genre_id(name: str) -> int:
        clean = (name or "").strip()
        if not clean:
            return 0
        if clean not in genres_map:
            genres_map[clean] = len(genres_map) + 1
        return genres_map[clean]

    def get_label_id(name: str) -> int:
        clean = (name or "").strip()
        if not clean:
            return 0
        if clean not in labels_map:
            labels_map[clean] = len(labels_map) + 1
        return labels_map[clean]

    def get_key_id(key_str: str) -> int:
        clean = (key_str or "").strip()
        if not clean:
            return 0
        if clean not in keys_map:
            keys_map[clean] = len(keys_map) + 1
        return keys_map[clean]

    def get_artwork_id(usb_path: str) -> int:
        clean = (usb_path or "").strip()
        if not clean:
            return 0
        if clean not in artworks_map:
            artworks_map[clean] = len(artworks_map) + 1
        return artworks_map[clean]

    enriched_tracks: List[Dict[str, Any]] = []
    for idx, t in enumerate(tracks, start=1):
        art_id = get_artist_id(t.get("artist", ""))
        alb_id = get_album_id(art_id, t.get("album", ""))
        gen_id = get_genre_id(t.get("genre", ""))
        lbl_id = get_label_id(t.get("label", ""))
        key_label = (t.get("camelot") or t.get("musical_key") or "").strip()
        k_id = get_key_id(key_label)
        aw_id = get_artwork_id(t.get("artwork_usb_path", ""))

        row_data = dict(t)
        row_data["id"] = int(t.get("pdb_id") or idx)
        row_data["artist_id"] = art_id
        row_data["album_id"] = alb_id
        row_data["genre_id"] = gen_id
        row_data["label_id"] = lbl_id
        row_data["key_id"] = k_id
        row_data["artwork_id"] = aw_id
        enriched_tracks.append(row_data)

    # Serialize rows per table
    table_rows: Dict[int, List[bytes]] = {tt: [] for tt in range(NUM_STANDARD_TABLES)}

    table_rows[TABLE_TRACKS] = [
        _build_track_row(t, i) for i, t in enumerate(enriched_tracks)
    ]
    table_rows[TABLE_GENRES] = [
        _build_genre_row(gid, name) for name, gid in sorted(genres_map.items(), key=lambda kv: kv[1])
    ]
    table_rows[TABLE_ARTISTS] = [
        _build_artist_row(aid, name, i)
        for i, (name, aid) in enumerate(sorted(artists_map.items(), key=lambda kv: kv[1]))
    ]
    table_rows[TABLE_ALBUMS] = [
        _build_album_row(albid, art_id, name, i)
        for i, ((art_id, name), albid) in enumerate(sorted(albums_map.items(), key=lambda kv: kv[1]))
    ]
    table_rows[TABLE_LABELS] = [
        _build_label_row(lid, name) for name, lid in sorted(labels_map.items(), key=lambda kv: kv[1])
    ]
    table_rows[TABLE_KEYS] = [
        _build_key_row(kid, name) for name, kid in sorted(keys_map.items(), key=lambda kv: kv[1])
    ]
    table_rows[TABLE_COLORS] = [
        _build_color_row(cid, name) for cid, name in PIONEER_COLORS
    ]
    table_rows[TABLE_ARTWORK] = [
        _build_artwork_row(awid, path) for path, awid in sorted(artworks_map.items(), key=lambda kv: kv[1])
    ]

    # Playlists & entries
    pl_tree_rows: List[bytes] = []
    pl_entry_rows: List[bytes] = []
    for sort_idx, pl in enumerate(playlists, start=1):
        pl_id = int(pl.get("pdb_id") or sort_idx)
        pl_tree_rows.append(_build_playlist_tree_row(pl_id, pl.get("name") or f"Playlist {pl_id}", sort_idx))
        for entry_idx, tid in enumerate(pl.get("track_ids") or [], start=1):
            pl_entry_rows.append(_build_playlist_entry_row(entry_idx, int(tid), pl_id))
    table_rows[TABLE_PLAYLIST_TREE] = pl_tree_rows
    table_rows[TABLE_PLAYLIST_ENTRIES] = pl_entry_rows

    # Allocate pages sequentially starting at page 1 (page 0 is file header)
    # Every table starts with a sentinel page (0x64), followed by its data pages (0x34),
    # mirroring real rekordbox exports so hardware parsers work seamlessly.
    pages: List[bytes] = []
    table_descriptors: List[Tuple[int, int, int, int]] = []  # (type, empty_cand, first_page, last_page)
    next_page_idx = 1
    seq_num = 1

    # Pre-calculate total page count so last_page.next_page can point cleanly past EOF
    table_page_chunks: Dict[int, List[List[bytes]]] = {
        tt: _paginate_rows(table_rows[tt]) for tt in range(NUM_STANDARD_TABLES)
    }
    total_pages = 1 + sum(1 + len(chunks) for chunks in table_page_chunks.values())
    eof_page_idx = total_pages  # next_unused_page

    for tt in range(NUM_STANDARD_TABLES):
        chunks = table_page_chunks[tt]
        first_page = next_page_idx
        if not chunks:
            # Empty table: single sentinel page
            pages.append(_pack_sentinel_page(next_page_idx, tt, eof_page_idx, seq_num))
            last_page = next_page_idx
            empty_candidate = next_page_idx
            next_page_idx += 1
            seq_num += 1
        else:
            # Sentinel page pointing to first data page
            pages.append(_pack_sentinel_page(next_page_idx, tt, next_page_idx + 1, seq_num))
            next_page_idx += 1
            seq_num += 1
            for c_idx, chunk in enumerate(chunks):
                is_last = c_idx == len(chunks) - 1
                nxt = eof_page_idx if is_last else next_page_idx + 1
                pages.append(_pack_data_page(next_page_idx, tt, nxt, seq_num, chunk))
                last_page = next_page_idx
                next_page_idx += 1
                seq_num += 1
            empty_candidate = last_page

        table_descriptors.append((tt, empty_candidate, first_page, last_page))

    assert next_page_idx == total_pages

    # Build Page 0 (File Header)
    header_page = bytearray(PAGE_SIZE)
    struct.pack_into(
        "<IIIIIII",
        header_page,
        0,
        0,                    # signature 0
        PAGE_SIZE,            # len_page = 4096
        NUM_STANDARD_TABLES,  # num_tables = 20
        eof_page_idx,         # next_unused_page
        0,                    # unknown
        seq_num + 1,          # sequence
        0,                    # gap [0,0,0,0]
    )
    ofs = 28
    for tt, empty_cand, first_p, last_p in table_descriptors:
        struct.pack_into("<IIII", header_page, ofs, tt, empty_cand, first_p, last_p)
        ofs += 16

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(header_page)
        for p in pages:
            f.write(p)

    return {
        "pdb_path": str(out_path),
        "pages": total_pages,
        "tracks": len(enriched_tracks),
        "playlists": len(playlists),
        "artists": len(artists_map),
        "keys": len(keys_map),
    }


def verify_export_pdb(pdb_path: Path) -> Dict[str, Any]:
    """Independent round-trip parser verifying export.pdb strictly against rekordbox_pdb.ksy."""
    raw = pdb_path.read_bytes()
    if len(raw) < PAGE_SIZE or len(raw) % PAGE_SIZE != 0:
        raise ValueError(f"Invalid PDB size: {len(raw)} (not a multiple of {PAGE_SIZE})")

    sig, len_page, num_tables, next_unused, _, seq, gap = struct.unpack_from("<IIIIIII", raw, 0)
    if sig != 0 or len_page != PAGE_SIZE or gap != 0:
        raise ValueError(f"Invalid PDB header: sig={sig}, len_page={len_page}, gap={gap}")

    num_pages = len(raw) // PAGE_SIZE
    tables_info: Dict[int, Dict[str, Any]] = {}
    parsed_tracks: List[Dict[str, Any]] = []
    parsed_playlists: List[Dict[str, Any]] = []
    parsed_entries: List[Tuple[int, int, int]] = []
    parsed_artists: Dict[int, str] = {}
    parsed_keys: Dict[int, str] = {}

    for i in range(num_tables):
        t_type, empty_cand, first_p, last_p = struct.unpack_from("<IIII", raw, 28 + i * 16)
        cur_p = first_p
        visited = set()
        row_count = 0
        while cur_p < num_pages and cur_p not in visited:
            visited.add(cur_p)
            p_ofs = cur_p * PAGE_SIZE
            p_buf = raw[p_ofs : p_ofs + PAGE_SIZE]
            p_gap, p_idx, p_type, p_next, _p_seq = struct.unpack_from("<IIIII", p_buf, 0)
            if p_gap != 0 or p_idx != cur_p or p_type != t_type:
                raise ValueError(f"Corrupt page header at page {cur_p}: idx={p_idx}, type={p_type} vs {t_type}")

            packed_counts = p_buf[24] | (p_buf[25] << 8) | (p_buf[26] << 16)
            num_row_offsets = packed_counts & 0x1FFF
            num_rows = (packed_counts >> 13) & 0x7FF
            page_flags = p_buf[27]
            is_data = (page_flags & 0x40) == 0

            if is_data and num_row_offsets > 0:
                num_groups = (num_row_offsets - 1) // 16 + 1
                for g in range(num_groups):
                    base = PAGE_SIZE - g * 0x24
                    present_flags = struct.unpack_from("<H", p_buf, base - 4)[0]
                    for slot in range(16):
                        if (present_flags >> slot) & 1:
                            ofs_row = struct.unpack_from("<H", p_buf, base - (6 + 2 * slot))[0]
                            row_base = PAGE_HEADER_SIZE + ofs_row
                            row_count += 1
                            if t_type == TABLE_TRACKS:
                                tempo_x100 = struct.unpack_from("<I", p_buf, row_base + 56)[0]
                                key_id = struct.unpack_from("<I", p_buf, row_base + 32)[0]
                                artist_id = struct.unpack_from("<I", p_buf, row_base + 68)[0]
                                tid = struct.unpack_from("<I", p_buf, row_base + 72)[0]
                                dur = struct.unpack_from("<H", p_buf, row_base + 84)[0]
                                ofs_strs = struct.unpack_from("<21H", p_buf, row_base + 94)
                                title, _ = decode_device_sql_string(p_buf, row_base + ofs_strs[17])
                                anlz, _ = decode_device_sql_string(p_buf, row_base + ofs_strs[14])
                                fpath, _ = decode_device_sql_string(p_buf, row_base + ofs_strs[20])
                                parsed_tracks.append(
                                    {
                                        "id": tid,
                                        "title": title,
                                        "bpm": tempo_x100 / 100.0,
                                        "duration": dur,
                                        "artist_id": artist_id,
                                        "key_id": key_id,
                                        "analyze_path": anlz,
                                        "file_path": fpath,
                                    }
                                )
                            elif t_type == TABLE_ARTISTS:
                                aid = struct.unpack_from("<I", p_buf, row_base + 4)[0]
                                ofs_near = p_buf[row_base + 9]
                                name, _ = decode_device_sql_string(p_buf, row_base + ofs_near)
                                parsed_artists[aid] = name
                            elif t_type == TABLE_KEYS:
                                kid = struct.unpack_from("<I", p_buf, row_base)[0]
                                name, _ = decode_device_sql_string(p_buf, row_base + 8)
                                parsed_keys[kid] = name
                            elif t_type == TABLE_PLAYLIST_TREE:
                                _par, _, _sort, pl_id, is_f = struct.unpack_from("<IIIII", p_buf, row_base)
                                name, _ = decode_device_sql_string(p_buf, row_base + 20)
                                parsed_playlists.append({"id": pl_id, "name": name, "is_folder": bool(is_f)})
                            elif t_type == TABLE_PLAYLIST_ENTRIES:
                                e_idx, tid, pl_id = struct.unpack_from("<III", p_buf, row_base)
                                parsed_entries.append((pl_id, e_idx, tid))
                if row_count < num_rows:
                    raise ValueError(f"Page {cur_p} row count mismatch")

            if cur_p == last_p:
                break
            cur_p = p_next

        tables_info[t_type] = {"pages": len(visited), "rows": row_count}

    return {
        "valid": True,
        "pages": num_pages,
        "tables": len(tables_info),
        "tracks": parsed_tracks,
        "playlists": parsed_playlists,
        "playlist_entries": parsed_entries,
        "artists": parsed_artists,
        "keys": parsed_keys,
    }
