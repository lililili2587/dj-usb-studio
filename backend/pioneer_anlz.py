"""Byte-exact Pioneer DJ Rekordbox ANLZ (.DAT, .EXT, .2EX) binary writer & verifier.

Strictly follows Deep Symmetry's `rekordbox_anlz.ksy` specification (Big-Endian) for
Pioneer XDJ-RX3, CDJ-3000, CDJ-2000NXS2, XDJ-XZ, and Pro DJ Link players.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Default Rekordbox Hot Cue RGB palette (A..H)
HOT_CUE_COLORS: List[Tuple[int, int, int, int]] = [
    (0x2A, 0x28, 0xE2, 0x14),  # A: Green
    (0x1E, 0xFF, 0x64, 0x00),  # B: Orange
    (0x01, 0xE6, 0x1E, 0x3C),  # C: Red
    (0x38, 0x20, 0x90, 0xFF),  # D: Blue
    (0x30, 0x14, 0xD2, 0xDC),  # E: Cyan
    (0x12, 0xB4, 0x32, 0xFF),  # F: Purple
    (0x0B, 0xFF, 0x32, 0xAA),  # G: Pink
    (0x22, 0xF5, 0xD0, 0x00),  # H: Yellow
]


def _wrap_pmai(sections: List[bytes]) -> bytes:
    """Wrap big-endian tagged sections with the 28-byte PMAI header."""
    body = b"".join(sections)
    len_header = 28
    len_file = len_header + len(body)
    header = struct.pack(
        ">4sIIIIII",
        b"PMAI",
        len_header,
        len_file,
        0x00000001,
        0x00010000,
        0x00000000,
        0x00000000,
    )
    return header + body


def _make_section(fourcc: bytes, header_extra: bytes, payload: bytes) -> bytes:
    """Build a standard ANLZ tagged section: 4cc + len_header + len_tag + header_extra + payload."""
    assert len(fourcc) == 4
    len_header = 12 + len(header_extra)
    len_tag = len_header + len(payload)
    return struct.pack(">4sII", fourcc, len_header, len_tag) + header_extra + payload


def build_ppth(track_usb_path: str) -> bytes:
    """PPTH: Path tag (UTF-16BE + trailing NUL)."""
    path_str = track_usb_path if track_usb_path.startswith("/") else "/" + track_usb_path
    encoded = path_str.encode("utf-16-be") + b"\x00\x00"
    len_path = len(encoded)
    header_extra = struct.pack(">I", len_path)
    return _make_section(b"PPTH", header_extra, encoded)


def build_pqtz(bpm: float, duration_sec: float, first_beat_ms: int = 0) -> bytes:
    """PQTZ: Beat grid tag containing every beat's bar position (1..4), tempo*100, and time_ms."""
    safe_bpm = float(bpm) if bpm and bpm > 20 else 120.0
    safe_dur = max(1.0, float(duration_sec) if duration_sec else 180.0)
    tempo_x100 = max(2000, min(65535, int(round(safe_bpm * 100.0))))
    beat_ms = 60000.0 / safe_bpm

    start_ms = max(0.0, float(first_beat_ms or 0))
    # Walk back to cover intro beats before first downbeat if start_ms > beat_ms
    beat_phase = 0
    while start_ms >= beat_ms:
        start_ms -= beat_ms
        beat_phase = (beat_phase - 1) % 4

    beats_bytes = bytearray()
    t_ms = start_ms
    max_ms = safe_dur * 1000.0
    beat_idx = beat_phase
    count = 0
    while t_ms <= max_ms and count < 4000:
        beat_num = (beat_idx % 4) + 1
        beats_bytes.extend(struct.pack(">HHI", beat_num, tempo_x100, int(round(t_ms))))
        t_ms += beat_ms
        beat_idx += 1
        count += 1

    header_extra = struct.pack(">III", 0, 0x00080000, count)
    return _make_section(b"PQTZ", header_extra, bytes(beats_bytes))


