"""Plan C: Local Ollama AI Music Director & Transition Coach for DJ USB Studio.

Connects directly to the user's local Ollama daemon (default http://127.0.0.1:11434)
bypassing OS HTTP proxies so macOS/Windows VPNs never break localhost requests.
Supports `gemma4`, `qwen4`, `qwen3`, `llama3`, or any locally installed Ollama model.

Zero third-party dependencies (stdlib urllib + json). Gracefully degrades when Ollama
is not running or in the offline Web Edition.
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
    timeout: float = 90.0,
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


def _extract_json_object(text: str) -> Dict[str, Any]:
    """Defensively strip <think> blocks / markdown code fences and parse outermost JSON object."""
    s = str(text or "").strip()
    s = re.sub(r"<think>[\s\S]*?</think>", "", s, flags=re.IGNORECASE).strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s).strip()
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    first = s.find("{")
    last = s.rfind("}")
    if first >= 0 and last > first:
        try:
            obj = json.loads(s[first : last + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    raise ValueError("本地大模型未返回有效 JSON 格式，请重试或切换模型。")


def _call_ollama_json(
    system_prompt: str,
    user_prompt: str,
    model: str = "",
    base_url: str = DEFAULT_OLLAMA_URL,
    timeout: float = 120.0,
) -> Tuple_Result:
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
            "num_ctx": 8192,
        },
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    try:
        resp = _ollama_http_json(f"{url}/api/chat", payload=payload, timeout=timeout)
    except urllib.error.HTTPError as exc:
        # Some older Ollama versions reject unknown `think` field -> retry cleanly without it
        if exc.code == 400:
            payload.pop("think", None)
            resp = _ollama_http_json(f"{url}/api/chat", payload=payload, timeout=timeout)
        else:
            raise RuntimeError(f"Ollama 请求失败 (HTTP {exc.code})：{exc.reason}")
    except Exception as exc:
        raise RuntimeError(f"连接本地 Ollama 失败：{exc}")

    msg = resp.get("message") or {}
    content = str(msg.get("content") or resp.get("response") or "").strip()
    parsed = _extract_json_object(content)
    return {
        "model": chosen_model,
        "elapsed_sec": round(time.time() - t0, 2),
        "data": parsed,
    }


Tuple_Result = Dict[str, Any]


def _compact_track_digest(tr: Dict[str, Any], idx: int) -> Dict[str, Any]:
    mp = tr.get("mix_profile") if isinstance(tr.get("mix_profile"), dict) else {}
    tm = mp.get("timbre") if isinstance(mp.get("timbre"), dict) else {}
    dp = tr.get("drop_profile") if isinstance(tr.get("drop_profile"), dict) else {}
    return {
        "idx": idx + 1,
        "id": str(tr.get("id") or ""),
        "artist": str(tr.get("artist") or "")[:40],
        "title": str(tr.get("title") or "")[:48],
        "bpm": round(float(tr.get("bpm") or 0), 1),
        "camelot": str(tr.get("camelot") or ""),
        "style": str(tr.get("edm_style") or ""),
        "energy": int(tr.get("energy") or 3),
        "mood": str(tm.get("mood_tag") or ""),
        "vocal_ratio": round(float(tm.get("vocal_ratio") or 0), 2),
        "first_vocal_bar": int(mp.get("first_vocal_bar") or 0),
        "clean_outro_bar": int(mp.get("clean_outro_bar") or 0),
        "drops": int(dp.get("drop_count") or 0),
        "stems_ready": bool(tr.get("stems_ready")),
        "source": str(mp.get("source") or "inferred"),
    }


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

    # Cap to 40 tracks for crisp LLM reasoning within context budget
    working = playable[:40]
    remainder = playable[40:]
    id_set = {str(t["id"]) for t in working}
    track_by_id = {str(t["id"]): t for t in working}
    tech_ids = list(MIX_TECHNIQUES.keys())

    digests = [_compact_track_digest(t, i) for i, t in enumerate(working)]
    brief_clean = str(brief or "").strip() or "专业 Club 演出：自然暖场引入、调性与音色氛围丝滑过渡、中后段推向高潮并留有呼吸感"
    bpm_constraint = (
        f"全场倾向锁定恒定主速度 {float(target_bpm):.1f} BPM（±{tolerance_pct:.0f}% 容差内曲目优先聚在一起恒速混音，超容差曲目安排在开场或压轴并说明局部变速过桥）。"
        if target_bpm and float(target_bpm) >= 50.0
        else "允许速度自然平滑递进，尽量避免相邻两首出现无过渡的 BPM 断崖跳变。"
    )

    system_prompt = (
        "你是一位拥有 15 年 Pioneer XDJ-RX3 / CDJ 现场经验的顶级俱乐部音乐总监与 DJ 排歌顾问。\n"
        "你的任务是根据曲目的 BPM、Camelot 调性、电音风格、能量等级 (1-5)、音色质感 (mood) 与人声密度 (vocal_ratio)，\n"
        "为 DJ 编排一份具有叙事张力、调性和谐、音色融洽且避免人声打架的演出顺序，并给出每一处衔接的简短专业建议。\n"
        "你必须严格只返回一个 JSON 对象，字段如下：\n"
        "{\n"
        '  "set_title": "简短有力的本场演出主题名（中文）",\n'
        '  "narrative_summary": "2-3 句话概括整场 Set 的情绪曲线、调性/音色设计思路与主速度策略",\n'
        '  "ordered_track_ids": ["必须包含输入列表中全部曲目的精确 id，不遗漏、不重复"],\n'
        '  "chapters": [{"name": "章节名如 01 暗涌暖场", "start_index": 1, "end_index": 3, "vibe": "简短氛围描述"}],\n'
        '  "transitions": [\n'
        "    {\n"
        '      "from_id": "前曲 id",\n'
        '      "to_id": "后曲 id",\n'
        '      "technique_id": "从给定可选技法 id 中挑一个最合适的",\n'
        '      "commentary_zh": "1-2 句具体的 DJ 衔接操作建议（点明调性/音色/EQ/推子或人声避让技巧）",\n'
        '      "stem_tip": "none | mute_a_vocal | mute_b_vocal"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    user_prompt = (
        f"【演出风格/需求】{brief_clean}\n"
        f"【速度策略】{bpm_constraint}\n"
        f"【可选技法 technique_id 列表】{', '.join(tech_ids)}\n"
        f"【待编排曲目列表（共 {len(digests)} 首）】\n"
        f"{json.dumps(digests, ensure_ascii=False)}"
    )

    res = _call_ollama_json(system_prompt, user_prompt, model=model, base_url=base_url, timeout=140.0)
    raw = res["data"]

    # Deterministically validate & repair ordered_track_ids so NO track is ever lost or duplicated
    raw_order = raw.get("ordered_track_ids") if isinstance(raw.get("ordered_track_ids"), list) else []
    clean_order: List[str] = []
    seen = set()
    for tid in raw_order:
        s = str(tid or "").strip()
        if s in id_set and s not in seen:
            clean_order.append(s)
            seen.add(s)
    for t in working:
        s = str(t["id"])
        if s not in seen:
            clean_order.append(s)
            seen.add(s)
    # Append any tracks beyond the 40-track cap + unmatched tracks cleanly at end
    full_order_ids = clean_order + [str(t["id"]) for t in remainder]
    unmatched_ids = [str(t["id"]) for t in tracks if not t.get("file_path") and str(t["id"]) not in set(full_order_ids)]
    full_order_ids.extend(unmatched_ids)

    # Index LLM transitions by (from_id, to_id) and align strictly to clean_order pairs
    raw_trans = raw.get("transitions") if isinstance(raw.get("transitions"), list) else []
    trans_lookup: Dict[str, Dict[str, Any]] = {}
    for item in raw_trans:
        if not isinstance(item, dict):
            continue
        fid = str(item.get("from_id") or "").strip()
        tid = str(item.get("to_id") or "").strip()
        if fid and tid:
            trans_lookup[f"{fid}->{tid}"] = item

    clean_transitions: List[Dict[str, Any]] = []
    for i in range(len(clean_order) - 1):
        fid = clean_order[i]
        tid = clean_order[i + 1]
        hit = trans_lookup.get(f"{fid}->{tid}") or (raw_trans[i] if i < len(raw_trans) and isinstance(raw_trans[i], dict) else {})
        tech_id = str(hit.get("technique_id") or "").strip()
        if tech_id not in MIX_TECHNIQUES:
            tech_id = "auto"
        tech_name = MIX_TECHNIQUES[tech_id]["short_zh"] if tech_id in MIX_TECHNIQUES else "智能推荐技法"
        stem_tip = str(hit.get("stem_tip") or "none").strip()
        if stem_tip not in ("none", "mute_a_vocal", "mute_b_vocal"):
            stem_tip = "none"
        tr_a = track_by_id[fid]
        tr_b = track_by_id[tid]
        clean_transitions.append(
            {
                "index": i + 1,
                "from_id": fid,
                "to_id": tid,
                "from_label": f"{tr_a.get('artist') or ''} - {tr_a.get('title') or ''}".strip(" -"),
                "to_label": f"{tr_b.get('artist') or ''} - {tr_b.get('title') or ''}".strip(" -"),
                "technique_id": tech_id,
                "technique_name": tech_name,
                "commentary_zh": str(hit.get("commentary_zh") or "顺滑四小节对齐切入，注意监控低频互换与人声空档。").strip(),
                "stem_tip": stem_tip,
            }
        )

    chapters = []
    if isinstance(raw.get("chapters"), list):
        for ch in raw["chapters"]:
            if isinstance(ch, dict) and ch.get("name"):
                chapters.append(
                    {
                        "name": str(ch.get("name") or "").strip(),
                        "start_index": max(1, int(ch.get("start_index") or 1)),
                        "end_index": max(1, int(ch.get("end_index") or len(clean_order))),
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

    res = _call_ollama_json(system_prompt, user_prompt, model=model, base_url=base_url, timeout=90.0)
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
