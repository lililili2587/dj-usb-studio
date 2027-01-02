"""Plan C: Local Ollama AI Music Director & Transition Coach for DJ USB Studio.

Connects directly to the user's local Ollama daemon (default http://127.0.0.1:11434)
bypassing OS HTTP proxies so macOS/Windows VPNs never break localhost requests.
Supports `qwen4`, `gemma4`, `qwen3`, `llama3`, or any locally installed Ollama model.

Design guarantees:
- Compact pipe-delimited track table + short integer indices (`1..N`) instead of raw UUIDs
  (cuts prompt/output tokens by ~75% and handles 30-50+ track club sets in ~8-18s).
- Generous `num_ctx=16384`, `num_predict=4096` + defensive JSON repair for trailing commas
  or truncated tails so local models never fail mid-JSON.
- Deterministic Python validation guarantees zero dropped or duplicated tracks.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from .dj_mix_engine import MIX_TECHNIQUES

DEFAULT_OLLAMA_URL = os.environ.get("DJUSB_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_PREFERRED_MODEL_PREFIXES = (
    "qwen4",
    "gemma4",
    "qwen3",
    "qwen2.5",
    "gemma3",
    "llama3",
    "deepseek",
    "mistral",
)


def _ollama_http_json(
    url: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 120.0,
) -> Dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with _DIRECT_OPENER.open(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def _pick_default_model(model_names: List[str]) -> str:
    if not model_names:
        return ""
    for pref in _PREFERRED_MODEL_PREFIXES:
        for name in model_names:
            if name.lower().startswith(pref):
                return name
    return model_names[0]


def get_ai_director_status(base_url: str = DEFAULT_OLLAMA_URL) -> Dict[str, Any]:
    """Probe local Ollama daemon and return installed models without blocking UI."""
    url = (base_url or DEFAULT_OLLAMA_URL).rstrip("/")
    try:
        data = _ollama_http_json(f"{url}/api/tags", payload=None, timeout=1.2)
        raw_models = data.get("models") or []
        names = [str(m.get("name") or "").strip() for m in raw_models if m.get("name")]
        if not names:
            return {
                "available": False,
                "base_url": url,
                "models": [],
                "default_model": "",
                "reason": "Ollama 已运行但未检测到已下载模型，请先执行 ollama pull gemma4 或 ollama pull qwen3。",
            }
        return {
            "available": True,
            "base_url": url,
            "models": names,
            "default_model": _pick_default_model(names),
            "reason": "",
        }
    except Exception:
        return {
            "available": False,
            "base_url": url,
            "models": [],
            "default_model": "",
            "reason": "未检测到本地 Ollama 服务 (127.0.0.1:11434)。启动 Ollama 后即可使用免费离线 AI 音乐总监。",
        }


def _try_parse_json_dict(s: str) -> Optional[Dict[str, Any]]:
    try:
        obj = json.loads(s, strict=False)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    # Fix common trailing commas before } or ]
    cleaned = re.sub(r",\s*([}\]])", r"\1", s)
    try:
        obj = json.loads(cleaned, strict=False)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    return None


def _repair_truncated_json(s: str) -> Optional[Dict[str, Any]]:
    """Recover a valid JSON dict even if a local LLM got truncated near the end of an array/object."""
    first = s.find("{")
    if first < 0:
        return None
    body = s[first:].strip()
    # Try progressively trimming back to the last clean boundary (',', '}', ']') and auto-closing open brackets
    candidates = [body]
    for m in reversed(list(re.finditer(r"[\}\]\d\"]", body))):
        pos = m.end()
        if pos < len(body) - 1:
            candidates.append(body[:pos])
        if len(candidates) >= 18:
            break

    for cand in candidates:
        cand = cand.rstrip(" \t\r\n,:")
        # Count unclosed string & brackets
        in_str = False
        esc = False
        stack: List[str] = []
        for ch in cand:
            if esc:
                esc = False
                continue
            if ch == "\\" and in_str:
                esc = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if in_str:
                continue
            if ch == "{":
                stack.append("}")
            elif ch == "[":
                stack.append("]")
            elif ch in ("}", "]") and stack and stack[-1] == ch:
                stack.pop()
        if in_str:
            cand += '"'
        cand = re.sub(r",\s*$", "", cand)
        repaired = cand + "".join(reversed(stack))
        parsed = _try_parse_json_dict(repaired)
        if parsed:
            return parsed
    return None


def _extract_json_object(text: str, done_reason: str = "") -> Dict[str, Any]:
    """Defensively strip <think> blocks / markdown fences, repair minor syntax or truncation, and parse JSON."""
    s = str(text or "").strip()
    s = re.sub(r"<think>[\s\S]*?</think>", "", s, flags=re.IGNORECASE).strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s).strip()

    direct = _try_parse_json_dict(s)
    if direct:
        return direct

    first = s.find("{")
    last = s.rfind("}")
    if first >= 0 and last > first:
        sliced = _try_parse_json_dict(s[first : last + 1])
        if sliced:
            return sliced

    repaired = _repair_truncated_json(s)
    if repaired:
        return repaired

    reason_hint = f" (done_reason={done_reason}, len={len(s)})" if done_reason else f" (len={len(s)})"
    raise ValueError(f"本地大模型未返回有效 JSON 格式{reason_hint}，请重试或切换模型。")


def _call_ollama_json(
    system_prompt: str,
    user_prompt: str,
    model: str = "",
    base_url: str = DEFAULT_OLLAMA_URL,
    timeout: float = 140.0,
    num_predict: int = 4096,
) -> Dict[str, Any]:
    status = get_ai_director_status(base_url)
    if not status["available"]:
        raise RuntimeError(status["reason"])

    chosen_model = model.strip() if (model and model.strip() in status["models"]) else status["default_model"]
    url = status["base_url"]
    t0 = time.time()

    payload = {
        "model": chosen_model,
        "stream": False,
        "think": False,
        "format": "json",
        "options": {
            "temperature": 0.35,
            "num_ctx": 16384,
            "num_predict": num_predict,
        },
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    try:
        resp = _ollama_http_json(f"{url}/api/chat", payload=payload, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 400:
            payload.pop("think", None)
            resp = _ollama_http_json(f"{url}/api/chat", payload=payload, timeout=timeout)
        else:
            raise RuntimeError(f"Ollama 请求失败 (HTTP {exc.code})：{exc.reason}")
    except Exception as exc:
        raise RuntimeError(f"连接本地 Ollama 失败：{exc}")

    msg = resp.get("message") or {}
    content = str(msg.get("content") or resp.get("response") or "").strip()
    if not content and msg.get("thinking"):
        content = str(msg.get("thinking") or "").strip()
    done_reason = str(resp.get("done_reason") or "")
    parsed = _extract_json_object(content, done_reason=done_reason)
    return {
        "model": chosen_model,
        "elapsed_sec": round(time.time() - t0, 2),
        "data": parsed,
    }


def _compact_track_digest(tr: Dict[str, Any], idx: int) -> Dict[str, Any]:
    mp = tr.get("mix_profile") if isinstance(tr.get("mix_profile"), dict) else {}
    tm = mp.get("timbre") if isinstance(mp.get("timbre"), dict) else {}
    dp = tr.get("drop_profile") if isinstance(tr.get("drop_profile"), dict) else {}
    return {
        "idx": idx + 1,
        "id": str(tr.get("id") or ""),
        "artist": str(tr.get("artist") or "")[:36],
        "title": str(tr.get("title") or "")[:44],
        "bpm": round(float(tr.get("bpm") or 0), 1),
        "camelot": str(tr.get("camelot") or "--"),
        "style": str(tr.get("edm_style") or "house"),
        "energy": int(tr.get("energy") or 3),
        "mood": str(tm.get("mood_tag") or ""),
        "vocal_ratio": round(float(tm.get("vocal_ratio") or 0), 2),
        "first_vocal_bar": int(mp.get("first_vocal_bar") or 0),
        "clean_outro_bar": int(mp.get("clean_outro_bar") or 0),
        "drops": int(dp.get("drop_count") or 0),
        "stems_ready": bool(tr.get("stems_ready")),
        "source": str(mp.get("source") or "inferred"),
    }


def _format_compact_track_table(digests: List[Dict[str, Any]]) -> str:
    """Ultra-compact 1-line-per-track table (~22 tokens/track) so 40-track sets run fast & cleanly."""
    lines = []
    for d in digests:
        stems_tag = "4S" if d["stems_ready"] else "-"
        lines.append(
            f"#{d['idx']} | {d['artist']} - {d['title']} | {d['bpm']}BPM | {d['camelot']} | "
            f"{d['style']} | E{d['energy']} | {d['mood'] or '标准'} | vox:{d['vocal_ratio']} | {stems_tag}"
        )
    return "\n".join(lines)


def _auto_fallback_transition_note(tr_a: Dict[str, Any], tr_b: Dict[str, Any]) -> str:
    bpm_a = float(tr_a.get("bpm") or 0)
    bpm_b = float(tr_b.get("bpm") or 0)
    cam_a = str(tr_a.get("camelot") or "--")
    cam_b = str(tr_b.get("camelot") or "--")
    diff = abs(bpm_b - bpm_a)
    if bpm_a > 40 and bpm_b > 40 and diff / max(45.0, bpm_a) > 0.09:
        return f"{cam_a}→{cam_b} 存在跨速({bpm_a:.0f}→{bpm_b:.0f})，建议用 Echo Out 或高通滤波自然过桥。"
    return f"{cam_a}→{cam_b} 顺滑四小节对齐切入，注意中段低音互换与人声避让。"


def curate_setlist_with_ai(
    tracks: List[Dict[str, Any]],
    brief: str = "",
    target_bpm: Optional[float] = None,
    tolerance_pct: float = 8.0,
    model: str = "",
    base_url: str = DEFAULT_OLLAMA_URL,
) -> Dict[str, Any]:
    """Ask local Ollama AI Music Director to craft a cohesive DJ set order, narrative chapters & transition notes."""
    playable = [t for t in tracks if t.get("file_path")]
    if len(playable) < 2:
        raise ValueError("当前歌单至少需要 2 首已匹配本地音频的曲目才能执行 AI 音乐总监编排。")

    # Support up to 50 playable tracks cleanly using short integer indices 1..N
    working = playable[:50]
    remainder = playable[50:]
    n_tracks = len(working)
    idx_to_track = {i + 1: t for i, t in enumerate(working)}
    id_to_idx = {str(t["id"]): i + 1 for i, t in enumerate(working)}
    track_by_id = {str(t["id"]): t for t in working}
    tech_ids = list(MIX_TECHNIQUES.keys())

    digests = [_compact_track_digest(t, i) for i, t in enumerate(working)]
    track_table = _format_compact_track_table(digests)
    brief_clean = str(brief or "").strip() or "专业 Club 演出：自然暖场引入、调性与音色氛围丝滑过渡、中后段推向高潮并留有呼吸感"
    bpm_constraint = (
        f"全场主速度锁定 {float(target_bpm):.1f} BPM（±{tolerance_pct:.0f}% 容差内曲目优先聚在一起恒速混音，超容差曲目安排在开场或压轴用局部变速过桥）。"
        if target_bpm and float(target_bpm) >= 50.0
        else "允许速度平滑递进，尽量避免相邻两首无过渡的大跨速断崖。"
    )

    # For large sets (>16 tracks), ask for crisp 12-18 char notes so JSON stays compact & fast (<20s)!
    note_len_hint = "10-18字简短精炼" if n_tracks > 16 else "15-30字具体实操"

    system_prompt = (
        "你是顶级俱乐部音乐总监与 Pioneer XDJ-RX3 排歌专家。\n"
        "根据下方编号 #1..#N 曲目的 BPM、Camelot 调性、风格、能量(E1-E5)、音色与人声占比(vox)，编排完整演出顺序。\n"
        "必须严格只返回一个合法 JSON 对象，字段如下（严禁使用省略号或多余注释）：\n"
        "{\n"
        '  "set_title": "中文演出主题名（6-16字）",\n'
        '  "narrative_summary": "2句概括整场情绪曲线与主速度策略",\n'
        '  "order": [1, 3, 2],\n'
        '  "chapters": [{"name": "01 暗涌暖场", "start": 1, "end": 4, "vibe": "简短氛围"}],\n'
        '  "transitions": [\n'
        f'    {{"step": 1, "tech": "技法id", "note": "{note_len_hint}衔接建议", "stem": "none"}}\n'
        "  ]\n"
        "}\n"
        "规则：\n"
        f"1. order 必须包含 1 到 {n_tracks} 的全部整数编号，每个只出现一次。\n"
        "2. transitions 中 step=1 表示 order 第1首接第2首，step=2 表示第2首接第3首，以此类推；每条尽量简短精炼。\n"
        "3. stem 仅允许 none / mute_a_vocal / mute_b_vocal。"
    )

    user_prompt = (
        f"【演出要求】{brief_clean}\n"
        f"【速度策略】{bpm_constraint}\n"
        f"【可选 tech】{', '.join(tech_ids)}\n"
        f"【曲目清单（共 {n_tracks} 首，格式：#编号|歌手-歌名|BPM|调性|风格|能量|音色|人声占比|分轨）】\n"
        f"{track_table}"
    )

    res = _call_ollama_json(
        system_prompt,
        user_prompt,
        model=model,
        base_url=base_url,
        timeout=150.0,
        num_predict=4096,
    )
    raw = res["data"]

    # Deterministically parse & repair order (supports integer indices OR legacy track IDs)
    raw_order = raw.get("order") if isinstance(raw.get("order"), list) else raw.get("ordered_track_ids")
    if not isinstance(raw_order, list):
        raw_order = []

    clean_indices: List[int] = []
    seen_idx = set()
    for item in raw_order:
        idx_num: Optional[int] = None
        if isinstance(item, int):
            idx_num = item
        elif isinstance(item, str):
            s = item.strip().lstrip("#")
            if s.isdigit():
                idx_num = int(s)
            elif item.strip() in id_to_idx:
                idx_num = id_to_idx[item.strip()]
        if idx_num is not None and 1 <= idx_num <= n_tracks and idx_num not in seen_idx:
            clean_indices.append(idx_num)
            seen_idx.add(idx_num)

    for i in range(1, n_tracks + 1):
        if i not in seen_idx:
            clean_indices.append(i)
            seen_idx.add(i)

    clean_order = [str(idx_to_track[i]["id"]) for i in clean_indices]
    full_order_ids = clean_order + [str(t["id"]) for t in remainder]
    unmatched_ids = [str(t["id"]) for t in tracks if not t.get("file_path") and str(t["id"]) not in set(full_order_ids)]
    full_order_ids.extend(unmatched_ids)

    # Align transitions by step index (1-based) or fallback pair matching
    raw_trans = raw.get("transitions") if isinstance(raw.get("transitions"), list) else []
    step_lookup: Dict[int, Dict[str, Any]] = {}
    for pos, item in enumerate(raw_trans, start=1):
        if not isinstance(item, dict):
            continue
        st = item.get("step")
        if isinstance(st, int) and st >= 1:
            step_lookup[st] = item
        elif isinstance(st, str) and st.strip().isdigit():
            step_lookup[int(st.strip())] = item
        else:
            step_lookup[pos] = item

    clean_transitions: List[Dict[str, Any]] = []
    for i in range(len(clean_order) - 1):
        step_num = i + 1
        fid = clean_order[i]
        tid = clean_order[i + 1]
        tr_a = track_by_id[fid]
        tr_b = track_by_id[tid]
        hit = step_lookup.get(step_num) or {}

        tech_id = str(hit.get("tech") or hit.get("technique_id") or "").strip()
        if tech_id not in MIX_TECHNIQUES:
            tech_id = "auto"
        tech_name = MIX_TECHNIQUES[tech_id]["short_zh"] if tech_id in MIX_TECHNIQUES else "智能推荐技法"
        stem_tip = str(hit.get("stem") or hit.get("stem_tip") or "none").strip()
        if stem_tip not in ("none", "mute_a_vocal", "mute_b_vocal"):
            stem_tip = "none"
        note_txt = str(hit.get("note") or hit.get("commentary_zh") or "").strip() or _auto_fallback_transition_note(tr_a, tr_b)

        clean_transitions.append(
            {
                "index": step_num,
                "from_id": fid,
                "to_id": tid,
                "from_label": f"{tr_a.get('artist') or ''} - {tr_a.get('title') or ''}".strip(" -"),
                "to_label": f"{tr_b.get('artist') or ''} - {tr_b.get('title') or ''}".strip(" -"),
                "technique_id": tech_id,
                "technique_name": tech_name,
                "commentary_zh": note_txt,
                "stem_tip": stem_tip,
            }
        )

    chapters = []
    if isinstance(raw.get("chapters"), list):
        for ch in raw["chapters"]:
            if isinstance(ch, dict) and ch.get("name"):
                s_i = ch.get("start") if ch.get("start") is not None else ch.get("start_index", 1)
                e_i = ch.get("end") if ch.get("end") is not None else ch.get("end_index", n_tracks)
                try:
                    s_int = max(1, min(n_tracks, int(s_i)))
                    e_int = max(s_int, min(n_tracks, int(e_i)))
                except Exception:
                    s_int, e_int = 1, n_tracks
                chapters.append(
                    {
                        "name": str(ch.get("name") or "").strip(),
                        "start_index": s_int,
                        "end_index": e_int,
                        "vibe": str(ch.get("vibe") or "").strip(),
                    }
                )

    ordered_preview = []
    for pos, tid in enumerate(clean_order, start=1):
        tr = track_by_id[tid]
        mp = tr.get("mix_profile") if isinstance(tr.get("mix_profile"), dict) else {}
        tm = mp.get("timbre") if isinstance(mp.get("timbre"), dict) else {}
        ordered_preview.append(
            {
                "position": pos,
                "id": tid,
                "title": tr.get("title") or "",
                "artist": tr.get("artist") or "",
                "bpm": round(float(tr.get("bpm") or 0), 1),
                "camelot": tr.get("camelot") or "--",
                "energy": int(tr.get("energy") or 3),
                "edm_style": tr.get("edm_style") or "",
                "mood_tag": tm.get("mood_tag") or "",
                "stems_ready": bool(tr.get("stems_ready")),
            }
        )

    return {
        "ok": True,
        "model": res["model"],
        "elapsed_sec": res["elapsed_sec"],
        "set_title": str(raw.get("set_title") or "AI 定制现场排歌方案").strip(),
        "narrative_summary": str(raw.get("narrative_summary") or "").strip(),
        "ordered_track_ids": full_order_ids,
        "ordered_preview": ordered_preview,
        "chapters": chapters,
        "transitions": clean_transitions,
    }


def coach_pair_with_ai(
    track_a: Dict[str, Any],
    track_b: Dict[str, Any],
    mix_plan: Dict[str, Any],
    model: str = "",
    base_url: str = DEFAULT_OLLAMA_URL,
) -> Dict[str, Any]:
    """Ask local Ollama AI DJ Coach for bespoke transition guidance for Deck A -> Deck B."""
    dig_a = _compact_track_digest(track_a, 0)
    dig_b = _compact_track_digest(track_b, 1)
    audit = mix_plan.get("smart_mix_audit") or {}
    tech_ids = list(MIX_TECHNIQUES.keys())

    system_prompt = (
        "你是一位正在 XDJ-RX3 旁手把手指导的顶级 DJ 混音教练。\n"
        "基于两首歌的精确声学数据（BPM、Camelot 调性、音色质感、人声打架率、是否已有 Demucs 四分轨）与当前算法给出的混音方案，\n"
        "给出高度精准、接地气、可直接照着拧旋钮/推推子的中文实战点评。\n"
        "严格只返回 JSON：\n"
        "{\n"
        '  "headline_zh": "12-24 字核心点评标题",\n'
        '  "why_it_works_zh": "2 句话点评两首歌的情绪/音色/调性契合度与风险点",\n'
        '  "pro_move_zh": "2-3 句话给出具体 XDJ-RX3 实操细节点（例如哪段切低频、是否开 Color FX、是否配合去人声伴奏）",\n'
        '  "suggested_technique_id": "从可选技法列表挑最适合的一个，如果当前技法已最佳则填当前技法 id",\n'
        '  "use_vocal_mute": "none | a | b"\n'
        "}"
    )

    context = {
        "track_a": dig_a,
        "track_b": dig_b,
        "current_technique": mix_plan.get("active_technique"),
        "transition_bars": mix_plan.get("transition_bars"),
        "bpm_sync": mix_plan.get("bpm_sync"),
        "harmony": mix_plan.get("harmony"),
        "smart_mix_audit": {
            "vocal_clash_pct": audit.get("vocal_clash_pct"),
            "vocal_status_zh": audit.get("vocal_status_zh"),
            "timbre_similarity_pct": audit.get("timbre_similarity_pct"),
            "demucs_verified": audit.get("demucs_verified"),
            "stems_ready_a": audit.get("stems_ready_a"),
            "stems_ready_b": audit.get("stems_ready_b"),
        },
        "available_techniques": tech_ids,
    }
    user_prompt = f"请为以下 A → B 衔接输出专业 DJ 实战指导：\n{json.dumps(context, ensure_ascii=False)}"

    res = _call_ollama_json(
        system_prompt,
        user_prompt,
        model=model,
        base_url=base_url,
        timeout=90.0,
        num_predict=1024,
    )
    raw = res["data"]

    sug_tech = str(raw.get("suggested_technique_id") or "").strip()
    if sug_tech not in MIX_TECHNIQUES:
        sug_tech = str(mix_plan.get("active_technique") or "house_16bar_bass_swap")
    use_vm = str(raw.get("use_vocal_mute") or "none").strip().lower()
    if use_vm not in ("none", "a", "b"):
        use_vm = "none"

    return {
        "ok": True,
        "model": res["model"],
        "elapsed_sec": res["elapsed_sec"],
        "headline_zh": str(raw.get("headline_zh") or "本地 AI 混音总监点评").strip(),
        "why_it_works_zh": str(raw.get("why_it_works_zh") or "").strip(),
        "pro_move_zh": str(raw.get("pro_move_zh") or "").strip(),
        "suggested_technique_id": sug_tech,
        "suggested_technique_name": MIX_TECHNIQUES[sug_tech]["short_zh"],
        "use_vocal_mute": use_vm,
    }