def build_pwav(preview_mono_400: bytes) -> bytes:
    """PWAV: 400-byte monochrome preview waveform (bits 0..4 height 0..31, bits 5..7 whiteness 0..7)."""
    data = _pad_or_trim(preview_mono_400, 400)
    header_extra = struct.pack(">II", len(data), 0x00010000)
    return _make_section(b"PWAV", header_extra, data)


def build_pwv2(preview_mono_100: bytes) -> bytes:
    """PWV2: 100-byte tiny preview waveform."""
    data = _pad_or_trim(preview_mono_100, 100)
    header_extra = struct.pack(">II", len(data), 0x00010000)
    return _make_section(b"PWV2", header_extra, data)


def build_pwv3(scroll_mono: bytes) -> bytes:
    """PWV3: Monochrome scrolling detail waveform (1 byte per entry, ~150 entries/sec)."""
    header_extra = struct.pack(">III", 1, len(scroll_mono), 0x00960000)
    return _make_section(b"PWV3", header_extra, scroll_mono)


def build_pwv4(color_preview_1200x6: bytes) -> bytes:
    """PWV4: 1200-entry × 6-byte NXS2/RX3 RGB color preview waveform."""
    expected = 1200 * 6
    data = _pad_or_trim(color_preview_1200x6, expected)
    header_extra = struct.pack(">III", 6, 1200, 0)
    return _make_section(b"PWV4", header_extra, data)


def build_pwv5(color_scroll_2b: bytes) -> bytes:
    """PWV5: Color scrolling detail waveform (2 bytes per entry, ~150 entries/sec)."""
    n_entries = len(color_scroll_2b) // 2
    data = color_scroll_2b[: n_entries * 2]
    header_extra = struct.pack(">III", 2, n_entries, 0x00960000)
    return _make_section(b"PWV5", header_extra, data)


def build_pwv6(three_band_preview_1200x3: bytes) -> bytes:
    """PWV6: 1200-entry × 3-byte CDJ-3000 / XDJ-RX3 3-band preview waveform (mid, high, low)."""
    expected = 1200 * 3
    data = _pad_or_trim(three_band_preview_1200x3, expected)
    # Note: per rekordbox_anlz.ksy wave_3band_preview_tag has only len_entry_bytes + len_entries (8 bytes extra)
    header_extra = struct.pack(">II", 3, 1200)
    return _make_section(b"PWV6", header_extra, data)


def build_pwv7(three_band_scroll_3b: bytes) -> bytes:
    """PWV7: CDJ-3000 / XDJ-RX3 3-band scrolling detail waveform (3 bytes per entry: mid, high, low)."""
    n_entries = len(three_band_scroll_3b) // 3
    data = three_band_scroll_3b[: n_entries * 3]
    header_extra = struct.pack(">III", 3, n_entries, 0x00960000)
    return _make_section(b"PWV7", header_extra, data)


