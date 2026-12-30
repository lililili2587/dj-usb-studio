"""Automatic online artwork & metadata enrichment for tagless WAV / audio files.

Queries free public music catalogs (iTunes Search API -> Deezer Public API fallback)
with zero API keys required, validates match similarity to avoid wrong covers, caches
high-res artwork locally in `data/artwork/` (automatically picked up by XDJ-RX3 USB export),
and fills missing album / genre / year / artist / label fields non-destructively.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .audio_dsp import _match_style_from_text, _save_resized_jpeg
from .db import ARTWORK_CACHE_DIR, ensure_data_dirs

_USER_AGENT = "DJ-USB-Studio/1.0 (+https://github.com/lililili2587/dj-usb-studio)"

_NOISE_PREFIX_RE = re.compile(
    r"^(?:bandcampdownloader\.app\s*[-–—]\s*|\d{1,3}\s*[.)\-–—]\s*|[A-Da-d]\d\s*[.)\-–—]\s*)",
    re.IGNORECASE,
)
_NOISE_BRACKET_RE = re.compile(r"\([^)]*\)|\[[^\]]*\]|（[^）]*）|【[^】]*】")
_MIX_WORDS_RE = re.compile(
    r"\b(original mix|extended mix|club mix|radio edit|dub mix|instrumental|acapella|vip|master(?:ed)?|24bit|16bit|44\.1k|48k|wav|flac|aiff|mp3|320kbps|hq|bonus track)\b",
    re.IGNORECASE,
)


def _clean_query_piece(text: str) -> str:
    s = str(text or "").strip()
    s = _NOISE_PREFIX_RE.sub("", s)
    s = re.sub(r"\.[a-zA-Z0-9]{2,4}$", "", s)
    s = s.replace("_", " ")
    s = _NOISE_BRACKET_RE.sub(" ", s)
    s = _MIX_WORDS_RE.sub(" ", s)
    s = re.sub(r"[^\w\s\u4e00-\u9fff\u3040-\u30ff&'+-]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _tokens(text: str) -> List[str]:
    cleaned = _clean_query_piece(text).lower()
    return [t for t in re.split(r"[\s\-]+", cleaned) if len(t) >= 2 or re.search(r"[\u4e00-\u9fff\u3040-\u30ff]", t)]


def _parse_candidate_queries(track: Dict[str, Any]) -> Tuple[str, str, List[str]]:
    """Derive clean (title, artist, search_queries) from track fields & filename."""
    raw_title = str(track.get("title") or "").strip()
    raw_artist = str(track.get("artist") or "").strip()
    fname = Path(str(track.get("file_name") or track.get("file_path") or "")).stem

    if raw_artist.lower() in ("unknown", "unknown artist", "various", "local track"):
        raw_artist = ""

    # Clean downloader prefixes from filename (e.g. "BandCampDownloader.app - Title - Artist")
    clean_stem = _NOISE_PREFIX_RE.sub("", fname).strip()
    if not raw_artist and " - " in clean_stem:
        parts = [p.strip() for p in clean_stem.split(" - ") if p.strip()]
        if len(parts) >= 2:
            raw_artist = parts[0]
            raw_title = " - ".join(parts[1:])

    title_q = _clean_query_piece(raw_title or clean_stem)
    artist_q = _clean_query_piece(raw_artist)

    queries: List[str] = []
    if artist_q and title_q:
        queries.append(f"{artist_q} {title_q}")
        # Also handle reversed "Title - Artist" filenames (common in Bandcamp downloads)
        queries.append(f"{title_q} {artist_q}")
    elif title_q:
        queries.append(title_q)

    # Deduplicate preserving order
    uniq: List[str] = []
    for q in queries:
        ql = q.lower()
        if q and ql not in [x.lower() for x in uniq]:
            uniq.append(q)
    return title_q, artist_q, uniq


def _score_candidate(
    query_title: str,
    query_artist: str,
    cand_title: str,
    cand_artist: str,
) -> float:
    """Compute symmetric similarity score (0..1) handling both Artist-Title and reversed Title-Artist."""
    qt = _tokens(query_title)
    qa = _tokens(query_artist)
    ct_str = _clean_query_piece(cand_title).lower()
    ca_str = _clean_query_piece(cand_artist).lower()
    combined_c = f"{ca_str} {ct_str}".strip()

    if not qt and not qa:
        return 0.0

    def _eval(t_toks: List[str], a_toks: List[str]) -> float:
        t_hits = sum(1 for tok in t_toks if tok in ct_str)
        a_hits = sum(1 for tok in a_toks if tok in ca_str)
        t_ratio = t_hits / max(1, len(t_toks)) if t_toks else 0.0
        if a_toks:
            a_ratio = a_hits / len(a_toks)
            # Require at least some title match AND artist match
            if t_ratio < 0.45:
                return t_ratio * 0.4
            return t_ratio * 0.62 + a_ratio * 0.38
        # No artist provided: rely on strong title match in candidate title
        all_hits = sum(1 for tok in t_toks if tok in combined_c)
        return (t_ratio * 0.75 + (all_hits / max(1, len(t_toks))) * 0.25) * 0.92

    score_normal = _eval(qt, qa)
    # Check swapped (handles "Title - Artist.wav" where parser put Title into artist)
    score_swapped = _eval(qa, qt) if (qa and qt) else 0.0
    return round(max(score_normal, score_swapped), 3)


def _http_get_json(url: str, timeout: float = 6.0) -> Optional[Dict[str, Any]]:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None


def _download_artwork_to_cache(image_url: str, timeout: float = 8.0) -> str:
    """Download high-res cover image and save resized JPEG into `data/artwork/`."""
    if not image_url:
        return ""
    req = urllib.request.Request(image_url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return ""
            raw = resp.read()
            if not raw or len(raw) < 1024:
                return ""
            ensure_data_dirs()
            art_hash = hashlib.md5(raw).hexdigest()[:16]
            art_name = f"{art_hash}.jpg"
            dest = ARTWORK_CACHE_DIR / art_name
            if not dest.exists():
                _save_resized_jpeg(raw, dest, size=400)
            return art_name if dest.exists() else ""
    except Exception:
        return ""


def _search_itunes(query: str) -> List[Dict[str, Any]]:
    url = f"https://itunes.apple.com/search?term={urllib.parse.quote(query)}&media=music&entity=song&limit=8"
    data = _http_get_json(url)
    if not data:
        return []
    out: List[Dict[str, Any]] = []
    for item in data.get("results") or []:
        art = str(item.get("artworkUrl100") or item.get("artworkUrl60") or "")
        if art:
            art = re.sub(r"/\d+x\d+bb\.", "/600x600bb.", art)
        year = 0
        rel = str(item.get("releaseDate") or "")
        m_y = re.search(r"\b(19\d{2}|20\d{2})\b", rel)
        if m_y:
            year = int(m_y.group(1))
        out.append(
            {
                "provider": "iTunes",
                "title": str(item.get("trackName") or "").strip(),
                "artist": str(item.get("artistName") or "").strip(),
                "album": str(item.get("collectionName") or "").strip(),
                "genre": str(item.get("primaryGenreName") or "").strip(),
                "year": year,
                "artwork_url": art,
                "source_url": str(item.get("trackViewUrl") or "").strip(),
            }
        )
    return out


def _search_deezer(query: str) -> List[Dict[str, Any]]:
    url = f"https://api.deezer.com/search?q={urllib.parse.quote(query)}&limit=8"
    data = _http_get_json(url)
    if not data:
        return []
    out: List[Dict[str, Any]] = []
    for item in data.get("data") or []:
        alb = item.get("album") or {}
        art_obj = item.get("artist") or {}
        art = str(alb.get("cover_xl") or alb.get("cover_big") or alb.get("cover_medium") or "")
        out.append(
            {
                "provider": "Deezer",
                "title": str(item.get("title") or "").strip(),
                "artist": str(art_obj.get("name") or "").strip(),
                "album": str(alb.get("title") or "").strip(),
                "genre": "",
                "year": 0,
                "artwork_url": art,
                "source_url": str(item.get("link") or "").strip(),
            }
        )
    return out


def needs_enrichment(track: Dict[str, Any]) -> bool:
    """Return True if track is missing artwork or key catalog metadata (album/genre/year/artist)."""
    if not track.get("artwork_file"):
        return True
    if not track.get("album") or not track.get("genre") or not int(track.get("year") or 0):
        return True
    if str(track.get("artist") or "").strip().lower() in ("", "unknown", "unknown artist"):
        return True
    return False


def enrich_track_metadata(track: Dict[str, Any], force: bool = False) -> Dict[str, Any]:
    """Look up high-res artwork & missing metadata (album, genre, year, artist) for a track.

    Returns `{ matched: bool, provider: str, score: float, patch: dict, candidate: dict | None }`.
    Non-destructive by default: only fills empty fields unless `force=True`.
    """
    if not force and not needs_enrichment(track):
        return {"matched": False, "reason": "already_complete", "patch": {}, "provider": "", "score": 0.0}

    title_q, artist_q, queries = _parse_candidate_queries(track)
    if not queries:
        return {"matched": False, "reason": "empty_query", "patch": {}, "provider": "", "score": 0.0}

    best_cand: Optional[Dict[str, Any]] = None
    best_score = 0.0

    # 1. Try iTunes first (fast, rich genre + release year + 600px artwork)
    for q in queries[:2]:
        for cand in _search_itunes(q):
            sc = _score_candidate(title_q, artist_q, cand["title"], cand["artist"])
            # Slight bonus when candidate actually has artwork & genre
            if cand["artwork_url"]:
                sc += 0.03
            if cand["genre"]:
                sc += 0.02
            if sc > best_score:
                best_score = sc
                best_cand = cand
        if best_score >= 0.86:
            break

    # 2. Fallback / supplement with Deezer (great for underground electronic, Bandcamp & club releases)
    if best_score < 0.72:
        for q in queries[:2]:
            for cand in _search_deezer(q):
                sc = _score_candidate(title_q, artist_q, cand["title"], cand["artist"])
                if cand["artwork_url"]:
                    sc += 0.03
                if sc > best_score:
                    best_score = sc
                    best_cand = cand
            if best_score >= 0.85:
                break

    if not best_cand or best_score < 0.56:
        return {
            "matched": False,
            "reason": "no_confident_match",
            "patch": {},
            "provider": best_cand["provider"] if best_cand else "",
            "score": round(best_score, 3),
        }

    patch: Dict[str, Any] = {}

    # Download & cache high-res cover image if missing (or forced)
    if (force or not track.get("artwork_file")) and best_cand.get("artwork_url"):
        art_file = _download_artwork_to_cache(best_cand["artwork_url"])
        if art_file:
            patch["artwork_file"] = art_file

    # Fill missing catalog fields without overwriting user's existing tags
    cur_artist = str(track.get("artist") or "").strip()
    if (force or cur_artist.lower() in ("", "unknown", "unknown artist")) and best_cand.get("artist"):
        patch["artist"] = best_cand["artist"]

    cur_title = str(track.get("title") or "").strip()
    if force and best_cand.get("title"):
        patch["title"] = best_cand["title"]
    elif not cur_title and best_cand.get("title"):
        patch["title"] = best_cand["title"]

    if (force or not track.get("album")) and best_cand.get("album"):
        patch["album"] = best_cand["album"]

    if (force or not track.get("genre")) and best_cand.get("genre"):
        patch["genre"] = best_cand["genre"]
        # Re-check EDM style keyword match if we just learned the real genre!
        inferred_style = _match_style_from_text(best_cand["genre"], best_cand.get("title", ""))
        if inferred_style:
            patch["edm_style"] = inferred_style

    if (force or not int(track.get("year") or 0)) and int(best_cand.get("year") or 0) > 0:
        patch["year"] = int(best_cand["year"])

    if (force or not track.get("source_url")) and best_cand.get("source_url"):
        patch["source_url"] = best_cand["source_url"]

    return {
        "matched": bool(patch),
        "provider": best_cand["provider"],
        "score": round(min(1.0, best_score), 3),
        "patch": patch,
        "candidate": best_cand,
    }