def _split_cues(cues: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    mem_cues: List[Dict[str, Any]] = []
    hot_cues: List[Dict[str, Any]] = []
    for c in cues or []:
        slot = int(c.get("hot_cue") or 0)
        if slot > 0:
            hot_cues.append(c)
        else:
            mem_cues.append(c)
    mem_cues.sort(key=lambda x: int(x.get("time_ms") or 0))
    hot_cues.sort(key=lambda x: int(x.get("hot_cue") or 0))
    return mem_cues, hot_cues


def build_pcob(list_type: int, cues: List[Dict[str, Any]]) -> bytes:
    """PCOB: Legacy cue list (list_type=0 memory cues, 1 hot cues). Always emitted in .DAT."""
    # Legacy PCOB only supports hot cues 1..3 (A..C) or memory cues (0)
    filtered = [c for c in cues if list_type == 0 or (1 <= int(c.get("hot_cue") or 0) <= 3)]
    entries = bytearray()
    n = len(filtered)
    for idx, c in enumerate(filtered):
        hot_cue = int(c.get("hot_cue") or 0) if list_type == 1 else 0
        is_loop = str(c.get("type") or "cue") == "loop" and int(c.get("loop_time_ms") or 0) > int(c.get("time_ms") or 0)
        entry_type = 2 if is_loop else 1
        status = 4 if (is_loop and c.get("active_loop")) else 1
        order_first = 0xFFFF if idx == 0 else idx - 1
        order_last = 0xFFFF if idx == n - 1 else idx + 1
        time_ms = max(0, int(c.get("time_ms") or 0))
        loop_ms = max(0, int(c.get("loop_time_ms") or 0)) if is_loop else 0xFFFFFFFF

        # PCPT entry: 56 bytes total (len_header=28, len_entry=56)
        entry = struct.pack(
            ">4sIIIIIHHB3sII16s",
            b"PCPT",
            28,
            56,
            hot_cue,
            status,
            0x00010000,
            order_first,
            order_last,
            entry_type,
            b"\x00\x03\xE8",  # 1000
            time_ms,
            loop_ms,
            b"\x00" * 16,
        )
        entries.extend(entry)

    # PCOB header_extra: type(u4), pad(2), num_cues(u2), memory_count(u4) = 12 bytes -> len_header = 24
    memory_count = 0xFFFFFFFF if list_type == 1 else n
    header_extra = struct.pack(">IHHI", list_type, 0, n, memory_count)
    return _make_section(b"PCOB", header_extra, bytes(entries))


def build_pco2(list_type: int, cues: List[Dict[str, Any]]) -> bytes:
    """PCO2: Extended NXS2/XDJ-RX3 cue list supporting Hot Cues A..H (1..8), RGB colors, and comments."""
    filtered = [c for c in cues if list_type == 0 or (1 <= int(c.get("hot_cue") or 0) <= 8)]
    entries = bytearray()
    for c in filtered:
        hot_cue = int(c.get("hot_cue") or 0) if list_type == 1 else 0
        is_loop = str(c.get("type") or "cue") == "loop" and int(c.get("loop_time_ms") or 0) > int(c.get("time_ms") or 0)
        entry_type = 2 if is_loop else 1
        time_ms = max(0, int(c.get("time_ms") or 0))
        loop_ms = max(0, int(c.get("loop_time_ms") or 0)) if is_loop else 0xFFFFFFFF
        color_id = max(0, min(8, int(c.get("color_id") or 0)))

        comment_str = str(c.get("comment") or "").strip()[:48]
        comment_bytes = (comment_str.encode("utf-16-be") + b"\x00\x00") if comment_str else b""
        len_comment = len(comment_bytes)

        if hot_cue >= 1:
            pal = HOT_CUE_COLORS[(hot_cue - 1) % len(HOT_CUE_COLORS)]
            color_code = int(c.get("color_code") if c.get("color_code") is not None else pal[0]) & 0xFF
            r = int(c.get("r") if c.get("r") is not None else pal[1]) & 0xFF
            g = int(c.get("g") if c.get("g") is not None else pal[2]) & 0xFF
            b = int(c.get("b") if c.get("b") is not None else pal[3]) & 0xFF
        else:
            color_code, r, g, b = 0, 0, 0, 0

        # Fixed part before comment is 40 bytes (magic 4 + len_header 4 + len_entry 4 + hot_cue 4 +
        # type 1 + pad 3 + time 4 + loop_time 4 + color_id 1 + pad 7 + loop_num 2 + loop_den 2 = 40)
        # Then len_comment (4) + comment_bytes (len_comment) + color_code(1) + r(1) + g(1) + b(1) + pad(4)
        len_header = 16
        len_entry = 40 + 4 + len_comment + 4 + 4
        entry = (
            struct.pack(
                ">4sIIIB3sIIB7sHHI",
                b"PCP2",
                len_header,
                len_entry,
                hot_cue,
                entry_type,
                b"\x00\x03\xE8",
                time_ms,
                loop_ms,
                color_id,
                b"\x00" * 7,
                0,
                0,
                len_comment,
            )
            + comment_bytes
            + struct.pack(">BBBB4s", color_code, r, g, b, b"\x00" * 4)
        )
        entries.extend(entry)

    # PCO2 header_extra: type(u4), num_cues(u2), pad(2) = 8 bytes -> len_header = 20
    header_extra = struct.pack(">IHH", list_type, len(filtered), 0)
    return _make_section(b"PCO2", header_extra, bytes(entries))


# PSSI Song Structure XOR mask base bytes (per Deep Symmetry rekordbox_anlz.ksy)
_PSSI_MASK_BASE = [
    0xCB, 0xE1, 0xEE, 0xFA, 0xE5, 0xEE, 0xAD, 0xEE,
    0xE9, 0xD2, 0xE9, 0xEB, 0xE1, 0xE9, 0xF3, 0xE8,
    0xE9, 0xF4, 0xE1,
]

_PSSI_HIGH_KIND_MAP = {
    "intro": 1,
    "up": 2,
    "build": 2,
    "down": 3,
    "breakdown": 3,
    "chorus": 5,
    "drop": 5,
    "outro": 6,
}


def _pssi_xor(data: bytes, count: int) -> bytes:
    mask = [(b + count) & 0xFF for b in _PSSI_MASK_BASE]
    m_len = len(mask)
    return bytes(b ^ mask[i % m_len] for i, b in enumerate(data))


def build_pssi(phrases: List[Dict[str, Any]], total_beats: int = 0) -> bytes:
    """PSSI: Pioneer Rekordbox Song Structure / Phrase tag (mood=1 High / Club, XOR-masked)."""
    valid = [p for p in (phrases or []) if isinstance(p, dict)]
    if not valid:
        return b""

    c = min(255, len(valid))
    valid = valid[:c]
    last_end_beat = max(
        int(valid[-1].get("end_beat") or 1),
        int(total_beats or 1),
        int(valid[-1].get("start_beat") or 1) + 4,
    )
    end_beat = min(65535, max(1, last_end_beat))

    # Unmasked song_structure_body: mood(u2)=1, pad(6), end_beat(u2), pad(2), raw_bank(u1)=7(club_1), pad(1) = 14 bytes
    body = bytearray(struct.pack(">H6sH2sBB", 1, b"\x00" * 6, end_beat, b"\x00\x00", 7, 0))
    for idx, p in enumerate(valid, start=1):
        start_beat = max(1, min(65535, int(p.get("start_beat") or 1)))
        kind_key = str(p.get("kind") or "chorus").lower()
        kind_id = _PSSI_HIGH_KIND_MAP.get(kind_key, 5)
        # 24-byte song_structure_entry: index(u2), beat(u2), kind(u2), rest 18 bytes zeroed
        body.extend(struct.pack(">HHH18s", idx, start_beat, kind_id, b"\x00" * 18))

    masked = _pssi_xor(bytes(body), c)
    # PSSI header_extra: len_entry_bytes(u4)=24, len_entries(u2)=c -> len_header = 18
    header_extra = struct.pack(">IH", 24, c)
    return _make_section(b"PSSI", header_extra, masked)


def write_track_anlz_files(
    out_dir: Path,
    track_usb_path: str,
    bpm: float,
    duration_sec: float,
    first_beat_ms: int,
    cues: List[Dict[str, Any]],
    waveforms: Dict[str, bytes],
    phrases: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Path]:
    """Write ANLZ0000.DAT, ANLZ0000.EXT, and ANLZ0000.2EX into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ppth = build_ppth(track_usb_path)
    mem_cues, hot_cues = _split_cues(cues)

    # 1. ANLZ0000.DAT (core beatgrid, monochrome preview, legacy cues)
    dat_bytes = _wrap_pmai(
        [
            ppth,
            build_pqtz(bpm, duration_sec, first_beat_ms),
            build_pwav(waveforms.get("pwav", b"")),
            build_pwv2(waveforms.get("pwv2", b"")),
            build_pcob(0, mem_cues),
            build_pcob(1, hot_cues),
        ]
    )
    dat_path = out_dir / "ANLZ0000.DAT"
    dat_path.write_bytes(dat_bytes)

    # 2. ANLZ0000.EXT (color preview/scroll waveforms + extended Hot Cues A-H + PSSI Phrase Structure!)
    ext_sections = [
        ppth,
        build_pwv3(waveforms.get("pwv3", b"\x00" * 150)),
        build_pwv4(waveforms.get("pwv4", b"")),
        build_pwv5(waveforms.get("pwv5", b"\x00" * 300)),
        build_pco2(0, mem_cues),
        build_pco2(1, hot_cues),
    ]
    if phrases:
        total_beats = int(round((duration_sec * max(60.0, bpm or 120.0)) / 60.0))
        pssi = build_pssi(phrases, total_beats=total_beats)
        if pssi:
            ext_sections.append(pssi)
    ext_bytes = _wrap_pmai(ext_sections)
    ext_path = out_dir / "ANLZ0000.EXT"
    ext_path.write_bytes(ext_bytes)

    # 3. ANLZ0000.2EX (CDJ-3000 / XDJ-RX3 native 3-band waveforms)
    two_ex_bytes = _wrap_pmai(
        [
            ppth,
            build_pwv6(waveforms.get("pwv6", b"")),
            build_pwv7(waveforms.get("pwv7", b"\x00" * 450)),
        ]
    )
    two_ex_path = out_dir / "ANLZ0000.2EX"
    two_ex_path.write_bytes(two_ex_bytes)

    return {"dat": dat_path, "ext": ext_path, "2ex": two_ex_path}


def verify_anlz_file(path: Path) -> Dict[str, Any]:
    """Independent structural parser validating PMAI header & every tagged section per rekordbox_anlz.ksy."""
    raw = path.read_bytes()
    if len(raw) < 28:
        raise ValueError(f"{path.name}: file too short ({len(raw)} bytes)")
    magic, len_header, len_file = struct.unpack_from(">4sII", raw, 0)
    if magic != b"PMAI":
        raise ValueError(f"{path.name}: bad magic {magic!r}")
    if len_file != len(raw):
        raise ValueError(f"{path.name}: len_file={len_file} != actual={len(raw)}")

    pos = len_header
    tags: List[str] = []
    details: Dict[str, Any] = {}
    while pos < len(raw):
        if pos + 12 > len(raw):
            raise ValueError(f"{path.name}: truncated section header at {pos}")
        fourcc, sec_hdr, sec_len = struct.unpack_from(">4sII", raw, pos)
        if sec_len < 12 or pos + sec_len > len(raw):
            raise ValueError(f"{path.name}: invalid section {fourcc!r} len={sec_len} at {pos}")
        tag_name = fourcc.decode("ascii", errors="replace")
        tags.append(tag_name)
        if tag_name == "PPTH":
            len_p = struct.unpack_from(">I", raw, pos + 12)[0]
            details["path"] = raw[pos + 16 : pos + 16 + max(0, len_p - 2)].decode("utf-16-be", errors="replace")
        elif tag_name == "PQTZ":
            num_beats = struct.unpack_from(">I", raw, pos + 20)[0]
            details["beats"] = num_beats
        elif tag_name == "PCO2":
            list_type, num_cues = struct.unpack_from(">IH", raw, pos + 12)
            details[f"pco2_type_{list_type}"] = num_cues
        elif tag_name == "PSSI":
            entry_bytes, num_phrases = struct.unpack_from(">IH", raw, pos + 12)
            body_masked = raw[pos + 18 : pos + sec_len]
            unmasked = _pssi_xor(body_masked, num_phrases)
            mood = struct.unpack_from(">H", unmasked, 0)[0]
            if entry_bytes != 24 or mood not in (1, 2, 3):
                raise ValueError(f"{path.name}: invalid PSSI body (entry_bytes={entry_bytes}, mood={mood})")
            details["phrases"] = num_phrases
            details["phrase_mood"] = mood
        pos += sec_len

    return {"file": path.name, "size": len(raw), "tags": tags, "details": details}


def _pad_or_trim(data: bytes, target_len: int) -> bytes:
    if len(data) == target_len:
        return data
    if len(data) > target_len:
        return data[:target_len]
    return data + b"\x00" * (target_len - len(data))
