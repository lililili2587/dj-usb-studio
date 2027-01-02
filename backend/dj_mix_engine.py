"""Real-DJ Transition Choreography & Style-Aware Auto-Mix Blueprint Engine (v2).

Provides 22 authentic DJ techniques grouped across 6 electronic music styles (3-4 per style),
with true Pioneer XDJ-RX3 mixer topology:
- Independent Channel Volume Faders (`ch1`, `ch2` in 0.0..1.0)
- Traditional Pitch / Tempo Fader riding (`a_rate_norm`, `b_rate_norm`: 0=natural, 1=matched, or synced ramp)
- 3-Band Isolator EQ (`low`, `mid`, `high` in -24..+6 dB)
- Bipolar Sound Color FX Filter (`filter` in -1.0 LPF .. 0 .. +1.0 HPF)
- Post-Fader Beat-Synced Echo Out (`echo` in 0.0..1.0)
- Crossfader (`xfader` in 0..1, centered at 0.5 during classic vertical channel-fader blends)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from .audio_dsp import (
    EDM_STYLE_CATALOG,
    compute_timbre_similarity,
    infer_mix_profile_from_track,
    infer_style_and_drop_from_track,
    shift_camelot_key,
)


# =====================================================================
# 22 Authentic DJ Techniques grouped across 6 EDM Styles (3-4 per style)
# =====================================================================
MIX_TECHNIQUES: Dict[str, Dict[str, Any]] = {
    # ---------- 1. HOUSE / TECH HOUSE (4 techniques) ----------
    "house_16bar_bass_swap": {
        "id": "house_16bar_bass_swap",
        "style": "house",
        "is_default": True,
        "name_zh": "16小节长混 + 低音互换",
        "short_zh": "16小节低音互换",
        "tag": "经典标配",
        "default_bars": 16,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "CH2 推子匀速推至 85% 叠轨（B 砍低音），Bar 9.1 瞬间反拧 LOW 互换底鼓，后 8 小节 CH1 推子顺滑拉下，正好落进 B 的 Drop。",
    },
    "house_ch_fader_tease": {
        "id": "house_ch_fader_tease",
        "style": "house",
        "is_default": False,
        "name_zh": "16小节 CH 推子阶梯推进 + 逐频交接",
        "short_zh": "CH推子阶梯推进",
        "tag": "精细竖推",
        "default_bars": 16,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "模拟传统 House 老手双竖推控音：CH2 先推 45% 露踩镲 → Bar 5 推 80% 换高频 → Bar 9 顶满 100% 换低音 → Bar 13 匀速拉下 CH1。",
    },
    "house_hpf_wash_out": {
        "id": "house_hpf_wash_out",
        "style": "house",
        "is_default": False,
        "name_zh": "8小节高通扫频抽离 + 鼓组接棒",
        "short_zh": "高通扫频抽离",
        "tag": "干脆利落",
        "default_bars": 8,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "快节奏 House 换歌：前 4 小节 CH2 快速推上 85% 铺律动，Bar 5.1 右拧 A 的高通滤波抽空下盘并让 B 满低音接管，CH1 利落拉到底。",
    },
    "house_vocal_drop_cut": {
        "id": "house_vocal_drop_cut",
        "style": "house",
        "is_default": False,
        "name_zh": "8小节旋律预告 + Drop 瞬间切入",
        "short_zh": "旋律预告切Drop",
        "tag": "热场提神",
        "default_bars": 8,
        "anchor_mode": "drop_align",
        "summary_zh": "将 B 对齐到 Drop 前 8 小节，前 4 小节推 CH2 至 70%（关 LOW）提前漏出 B 的标志性钩子旋律，Drop Bar 1.1 瞬间拉死 CH1 放出 B 满血底鼓！",
    },

    # ---------- 2. TECHNO / MELODIC TECHNO (4 techniques) ----------
    "techno_24bar_sculpt": {
        "id": "techno_24bar_sculpt",
        "style": "techno",
        "is_default": True,
        "name_zh": "24小节超长叠轨 + 滤波器雕塑",
        "short_zh": "24小节滤波雕塑",
        "tag": "经典标配",
        "default_bars": 24,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "CH2 带着 HPF 与砍低音缓缓推起 24 小节超长叠轨，中段平滑移交底鼓主导权，尾段 CH1 伴随高通扫频优雅抽离，舞池驱动力零断档。",
    },
    "techno_rolling_eq_trade": {
        "id": "techno_rolling_eq_trade",
        "style": "techno",
        "is_default": False,
        "name_zh": "16小节三频逐层换血 (HI→MID→LOW)",
        "short_zh": "三频逐层换血",
        "tag": "教科书叠轨",
        "default_bars": 16,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "CH1 与 CH2 同时顶到高位，每 4 小节精确替换一个频段：Bar 1–4 换 HI 擦片 → Bar 5–8 换 MID 合成器 → Bar 9–12 换 LOW 底鼓 → Bar 13–16 拉下 CH1。",
    },
    "techno_tension_hpf_drop": {
        "id": "techno_tension_hpf_drop",
        "style": "techno",
        "is_default": False,
        "name_zh": "8小节高通憋气 + 重底鼓炸回",
        "short_zh": "高通憋气炸底鼓",
        "tag": "暗黑炸场",
        "default_bars": 8,
        "anchor_mode": "drop_align",
        "summary_zh": "Techno 高潮神技：Bar 1–4 双轨叠推，Bar 5–8 把 A 的 HPF 狠拧到 65% + 挂 Echo 制造低频真空憋气感，Bar 9.1 猛拉 CH1 同时 B 底鼓满血炸回！",
    },
    "techno_tempo_ramp_ride": {
        "id": "techno_tempo_ramp_ride",
        "style": "techno",
        "is_default": False,
        "name_zh": "16小节双盘同步推速 (Tempo Ramp)",
        "short_zh": "双盘同步推速",
        "tag": "传统推速",
        "default_bars": 16,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "完整演示传统 DJ 推 Tempo 推钮的提速/变速艺术：B 先拨 Tempo 对齐 A 速度进场，混音中段双手同步推动 A/B 两根 Tempo 推钮，匀速过渡到 B 的目标 BPM！",
    },

    # ---------- 3. EDM / BIG ROOM / BASS HOUSE (4 techniques) ----------
    "edm_drop_swap": {
        "id": "edm_drop_swap",
        "style": "edm_drop",
        "is_default": True,
        "name_zh": "Build-to-Drop 换头术 (Drop Swap)",
        "short_zh": "🔥 Drop 换头术",
        "tag": "音乐节王牌",
        "default_bars": 8,
        "anchor_mode": "drop_align",
        "summary_zh": "将 B 的 Drop 前 8 小节 Build 对齐到 A 的 Build，同步推高 CH2 与 A 的高通张力，在 Drop 第 1 拍瞬间猛拉 CH1 + 顶满 CH2 炸出 B 的 Drop（A 带 Echo Out）！",
    },
    "edm_break_to_build": {
        "id": "edm_break_to_build",
        "style": "edm_drop",
        "is_default": False,
        "name_zh": "Drop 尾接 B 的 Build-Up (能量接力)",
        "short_zh": "Drop尾接Build",
        "tag": "大场面连炸",
        "default_bars": 8,
        "anchor_mode": "drop_tail_to_build",
        "summary_zh": "让 A 播完主 Drop 尾声，前 4 小节用 CH1 轻微回拉 + Echo 收尾，顺滑推起 CH2 进入 B 的 Build-Up，无缝推向下一波高潮 Drop！",
    },
    "edm_double_drop_mash": {
        "id": "edm_double_drop_mash",
        "style": "edm_drop",
        "is_default": False,
        "name_zh": "8小节双 Drop 叠打 + 瞬切底鼓",
        "short_zh": "双Drop高燃叠打",
        "tag": "Peak-Time",
        "default_bars": 8,
        "anchor_mode": "double_drop",
        "summary_zh": "把 B 的 Drop 对齐到 A 的 Drop 后半，CH1/CH2 双竖推高位叠打 4 小节制造双倍密度，Bar 5.1 瞬间换低音并拉下 CH1 让 B 独霸舞台！",
    },
    "edm_tempo_build_climb": {
        "id": "edm_tempo_build_climb",
        "style": "edm_drop",
        "is_default": False,
        "name_zh": "8小节 Build 同步推速爬坡 + 炸 Drop",
        "short_zh": "Build推速炸Drop",
        "tag": "跨速提能",
        "default_bars": 8,
        "anchor_mode": "drop_align",
        "summary_zh": "演示在 Build-Up 里手推 Tempo 推钮拉高速度的经典技巧：A 与 B 在 8 小节 Build 中同步滑向 B 的目标 BPM，Drop Bar 1.1 精准落点满血炸裂！",
    },

    # ---------- 4. TRANCE / PROGRESSIVE / MELODIC (3 techniques) ----------
    "trance_breakdown_blend": {
        "id": "trance_breakdown_blend",
        "style": "trance_prog",
        "is_default": True,
        "name_zh": "16小节 Breakdown 和声长混",
        "short_zh": "Breakdown和声长混",
        "tag": "经典标配",
        "default_bars": 16,
        "anchor_mode": "breakdown_blend",
        "summary_zh": "优先利用 A 的 Breakdown/Outro 与 B 的旋律前奏，用极柔和的 CH1/CH2 独立推子 S 曲线交织，凸显 Camelot 调性氛围与情绪流动。",
    },
    "trance_melodic_overlap": {
        "id": "trance_melodic_overlap",
        "style": "trance_prog",
        "is_default": False,
        "name_zh": "24小节超慢速双旋律叠轨",
        "short_zh": "24小节超慢叠轨",
        "tag": "专辑级质感",
        "default_bars": 24,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "24 小节极慢速竖推交叉：CH2 从 0% 匀速爬升至 100% 持续 12 小节，中段低频丝滑移交，CH1 后 12 小节如云雾般缓缓拉下。",
    },
    "trance_lpf_dive_reveal": {
        "id": "trance_lpf_dive_reveal",
        "style": "trance_prog",
        "is_default": False,
        "name_zh": "16小节低通潜行 + 滤镜渐开释放 (LPF Reveal)",
        "short_zh": "LPF潜行渐开",
        "tag": "氛围叙事",
        "default_bars": 16,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "B 带着 LPF 低通（左拧滤波器）从 CH2 温暖潜入铺底，Bar 5–12 一边把 B 的 LPF 缓缓拧回中位释放明亮主旋律，一边轻拉 CH1 退出！",
    },

    # ---------- 5. DRUM & BASS / JUNGLE (3 techniques) ----------
    "dnb_double_drop_switch": {
        "id": "dnb_double_drop_switch",
        "style": "dnb",
        "is_default": True,
        "name_zh": "16小节经典双 Drop 叠打 + 瞬切低音",
        "short_zh": "16小节双Drop叠打",
        "tag": "经典标配",
        "default_bars": 16,
        "anchor_mode": "double_drop",
        "summary_zh": "前 8 小节 CH2 推至 85%（砍 LOW + 轻 HPF）预铺碎拍，Bar 9.1 瞬间反拧低音进入 8 小节双 Drop 共鸣，尾段 HPF + Echo 抽离 CH1。",
    },
    "dnb_quick_8bar_chop": {
        "id": "dnb_quick_8bar_chop",
        "style": "dnb",
        "is_default": False,
        "name_zh": "8小节高速 CH 推子快切 (Rapid Chop)",
        "short_zh": "8小节推子快切",
        "tag": "高能快切",
        "default_bars": 8,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "适应 DnB 高速节奏的紧凑快切：前 4 小节快速拉高 CH2 预告军鼓碎拍，Bar 5.1 干脆互换低音并瞬间下拉 CH1，绝不拖泥带水。",
    },
    "dnb_echo_tease_slam": {
        "id": "dnb_echo_tease_slam",
        "style": "dnb",
        "is_default": False,
        "name_zh": "8小节高频预告 + Echo Out 砸 Drop",
        "short_zh": "Echo预告砸Drop",
        "tag": "爆发切换",
        "default_bars": 8,
        "anchor_mode": "drop_align",
        "summary_zh": "前 4 小节用 B 轻推高频制造山雨欲来之势，第 5–8 小节给 A 挂 3/4 拍 Echo + HPF 清场，Drop Bar 1.1 猛拉 CH1 全频砸入 B 的主 Drop！",
    },

    # ---------- 6. DUBSTEP / TRAP / BASS (4 techniques) ----------
    "bass_echo_drop_slam": {
        "id": "bass_echo_drop_slam",
        "style": "bass_trap",
        "is_default": True,
        "name_zh": "4小节 Echo Out + Drop 硬切",
        "short_zh": "Echo Out硬切Drop",
        "tag": "经典标配",
        "default_bars": 4,
        "anchor_mode": "echo_to_drop",
        "summary_zh": "Dubstep / Trap / 大跨速救场王牌：A 开启 3/4 拍 Echo Out + 右拧 HPF 扫空底鼓，Bar 5.1 瞬间拉死 CH1、顶满 CH2 直接砸入 B 的重低音 Drop！",
    },
    "bass_halftime_tempo_bridge": {
        "id": "bass_halftime_tempo_bridge",
        "style": "bass_trap",
        "is_default": False,
        "name_zh": "8小节 Breakdown 变速过桥 (Tempo Bridge)",
        "short_zh": "Break变速过桥",
        "tag": "大跨速神技",
        "default_bars": 8,
        "anchor_mode": "breakdown_blend",
        "summary_zh": "遇到两首 Bass 曲 BPM 有落差时：在无鼓氛围段慢推 CH2，同时手推 Tempo 推钮把速度平滑带向 B 的原生 BPM，稳稳过渡进主段！",
    },
    "bass_fakeout_double_drop": {
        "id": "bass_fakeout_double_drop",
        "style": "bass_trap",
        "is_default": False,
        "name_zh": "8小节重低音换头术 (Bass Fake-Out)",
        "short_zh": "重低音换头术",
        "tag": "核爆反转",
        "default_bars": 8,
        "anchor_mode": "drop_align",
        "summary_zh": "用 A 的 Build-Up 拉满期待，同时在最后 2 小节挂高通抽干低频，Drop 第 1 拍瞬间拉死 CH1、顶满 CH2 甩出 B 的核爆重低音 Drop！",
    },
    "bass_lpf_sub_drop": {
        "id": "bass_lpf_sub_drop",
        "style": "bass_trap",
        "is_default": False,
        "name_zh": "4小节低通潜入水下 + 瞬间炸出 (LPF Cut)",
        "short_zh": "低通沉水硬切",
        "tag": "反差冲击",
        "default_bars": 4,
        "anchor_mode": "echo_to_drop",
        "summary_zh": "A 往左狠拧 Color FX LPF 滤波器制造深沉水下闷响感，Bar 5.1 猛然拉下 CH1 并全频释放 CH2 的 B Drop，听觉反差极炸！",
    },

    # ---------- 7. DARKWAVE / COLDWAVE / SYNTH / INDIE (4 techniques) ----------
    "darkwave_vocal_mid_carve": {
        "id": "darkwave_vocal_mid_carve",
        "style": "darkwave",
        "is_default": True,
        "name_zh": "8小节人声避让 + 中频挖槽切入",
        "short_zh": "人声避让挖中频",
        "tag": "暗潮标配",
        "default_bars": 8,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "专为冷色调人声/失真吉他设计：先挖空 A 的中频 MID (-10dB) 防止双人声打架，CH2 推上 85% 铺入冰冷鼓机，Bar 5.1 换低音并顺滑撤出 CH1。",
    },
    "darkwave_cold_echo_wash": {
        "id": "darkwave_cold_echo_wash",
        "style": "darkwave",
        "is_default": False,
        "name_zh": "8小节冷氛围 Echo + 高通淡接",
        "short_zh": "冷氛围Echo淡接",
        "tag": "情绪连贯",
        "default_bars": 8,
        "anchor_mode": "breakdown_blend",
        "summary_zh": "A 挂 3/4 拍清冷回声与轻度高通渐隐，让后朋克/冷潮吉他尾音在空间里飘散，同时 CH2 缓缓推起 B 的标志性合成器或贝斯线。",
    },
    "darkwave_drum_machine_cut": {
        "id": "darkwave_drum_machine_cut",
        "style": "darkwave",
        "is_default": False,
        "name_zh": "8小节鼓机 Intro 精准叠拍切入",
        "short_zh": "鼓机Intro切入",
        "tag": "冷峻利落",
        "default_bars": 8,
        "anchor_mode": "outro_to_drop",
        "summary_zh": "锁死 B 的前奏鼓机 4 小节铺底，Bar 5.1 瞬间反拧 LOW 移交律动并果断下拉 CH1，适合节奏硬朗的 Coldwave / EBM / Synthwave。",
    },
    "darkwave_short_outro_slam": {
        "id": "darkwave_short_outro_slam",
        "style": "darkwave",
        "is_default": False,
        "name_zh": "4小节短尾奏回声收尾 + 踩拍切入",
        "short_zh": "短尾奏回声切入",
        "tag": "短尾救星",
        "default_bars": 4,
        "anchor_mode": "echo_to_drop",
        "summary_zh": "专为尾奏极短或突然收尾的独立乐队/后朋克曲目打造：末段 4 小节给 A 拉高 Echo+HPF 自然飘散，踩准第 1 拍干净切入 B！",
    },
}

# Backwards-compatible aliases from v1 technique IDs
LEGACY_TECHNIQUE_ALIASES: Dict[str, str] = {
    "phrase_bass_swap": "house_16bar_bass_swap",
    "techno_long_sculpt": "techno_24bar_sculpt",
    "drop_swap": "edm_drop_swap",
    "double_drop_switch": "dnb_double_drop_switch",
    "echo_out_drop_slam": "bass_echo_drop_slam",
    "harmonic_breakdown_blend": "trance_breakdown_blend",
    "quick_cut_8bar": "house_hpf_wash_out",
}


def get_techniques_by_style() -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {sid: [] for sid in EDM_STYLE_CATALOG}
    for tech in MIX_TECHNIQUES.values():
        sid = tech["style"]
        if sid in grouped:
            grouped[sid].append(tech)
    return grouped


def _parse_camelot(code: str) -> Optional[Tuple[int, str]]:
    m = re.match(r"^\s*(\d{1,2})\s*([ABab])\s*$", str(code or ""))
    if not m:
        return None
    n = int(m.group(1))
    if n < 1 or n > 12:
        return None
    return n, m.group(2).upper()


def _evaluate_harmony(cam_a: str, cam_b: str) -> Dict[str, Any]:
    pa = _parse_camelot(cam_a)
    pb = _parse_camelot(cam_b)
    if not pa or not pb:
        return {
            "compatible": True,
            "level": "unknown",
            "label_zh": "调性未完全识别",
            "label_en": "Key unknown",
            "suggested_semitones": 0,
        }
    na, la = pa
    nb, lb = pb
    cw = (nb - na) % 12
    ccw = (na - nb) % 12
    dist = min(cw, ccw)

    if dist == 0 and la == lb:
        return {"compatible": True, "level": "perfect", "label_zh": f"同调完美契合 ({cam_a}={cam_b})", "label_en": f"Exact Key Match ({cam_a})", "suggested_semitones": 0}
    if dist == 0 and la != lb:
        return {"compatible": True, "level": "perfect", "label_zh": f"关系大小调丝滑切换 ({cam_a}→{cam_b})", "label_en": f"Relative Major/Minor ({cam_a}→{cam_b})", "suggested_semitones": 0}
    if dist == 1 and la == lb:
        dir_txt = "顺升能量" if cw == 1 else "回落铺垫"
        return {"compatible": True, "level": "great", "label_zh": f"Camelot 相邻和谐·{dir_txt} ({cam_a}→{cam_b})", "label_en": f"Adjacent Camelot ({cam_a}→{cam_b})", "suggested_semitones": 0}
    if cw == 2 and la == lb:
        return {"compatible": True, "level": "boost", "label_zh": f"+2 能量跃升调性 ({cam_a}→{cam_b})", "label_en": f"+2 Energy Boost ({cam_a}→{cam_b})", "suggested_semitones": 0}

    best_semi = 0
    for s in (1, -1, 2, -2, 3, -3):
        sc, _ = shift_camelot_key(cam_b, s)
        ps = _parse_camelot(sc)
        if not ps:
            continue
        d2 = min((ps[0] - na) % 12, (na - ps[0]) % 12)
        if (d2 <= 1 and ps[1] == la) or (d2 == 0 and ps[1] != la):
            best_semi = s
            break

    tip_semi = f"（点 B「🎹 改调」{best_semi:+d}st 即和谐）" if best_semi else "（建议用短切或 Echo Out 避开旋律撞调）"
    return {
        "compatible": False,
        "level": "clash",
        "label_zh": f"调性跨度较大 ({cam_a}→{cam_b}){tip_semi}",
        "label_en": f"Key clash ({cam_a}→{cam_b})",
        "suggested_semitones": best_semi,
    }


def _evaluate_bpm_sync(bpm_a: float, bpm_b: float) -> Dict[str, Any]:
    a = float(bpm_a or 124.0)
    b = float(bpm_b or 124.0)
    if a < 45:
        a = 124.0
    if b < 45:
        b = a

    candidates = [
        ("direct", a / b, b / a),
        ("double_b", a / (b * 2.0), (b * 2.0) / a),
        ("half_b", a / (b * 0.5), (b * 0.5) / a),
    ]
    best_mode, rate_b_to_a, rate_a_to_b = min(candidates, key=lambda x: abs(x[1] - 1.0))
    pct_diff = round((rate_b_to_a - 1.0) * 100.0, 2)
    can_beatmatch = 0.90 <= rate_b_to_a <= 1.10
    clamped_rate_b = max(0.92, min(1.08, rate_b_to_a)) if can_beatmatch else 1.0
    clamped_rate_a_target = max(0.92, min(1.08, rate_a_to_b)) if can_beatmatch else 1.0

    if can_beatmatch:
        if abs(pct_diff) < 0.25:
            desc_zh = f"两曲同速 {a:.1f} BPM（Tempo 推钮保持 0.0%）"
        elif best_mode == "direct":
            desc_zh = f"推 B Tempo 推钮 {pct_diff:+.1f}% 对齐 {a:.1f} BPM"
        elif best_mode == "double_b":
            desc_zh = f"倍速对拍：推 B Tempo {pct_diff:+.1f}% 对齐 {a:.1f} BPM"
        else:
            desc_zh = f"半速对拍：推 B Tempo {pct_diff:+.1f}% 对齐 {a:.1f} BPM"
    else:
        desc_zh = f"速度跨度大（{a:.1f} → {b:.1f} BPM），建议 Echo Out 或 Break 过桥"

    return {
        "bpm_a": round(a, 2),
        "bpm_b": round(b, 2),
        "sync_mode": best_mode,
        "target_rate_b": round(clamped_rate_b, 4),
        "target_rate_a_ramp": round(clamped_rate_a_target, 4),
        "pct_diff": pct_diff,
        "can_beatmatch": can_beatmatch,
        "desc_zh": desc_zh,
    }


def _snap_ms_to_bar(target_ms: float, first_beat_ms: int, bar_ms: float, duration_ms: float, min_ms: float = 0.0) -> Tuple[int, int]:
    if bar_ms <= 100:
        return max(0, int(round(target_ms))), 1
    bar_idx = max(0, int(round((target_ms - first_beat_ms) / bar_ms)))
    snapped = first_beat_ms + bar_idx * bar_ms
    while snapped < min_ms:
        bar_idx += 1
        snapped = first_beat_ms + bar_idx * bar_ms
    while snapped > max(min_ms, duration_ms - bar_ms) and bar_idx > 0:
        bar_idx -= 1
        snapped = first_beat_ms + bar_idx * bar_ms
    return max(0, int(round(snapped))), bar_idx + 1


def _find_best_drop(track: Dict[str, Any], drop_profile: Dict[str, Any], prefer: str = "first") -> Optional[Dict[str, Any]]:
    drops = drop_profile.get("drops") or []
    if not drops:
        phrases = [p for p in (track.get("phrases") or []) if p.get("kind") == "chorus"]
        if not phrases:
            return None
        p = phrases[0] if prefer == "first" else phrases[-1]
        return {
            "index": 1,
            "label": p.get("label") or "Drop 1",
            "start_ms": int(p.get("start_ms") or 0),
            "end_ms": int(p.get("end_ms") or 0),
            "start_bar": int(p.get("start_bar") or 1),
            "bars": int(p.get("bars") or 16),
            "impact": float(p.get("drop_impact") or 0.6),
            "build_start_ms": int(p.get("build_start_ms") or 0),
        }
    if prefer == "main":
        return max(drops, key=lambda d: (float(d.get("impact") or 0.0), float(d.get("energy") or 0.0)))
    if prefer == "last":
        return drops[-1]
    return drops[0]


def _pick_auto_technique(
    style_a: str,
    style_b: str,
    dp_a: Dict[str, Any],
    dp_b: Dict[str, Any],
    bpm_sync: Dict[str, Any],
    harmony: Dict[str, Any],
) -> Tuple[str, str]:
    if not bpm_sync["can_beatmatch"]:
        if style_a == "darkwave" or style_b == "darkwave":
            return "darkwave_cold_echo_wash", "Darkwave / Coldwave 曲目存在较大速度跨度，自动选用「冷氛围 Echo + 高通淡接」自然过桥"
        return "bass_echo_drop_slam", "两首曲目速度跨度超过 ±10%，自动选用「Echo Out + Drop 硬切」过桥"

    primary = style_b if style_b in EDM_STYLE_CATALOG else style_a

    if primary == "edm_drop" or (style_a == "edm_drop" and float(dp_b.get("drop_impact") or 0) >= 0.52):
        if abs(bpm_sync["pct_diff"]) >= 3.0:
            return "edm_tempo_build_climb", "EDM 风格且存在速度差，推荐「Build 同步推速爬坡 + 炸 Drop」"
        return "edm_drop_swap", "检测到明显 Build → Drop 结构，推荐音乐节王牌「Build-to-Drop 换头术」"

    if primary == "dnb" or style_a == "dnb":
        return "dnb_double_drop_switch", "高速 Drum & Bass 碎拍风格，推荐「16小节双 Drop 叠打 + 瞬切低音」"

    if primary == "bass_trap" or style_a == "bass_trap":
        return "bass_echo_drop_slam", "重型 Bass / Trap 风格，避免底鼓冲突，推荐「4小节 Echo Out + Drop 硬切」"

    if primary == "darkwave" or style_a == "darkwave":
        if not harmony["compatible"]:
            return "darkwave_cold_echo_wash", "Darkwave / Coldwave 风格且调性有跨度，推荐「冷氛围 Echo + 高通淡接」保留暗黑质感不撞调"
        return "darkwave_vocal_mid_carve", "Darkwave / Post-Punk / Synth 风格，推荐「8小节人声避让 + 中频挖槽切入」防止人声吉他打架"

    if primary == "techno":
        if abs(bpm_sync["pct_diff"]) >= 2.8:
            return "techno_tempo_ramp_ride", "Techno 风格且存在速度差，推荐「16小节双盘同步推速 (Tempo Ramp)」"
        return "techno_24bar_sculpt", "Techno 持续驱动律动，推荐「24小节超长叠轨 + 滤波器雕塑」"

    if primary == "trance_prog":
        return "trance_breakdown_blend", "旋律与 Breakdown 丰富，推荐「16小节 Breakdown 和声长混」"

    if not harmony["compatible"]:
        return "house_hpf_wash_out", "House 律动但调性跨度较大，推荐「8小节高通扫频抽离」减少旋律撞调"
    return "house_16bar_bass_swap", "经典 House / Tech House 四拍结构，推荐「16小节长混 + 低音互换」"


def _build_keyframes_and_steps(
    technique: str,
    bars: int,
    harmony: Dict[str, Any],
    bpm_sync: Dict[str, Any],
    anchor_a_label: str,
    anchor_b_label: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str, str]:
    """Build keyframes with independent CH1/CH2 faders + Tempo riding + EQ + Filter + Echo.

    Returns (keyframes, coach_steps, xdj_rx3_tip, tempo_mode).
    - `tempo_mode`:
      - 'match_b_then_restore': DJ rides B's Tempo Fader during lead-in to match A, holds during mix, gently glides back after A exits.
      - 'dual_ramp': DJ rides B's Tempo Fader during lead-in to match A, then pushes BOTH A & B Tempo Faders together during mix to land on B's natural BPM!
      - 'natural': No beatmatch forced (Echo Out / Big BPM jump).
    """

    def kf(
        u: float,
        ch1: float = 1.0,
        ch2: float = 0.0,
        xfader: float = 0.5,
        a_low: float = 0.0,
        a_mid: float = 0.0,
        a_high: float = 0.0,
        a_filter: float = 0.0,
        a_echo: float = 0.0,
        b_low: float = 0.0,
        b_mid: float = 0.0,
        b_high: float = 0.0,
        b_filter: float = 0.0,
        b_echo: float = 0.0,
        ramp_t: float = 0.0,  # 0 = at A's BPM, 1 = at B's natural BPM (used when tempo_mode == 'dual_ramp')
    ) -> Dict[str, Any]:
        return {
            "u": round(u, 4),
            "bar": round(u * bars, 2),
            "ch1": round(max(0.0, min(1.0, ch1)), 4),
            "ch2": round(max(0.0, min(1.0, ch2)), 4),
            "xfader": round(max(0.0, min(1.0, xfader)), 4),
            "a_low": round(a_low, 1),
            "a_mid": round(a_mid, 1),
            "a_high": round(a_high, 1),
            "a_filter": round(a_filter, 3),
            "a_echo": round(a_echo, 3),
            "b_low": round(b_low, 1),
            "b_mid": round(b_mid, 1),
            "b_high": round(b_high, 1),
            "b_filter": round(b_filter, 3),
            "b_echo": round(b_echo, 3),
            "ramp_t": round(max(0.0, min(1.0, ramp_t)), 4),
        }

    half = max(1, bars // 2)
    q1 = max(1, bars // 4)
    q3 = max(half + 1, (bars * 3) // 4)
    pct_txt = f"{bpm_sync['pct_diff']:+.1f}%"

    # ==================== HOUSE TECHNIQUES ====================
    if technique == "house_ch_fader_tease":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-8, b_high=-4),
            kf(0.18, ch1=1.00, ch2=0.48, b_low=-24, b_mid=-5, b_high=-1),
            kf(0.28, ch1=0.98, ch2=0.78, a_high=-3, b_low=-24, b_mid=-2, b_high=0),
            kf(0.47, ch1=0.95, ch2=0.88, a_high=-6, a_mid=-3, b_low=-24, b_mid=0, b_high=0),
            kf(0.51, ch1=0.88, ch2=1.00, a_low=-24, a_mid=-5, a_high=-7, b_low=0, b_mid=0, b_high=0),
            kf(0.75, ch1=0.58, ch2=1.00, a_low=-24, a_mid=-10, a_high=-10, a_filter=0.14, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-18, a_high=-16, a_filter=0.30, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": q1, "u_start": 0.0, "u_end": 0.25, "badge": "🎚 CH2 推 48%", "title_zh": f"Bar 1–{q1}：CH2 轻推半程试探律动", "detail_zh": f"横推居中，先将 B 的 Tempo 推至 {pct_txt} 对齐，CH2 推到 48% 轻露踩镲确认相位锁死。"},
            {"start_bar": q1 + 1, "end_bar": half, "u_start": 0.25, "u_end": 0.49, "badge": "🎚 CH2 推 85%", "title_zh": f"Bar {q1 + 1}–{half}：推起 CH2 交接中高频", "detail_zh": "把 CH2 稳步推到 85%，同时略收 A 的 HI/MID 给 B 的鼓组与人声腾出清晰位置。"},
            {"start_bar": half + 1, "end_bar": q3, "u_start": 0.49, "u_end": 0.75, "badge": "⚡ 顶满 CH2 + 换 LOW", "title_zh": f"Bar {half + 1}.1：CH2 推满 100% + 低音互换", "detail_zh": "踩准 Bar 9.1 把 CH2 顶满并反拧 A/B LOW 旋钮，CH1 开始缓慢回拉至 60%。"},
            {"start_bar": q3 + 1, "end_bar": bars, "u_start": 0.75, "u_end": 1.0, "badge": "🎚 拉下 CH1", "title_zh": f"Bar {q3 + 1}–{bars}：匀速拉下 CH1 退场", "detail_zh": "在最后 4 小节把 CH1 从 60% 匀速拉到 0%，平滑交棒给 B 主段。"},
        ]
        tip = f"XDJ-RX3 实操（关横推/居中）：B 拨 Tempo {pct_txt} 对齐 → CH2 先推 50% 听踩镲 → Bar 5 推 85% → Bar 9.1 CH2 顶满同时换 LOW → 后 8 小节匀速拉下 CH1。"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "house_hpf_wash_out":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-6, b_high=-2),
            kf(0.30, ch1=1.00, ch2=0.82, b_low=-24, b_mid=0, b_high=0),
            kf(0.47, ch1=0.95, ch2=0.92, a_filter=0.14, b_low=-24, b_mid=0, b_high=0),
            kf(0.51, ch1=0.82, ch2=1.00, a_low=-24, a_filter=0.36, b_low=0, b_mid=0, b_high=0),
            kf(0.85, ch1=0.35, ch2=1.00, a_low=-24, a_mid=-10, a_filter=0.62, a_echo=0.22, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-20, a_filter=0.74, a_echo=0.25, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.49, "badge": "🎚 CH2 快推 85%", "title_zh": f"Bar 1–{half}：CH2 迅速推起铺底", "detail_zh": f"B 对速 {pct_txt} 从 {anchor_b_label} 切入，CH2 迅速推到 85%（关 LOW）迅速建立律动。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.49, "u_end": 1.0, "badge": "🎛 A HPF 扫出", "title_zh": f"Bar {half + 1}–{bars}：A 高通扫空下盘 + 拉下 CH1", "detail_zh": "Bar 5.1 顶满 CH2 释放 B 低音，同时右拧 A 的 HPF 抽空低频并顺势拉下 CH1 退场。"},
        ]
        tip = "XDJ-RX3 实操：8 小节快切——B 关 LOW 将 CH2 推至 85%，Bar 5.1 拧回 B LOW 同时右拧 A FILTER(HPF) 并果断拉下 CH1！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "house_vocal_drop_cut":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-8, b_high=-4, b_filter=0.22),
            kf(0.35, ch1=0.96, ch2=0.68, a_mid=-3, b_low=-24, b_mid=0, b_high=0, b_filter=0.12),
            kf(0.86, ch1=0.88, ch2=0.85, a_low=-12, a_mid=-6, a_filter=0.38, a_echo=0.32, b_low=-24, b_mid=1, b_high=1, b_filter=0.04),
            kf(0.95, ch1=0.00, ch2=1.00, xfader=0.85, a_low=-24, a_filter=0.65, a_echo=0.52, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
            kf(1.00, ch1=0.00, ch2=1.00, xfader=1.00, a_low=-24, a_filter=0.72, a_echo=0.40, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.45, "badge": "🎤 漏出 B 旋律", "title_zh": f"Bar 1–{half}：CH2 推 70% 提前预告旋律", "detail_zh": f"保持 CH1 推满，将 CH2 推至 70%（关 LOW、略微减 A 中频）提前漏出 B 的钩子/人声。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.45, "u_end": 0.92, "badge": "🎛 A HPF 腾空", "title_zh": f"Bar {half + 1}–{bars}：A 高通腾出空间 + 预挂回声", "detail_zh": "给 A 逐渐右拧 HPF 收掉低频并轻挂 Echo，把听众注意力完全引向 B 的钩子。"},
            {"start_bar": bars, "end_bar": bars + 1, "u_start": 0.92, "u_end": 1.0, "badge": "🔥 DROP 瞬间切", "title_zh": f"Bar {bars + 1}.1：猛拉 CH1 炸出 B 满血底鼓！", "detail_zh": "Drop 第 1 拍瞬间拉死 CH1、顶满 CH2 且 B LOW 回 0dB，无缝无缝爆场！"},
        ]
        tip = "XDJ-RX3 实操：B 选在 Drop 前 8 小节（关 LOW）推 CH2 到 70% 露出钩子，最后 2 小节轻拧 A HPF，Drop 第 1 拍猛拉 CH1 同时拧回 B LOW！"
        return kfs, steps, tip, "match_b_then_restore"

    # ==================== TECHNO TECHNIQUES ====================
    if technique == "techno_24bar_sculpt":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-10, b_high=-6, b_filter=0.38),
            kf(0.22, ch1=1.00, ch2=0.68, b_low=-22, b_mid=-4, b_high=-1, b_filter=0.22),
            kf(0.47, ch1=0.96, ch2=0.92, a_low=-4, a_mid=-2, b_low=-14, b_mid=-1, b_high=0, b_filter=0.08),
            kf(0.52, ch1=0.90, ch2=1.00, a_low=-18, a_mid=-3, a_high=-1, a_filter=0.10, b_low=-2, b_mid=0, b_high=0, b_filter=0.00),
            kf(0.75, ch1=0.65, ch2=1.00, a_low=-24, a_mid=-8, a_high=-4, a_filter=0.34, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
            kf(0.92, ch1=0.25, ch2=1.00, a_low=-24, a_mid=-15, a_high=-8, a_filter=0.58, a_echo=0.18, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_high=-24, a_filter=0.72, a_echo=0.22, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": q1, "u_start": 0.0, "u_end": 0.25, "badge": "🎚 CH2 高通潜入", "title_zh": f"Bar 1–{q1}：CH2 带 HPF 缓推至 70%", "detail_zh": f"B 拨 Tempo {pct_txt} 对齐，关 LOW + 右拧 HPF，缓推 CH2 潜入叠高频。"},
            {"start_bar": q1 + 1, "end_bar": half, "u_start": 0.25, "u_end": 0.50, "badge": "🎚 双推高位共鸣", "title_zh": f"Bar {q1 + 1}–{half}：打开 B 滤镜，CH1/CH2 双轨催眠", "detail_zh": "把 B HPF 拧回中位、CH2 推到 92%，两首歌底鼓与律动严丝合缝叠在一起。"},
            {"start_bar": half + 1, "end_bar": q3, "u_start": 0.50, "u_end": 0.75, "badge": "⚡ 平滑低音移交", "title_zh": f"Bar {half + 1}.1：顶满 CH2 + 移交底鼓重心", "detail_zh": "平滑把低频主导权交给 B，同时 CH1 缓慢回拉到 65% 并轻挂 HPF。"},
            {"start_bar": q3 + 1, "end_bar": bars, "u_start": 0.75, "u_end": 1.0, "badge": "🎛 HPF 扫出 CH1", "title_zh": f"Bar {q3 + 1}–{bars}：A 高通抽空 + 拉下 CH1", "detail_zh": "持续右拧 A 的 HPF 并把 CH1 拉到底，全程驱动力零断档。"},
        ]
        tip = f"XDJ-RX3 实操：B 先拨 Tempo {pct_txt} 对速，关 LOW + 右拧 HPF 缓推 CH2；中段归中 B HPF 并互换 LOW，最后 8 小节右拧 A HPF 同时匀速拉下 CH1。"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "techno_rolling_eq_trade":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-20, b_high=-16),
            kf(0.22, ch1=1.00, ch2=0.92, a_high=-8, b_low=-24, b_mid=-18, b_high=0),
            kf(0.47, ch1=1.00, ch2=0.96, a_high=-12, a_mid=-14, b_low=-24, b_mid=0, b_high=0),
            kf(0.52, ch1=0.94, ch2=1.00, a_low=-24, a_mid=-16, a_high=-14, b_low=0, b_mid=0, b_high=0),
            kf(0.76, ch1=0.60, ch2=1.00, a_low=-24, a_mid=-20, a_high=-18, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_high=-24, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": q1, "u_start": 0.0, "u_end": 0.25, "badge": "1️⃣ 换高频 HI", "title_zh": f"Bar 1–{q1}：CH2 推至 92%，先互换 HI 擦片", "detail_zh": "B 三段全关推起 CH2，先开 B 的 HI 并微收 A 的 HI，干净引入新节奏高频。"},
            {"start_bar": q1 + 1, "end_bar": half, "u_start": 0.25, "u_end": 0.49, "badge": "2️⃣ 换中频 MID", "title_zh": f"Bar {q1 + 1}–{half}：拧开 B MID，同步收掉 A MID", "detail_zh": "让 B 的核心 Synth/人声中频取代 A，双轨不打架、听感极度立体。"},
            {"start_bar": half + 1, "end_bar": q3, "u_start": 0.49, "u_end": 0.76, "badge": "3️⃣ 换低频 LOW", "title_zh": f"Bar {half + 1}.1：顶满 CH2 + 干脆互换 LOW", "detail_zh": "踩准 Bar 9.1 移交底鼓，至此 A 的三频全部交接给 B！"},
            {"start_bar": q3 + 1, "end_bar": bars, "u_start": 0.76, "u_end": 1.0, "badge": "4️⃣ 拉下 CH1", "title_zh": f"Bar {q3 + 1}–{bars}：顺滑拉下 CH1 结束叠轨", "detail_zh": "将 CH1 从高位平滑拉到 0%，完成教科书级三频换血。"},
        ]
        tip = "XDJ-RX3 实操：B 先把 LOW/MID/HI 全关死再把 CH2 推到 90%，然后每 4 小节严格按「先换 HI → 再换 MID → 最后换 LOW」的顺序拧旋钮，最后拉下 CH1！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "techno_tension_hpf_drop":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-8, b_high=-4, b_filter=0.30),
            kf(0.42, ch1=1.00, ch2=0.88, a_filter=0.10, b_low=-24, b_mid=0, b_high=0, b_filter=0.18),
            kf(0.88, ch1=0.92, ch2=0.95, a_low=-20, a_filter=0.66, a_echo=0.52, b_low=-24, b_mid=0, b_high=1, b_filter=0.45),
            kf(0.95, ch1=0.00, ch2=1.00, a_low=-24, a_filter=0.78, a_echo=0.60, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_filter=0.80, a_echo=0.45, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.45, "badge": "🎚 双轨叠推", "title_zh": f"Bar 1–{half}：CH2 推至 88% 叠加律动", "detail_zh": "CH1 保持 100%，CH2 推起 88% 叠加双倍打击乐密度。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.45, "u_end": 0.92, "badge": "🌪 双高通憋气", "title_zh": f"Bar {half + 1}–{bars}：狠拧高通 + Echo 制造真空", "detail_zh": "两轨同时右拧 HPF 抽空下盘底鼓，把全场的低频期待值憋到顶点！"},
            {"start_bar": bars, "end_bar": bars + 1, "u_start": 0.92, "u_end": 1.0, "badge": "💥 重底鼓炸回", "title_zh": f"Bar {bars + 1}.1：猛拉 CH1 + B 滤镜归中炸底鼓！", "detail_zh": "第 1 拍一瞬间拉死 CH1、把 B 的 HPF 归中且 LOW 回 0dB，重型底鼓轰然砸落！"},
        ]
        tip = "XDJ-RX3 实操：前 4 小节双轨叠推，后 4 小节同时右拧 A/B 的 FILTER(HPF) 抽空底鼓，第 9 小节第 1 拍左手猛拉 CH1、右手把 B FILTER 啪地拧回 12 点！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "techno_tempo_ramp_ride":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-8, b_high=-4, ramp_t=0.00),
            kf(0.25, ch1=1.00, ch2=0.80, b_low=-24, b_mid=-2, b_high=0, ramp_t=0.00),
            kf(0.48, ch1=0.95, ch2=0.92, a_low=-4, b_low=-24, b_mid=0, b_high=0, ramp_t=0.30),
            kf(0.52, ch1=0.88, ch2=1.00, a_low=-24, a_mid=-4, b_low=0, b_mid=0, b_high=0, ramp_t=0.45),
            kf(0.80, ch1=0.45, ch2=1.00, a_low=-24, a_mid=-12, a_filter=0.30, b_low=0, b_mid=0, b_high=0, ramp_t=0.85),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_filter=0.52, b_low=0, b_mid=0, b_high=0, ramp_t=1.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": q1, "u_start": 0.0, "u_end": 0.25, "badge": "🎚 先对速进场", "title_zh": f"Bar 1–{q1}：B 拨 Tempo 对齐 A ({bpm_sync['bpm_a']:.1f} BPM)", "detail_zh": f"先用 B 的 Tempo 推钮 ({pct_txt}) 精准对齐 A 的速度，推起 CH2 到 80% 稳住拍子。"},
            {"start_bar": q1 + 1, "end_bar": half, "u_start": 0.25, "u_end": 0.50, "badge": "⏩ 双手推 Tempo", "title_zh": f"Bar {q1 + 1}–{half}：双手同步推动 A/B Tempo 推钮！", "detail_zh": f"注意观察两边 Tempo 推钮同步滑动，带着全场律动平稳向 {bpm_sync['bpm_b']:.1f} BPM 迁移。"},
            {"start_bar": half + 1, "end_bar": q3, "u_start": 0.50, "u_end": 0.80, "badge": "⚡ 变速中换 LOW", "title_zh": f"Bar {half + 1}–{q3}：边推速边完成 Bass Swap", "detail_zh": "顶满 CH2 互换低音，继续把两边速度推向目标 BPM，同时开始回拉 CH1。"},
            {"start_bar": q3 + 1, "end_bar": bars, "u_start": 0.80, "u_end": 1.0, "badge": "🎯 落稳目标速", "title_zh": f"Bar {q3 + 1}–{bars}：稳稳落回 B 原速 {bpm_sync['bpm_b']:.1f} BPM", "detail_zh": "B 的 Tempo 推钮精准归零回到原速，CH1 拉到底彻底交棒！"},
        ]
        tip = f"XDJ-RX3 实操（传统 Master Tempo 推速法）：开 Master Tempo，先拉 B 的 Tempo 推钮匹配 A ({bpm_sync['bpm_a']:.1f} BPM) 进场，叠轨后开启 Sync 或双手同步慢推 Tempo 移到 {bpm_sync['bpm_b']:.1f} BPM！"
        return kfs, steps, tip, "dual_ramp"

    # ==================== EDM / BIG ROOM TECHNIQUES ====================
    if technique in ("edm_drop_swap", "bass_fakeout_double_drop"):
        is_bass = technique == "bass_fakeout_double_drop"
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, xfader=0.50, b_low=-24, b_mid=-14, b_high=-8, b_filter=0.42),
            kf(0.35, ch1=1.00, ch2=0.42, xfader=0.50, a_low=-2, a_filter=0.14, b_low=-24, b_mid=-6, b_high=-3, b_filter=0.34),
            kf(0.68, ch1=0.96, ch2=0.72, xfader=0.50, a_low=-12, a_high=1, a_filter=0.38, a_echo=0.18, b_low=-24, b_mid=-2, b_high=0, b_filter=0.22),
            kf(0.92, ch1=0.92, ch2=0.88, xfader=0.50, a_low=-20, a_mid=-3, a_high=2, a_filter=0.62, a_echo=0.50, b_low=-24, b_mid=0, b_high=1, b_filter=0.08),
            # Exact Drop Bar 1.1 explosion! Instant CH1 slam down + CH2 full up + B full bass + A Echo Out!
            kf(0.97, ch1=0.00, ch2=1.00, xfader=0.95, a_low=-24, a_mid=-18, a_high=-12, a_filter=0.74, a_echo=0.80, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
            kf(1.00, ch1=0.00, ch2=1.00, xfader=1.00, a_low=-24, a_mid=-24, a_high=-24, a_filter=0.80, a_echo=0.65, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.50, "badge": "🎚 双 Build 同步", "title_zh": f"Bar 1–{half}：对齐双 Build，CH2 缓推铺垫", "detail_zh": f"A 进入 {anchor_a_label}，B 对速 {pct_txt} 从 {anchor_b_label} 启动，CH2 推到 50%（砍低音+轻 HPF）同步攀升。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.50, "u_end": 0.94, "badge": "🎛 A 高通拉张力", "title_zh": f"Bar {half + 1}–{bars}：推高 CH2 + A 拧高通挂 Echo", "detail_zh": "CH2 推到 88%，同时把 A 的 HPF 拧到 60% 抽干低音并预挂 Echo，悬念感拉满！"},
            {"start_bar": bars, "end_bar": bars + 1, "u_start": 0.94, "u_end": 1.0, "badge": "🔥 瞬间换头炸Drop", "title_zh": f"Bar {bars + 1}.1：猛拉 CH1 + 顶满 CH2 炸出 B Drop！", "detail_zh": "Drop 第 1 拍瞬间一巴掌拉死 CH1、顶满 CH2 且 B 低音归零，A 带着回声消失，全场以为是 A 结果炸出 B！"},
        ]
        tip = f"XDJ-RX3 实操（{'核爆换头' if is_bass else '音乐节换头'}）：A 播到 Drop 前 {bars} 小节按 B Cue（Drop 前 {bars} 小节），B 关 LOW 推 CH2 至 85%，最后 4 小节给 A 右拧 HPF，Drop 第 1 拍猛拉 CH1 同时把 B LOW 归零！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "edm_break_to_build":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-18, b_mid=-8, b_high=-4, b_filter=0.18),
            kf(0.35, ch1=0.88, ch2=0.62, a_low=-8, a_filter=0.22, a_echo=0.35, b_low=-12, b_mid=-2, b_high=0, b_filter=0.08),
            kf(0.65, ch1=0.45, ch2=0.92, a_low=-20, a_mid=-10, a_filter=0.48, a_echo=0.60, b_low=-4, b_mid=0, b_high=0, b_filter=0.00),
            kf(0.90, ch1=0.08, ch2=1.00, a_low=-24, a_mid=-18, a_filter=0.65, a_echo=0.50, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_filter=0.72, a_echo=0.30, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.50, "badge": "🎚 接力切 Build", "title_zh": f"Bar 1–{half}：A Drop 尾挂 Echo，推起 CH2 进 Build", "detail_zh": f"在 A 的 {anchor_a_label} 轻拉 CH1 并开 Echo，同时把 CH2 推入 B 的 {anchor_b_label} 承接情绪。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.50, "u_end": 1.0, "badge": "🚀 推向新 Drop", "title_zh": f"Bar {half + 1}–{bars}：CH1 扫出，CH2 满血冲向 B Drop！", "detail_zh": "CH1 带着回声拉到底，B 的 Build-Up 毫无冷场直接推向下一个高潮 Drop。"},
        ]
        tip = "XDJ-RX3 实操：A 主 Drop 结束前 8 小节给 A 挂轻度 Echo，同时匀速推起 CH2 进入 B 的 Build-Up，4 小节后拉掉 CH1，让 B 的 Build 顺势炸出新 Drop！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "edm_double_drop_mash":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-6, b_high=-2),
            kf(0.18, ch1=1.00, ch2=0.90, b_low=-24, b_mid=0, b_high=0),
            kf(0.47, ch1=0.96, ch2=0.95, a_mid=-3, b_low=-24, b_mid=0, b_high=0),
            kf(0.51, ch1=0.85, ch2=1.00, a_low=-24, a_mid=-6, a_filter=0.18, b_low=0, b_mid=0, b_high=0),
            kf(0.85, ch1=0.30, ch2=1.00, a_low=-24, a_mid=-14, a_filter=0.52, a_echo=0.38, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_filter=0.68, a_echo=0.30, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.49, "badge": "🔥 双 Drop 叠打", "title_zh": f"Bar 1–{half}：CH1/CH2 双推顶高叠打主段", "detail_zh": "CH2 迅速推到 92%（关 LOW）把两首 Drop 的旋律与鼓组叠在一起制造双倍能量！"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.49, "u_end": 1.0, "badge": "⚡ 瞬切低音抽 A", "title_zh": f"Bar {half + 1}–{bars}：反拧低音 + 高通回声抽走 CH1", "detail_zh": "Bar 5.1 干脆把低音切给 B，随后给 A 拧 HPF + Echo 并快速拉下 CH1。"},
        ]
        tip = "XDJ-RX3 实操：Peak-Time 燃场——把 CH2 直接推到 90%（关 LOW）叠打 4 小节，Bar 5.1 瞬间互换 LOW，最后 4 小节拉下 CH1！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "edm_tempo_build_climb":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-12, b_high=-6, b_filter=0.32, ramp_t=0.00),
            kf(0.30, ch1=1.00, ch2=0.55, a_filter=0.14, b_low=-24, b_mid=-4, b_high=-1, b_filter=0.22, ramp_t=0.25),
            kf(0.70, ch1=0.94, ch2=0.82, a_low=-14, a_filter=0.42, a_echo=0.25, b_low=-24, b_mid=0, b_high=1, b_filter=0.10, ramp_t=0.75),
            kf(0.92, ch1=0.88, ch2=0.92, a_low=-22, a_filter=0.62, a_echo=0.52, b_low=-24, b_mid=0, b_high=1, b_filter=0.04, ramp_t=0.98),
            kf(0.97, ch1=0.00, ch2=1.00, xfader=0.95, a_low=-24, a_filter=0.76, a_echo=0.78, b_low=0, b_mid=0, b_high=0, b_filter=0.00, ramp_t=1.00),
            kf(1.00, ch1=0.00, ch2=1.00, xfader=1.00, a_low=-24, a_filter=0.80, a_echo=0.60, b_low=0, b_mid=0, b_high=0, b_filter=0.00, ramp_t=1.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.50, "badge": "⏩ Build 同步推速", "title_zh": f"Bar 1–{half}：在 Build 中双手同步推 Tempo！", "detail_zh": f"两盘从 {bpm_sync['bpm_a']:.1f} BPM 同步起步爬向 {bpm_sync['bpm_b']:.1f} BPM，CH2 推起叠加 Build 张力。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.50, "u_end": 0.94, "badge": "🎛 高通+提速冲刺", "title_zh": f"Bar {half + 1}–{bars}：速度冲到目标值 + A 高通抽空", "detail_zh": f"Tempo 推钮精准到达 B 原速 {bpm_sync['bpm_b']:.1f} BPM，A 高通拉满挂 Echo。"},
            {"start_bar": bars, "end_bar": bars + 1, "u_start": 0.94, "u_end": 1.0, "badge": "🔥 原速炸裂 Drop", "title_zh": f"Bar {bars + 1}.1：猛拉 CH1，B 原速满血炸出！", "detail_zh": "Drop 第 1 拍瞬间切满 B，既完成了跨速衔接又释放了最炸的 Drop！"},
        ]
        tip = f"XDJ-RX3 实操：开 Master Tempo + Beat Sync，双 Build 启动后在 8 小节内匀速把 Tempo 推钮从 {bpm_sync['bpm_a']:.1f} 推到 {bpm_sync['bpm_b']:.1f} BPM，Drop 第 1 拍瞬间拉下 CH1！"
        return kfs, steps, tip, "dual_ramp"

    # ==================== TRANCE / PROGRESSIVE TECHNIQUES ====================
    if technique == "trance_breakdown_blend":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-20, b_mid=-8, b_high=-5, b_filter=0.14),
            kf(0.30, ch1=0.95, ch2=0.58, a_low=-4, b_low=-16, b_mid=-2, b_high=-1, b_filter=0.05),
            kf(0.52, ch1=0.82, ch2=0.86, a_low=-14, a_mid=-3, a_high=-1, b_low=-4, b_mid=0, b_high=0, b_filter=0.00),
            kf(0.72, ch1=0.52, ch2=1.00, a_low=-22, a_mid=-7, a_high=-3, a_filter=0.10, b_low=0, b_mid=0, b_high=0),
            kf(0.92, ch1=0.16, ch2=1.00, a_low=-24, a_mid=-14, a_high=-8, a_filter=0.28, a_echo=0.22, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_high=-24, a_filter=0.38, a_echo=0.20, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.50, "badge": "🎚 CH2 柔推和声", "title_zh": f"Bar 1–{half}：CH2 缓慢推至 85% 交织旋律", "detail_zh": f"利用 A 的 {anchor_a_label} 铺垫，CH2 以柔和曲线推入 B 的 {anchor_b_label}，凸显 Camelot 和声。"},
            {"start_bar": half + 1, "end_bar": q3, "u_start": 0.50, "u_end": 0.75, "badge": "🌊 丝滑频段交接", "title_zh": f"Bar {half + 1}–{q3}：顶满 CH2 + 柔滑交接低中频", "detail_zh": "不生硬猛切，顺滑把主旋律与低频重心移交至 B，CH1 同步缓降到 50%。"},
            {"start_bar": q3 + 1, "end_bar": bars, "u_start": 0.75, "u_end": 1.0, "badge": "🎚 CH1 空气感淡出", "title_zh": f"Bar {q3 + 1}–{bars}：CH1 轻带回声缓缓淡出", "detail_zh": "CH1 匀速拉到 0% 留一丝空气感尾音，顺畅推进到 B 的情绪高潮。"},
        ]
        tip = f"XDJ-RX3 实操：确认两曲调性和谐（{harmony['label_zh'].split('（')[0]}），CH2 从 0 缓缓推至满格，中段柔和互换 LOW/MID，后半段慢慢拉下 CH1。"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "trance_melodic_overlap":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-10, b_high=-6),
            kf(0.25, ch1=1.00, ch2=0.45, b_low=-24, b_mid=-4, b_high=-2),
            kf(0.50, ch1=0.92, ch2=0.88, a_low=-10, a_mid=-2, b_low=-10, b_mid=0, b_high=0),
            kf(0.65, ch1=0.76, ch2=1.00, a_low=-22, a_mid=-6, b_low=0, b_mid=0, b_high=0),
            kf(0.85, ch1=0.35, ch2=1.00, a_low=-24, a_mid=-12, a_high=-6, a_echo=0.18, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_high=-20, a_echo=0.18, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.50, "badge": "🎚 12小节慢推 CH2", "title_zh": f"Bar 1–{half}：CH2 极慢速匀速推升", "detail_zh": "像 Progressive 现场一样耐心，用 12 小节把 CH2 从 0 推到 88%，让两首旋律长久共鸣。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.50, "u_end": 1.0, "badge": "🎚 12小节慢拉 CH1", "title_zh": f"Bar {half + 1}–{bars}：移交低音后极慢速拉下 CH1", "detail_zh": "顶满 CH2 接管低频，后半段把 CH1 如云雾般缓缓拉到底，做到听众察觉不到换歌点。"},
        ]
        tip = "XDJ-RX3 实操：Progressive 极慢长混——前一半小节专注慢推 CH2，中点柔和交叉 LOW，后一半小节专注慢拉 CH1，几乎零痕迹！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "trance_lpf_dive_reveal":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-22, b_mid=-4, b_high=0, b_filter=-0.68),
            kf(0.25, ch1=1.00, ch2=0.82, b_low=-18, b_mid=0, b_high=0, b_filter=-0.54),
            kf(0.50, ch1=0.90, ch2=0.96, a_low=-16, a_mid=-3, a_filter=0.14, b_low=-2, b_mid=0, b_high=0, b_filter=-0.26),
            kf(0.75, ch1=0.52, ch2=1.00, a_low=-24, a_mid=-10, a_filter=0.32, b_low=0, b_mid=0, b_high=0, b_filter=-0.04),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_filter=0.46, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": q1, "u_start": 0.0, "u_end": 0.25, "badge": "🌊 B 低通潜入", "title_zh": f"Bar 1–{q1}：B 左拧 LPF 低通，CH2 推至 82%", "detail_zh": "给 B 左拧 Color FX LPF 滤掉刺耳高频，让 B 温暖厚实地潜伏进场。"},
            {"start_bar": q1 + 1, "end_bar": q3, "u_start": 0.25, "u_end": 0.75, "badge": "☀️ 滤镜渐开释放", "title_zh": f"Bar {q1 + 1}–{q3}：把 B LPF 缓缓拧回 12 点释放主旋律！", "detail_zh": "一边把 B 的滤波器顺时针拧回中位、打开明亮全频，一边移交低音并回拉 CH1。"},
            {"start_bar": q3 + 1, "end_bar": bars, "u_start": 0.75, "u_end": 1.0, "badge": "🎚 CH1 收尾退场", "title_zh": f"Bar {q3 + 1}–{bars}：B 全频绽放，CH1 顺滑拉到底", "detail_zh": "A 轻微高通拉下 CH1，听觉上像是从水底缓缓浮出水面般通透。"},
        ]
        tip = "XDJ-RX3 实操：进场前先把 B 的 Color FX FILTER 左拧到 9 点钟（LPF），推起 CH2 到 85%，然后用 8 小节匀速顺时针把 B FILTER 拧回 12 点，同时拉下 CH1！"
        return kfs, steps, tip, "match_b_then_restore"

    # ==================== DRUM & BASS TECHNIQUES ====================
    if technique == "dnb_double_drop_switch":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-8, b_high=-2, b_filter=0.36),
            kf(0.45, ch1=1.00, ch2=0.88, b_low=-24, b_mid=-1, b_high=0, b_filter=0.16),
            kf(0.50, ch1=0.92, ch2=1.00, a_low=-24, a_mid=-2, a_high=0, a_filter=0.12, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
            kf(0.78, ch1=0.82, ch2=1.00, a_low=-24, a_mid=-5, a_high=-1, a_filter=0.22, b_low=0, b_mid=0, b_high=0),
            kf(0.94, ch1=0.22, ch2=1.00, a_low=-24, a_mid=-16, a_high=-8, a_filter=0.58, a_echo=0.45, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_high=-24, a_filter=0.72, a_echo=0.38, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.48, "badge": "🥁 CH2 预铺碎拍", "title_zh": f"Bar 1–{half}：CH2 推至 88% 预铺 B 高频碎拍", "detail_zh": f"B 对速 {pct_txt}，关 LOW + 轻 HPF 推起 CH2 预告高速鼓组。"},
            {"start_bar": half + 1, "end_bar": q3, "u_start": 0.48, "u_end": 0.80, "badge": "🔥 双 Drop 叠打", "title_zh": f"Bar {half + 1}–{q3}：顶满 CH2 + 瞬切低音双 Drop 轰炸！", "detail_zh": "Bar 9.1 瞬间反拧低音，CH1/CH2 同时高位共鸣叠打 8 小节，能量拉满！"},
            {"start_bar": q3 + 1, "end_bar": bars, "u_start": 0.80, "u_end": 1.0, "badge": "🎚 Echo 抽拉 CH1", "title_zh": f"Bar {q3 + 1}–{bars}：高通 + 回声果断拉下 CH1", "detail_zh": "迅速拉高 A 的 HPF 带短 Echo 并把 CH1 拉到底。"},
        ]
        tip = f"XDJ-RX3 实操：DnB 保持 Tempo 锁死，前 {half} 小节 CH2 推至 85% 只露高频，Bar {half + 1}.1 瞬间反拧 LOW 双轨叠打，尾段拉死 CH1！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "dnb_quick_8bar_chop":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-4, b_high=0),
            kf(0.45, ch1=1.00, ch2=0.92, b_low=-24, b_mid=0, b_high=0),
            kf(0.50, ch1=0.35, ch2=1.00, a_low=-24, a_mid=-10, a_filter=0.32, b_low=0, b_mid=0, b_high=0),
            kf(0.85, ch1=0.05, ch2=1.00, a_low=-24, a_mid=-18, a_filter=0.58, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_filter=0.70, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.48, "badge": "🎚 CH2 快推 92%", "title_zh": f"Bar 1–{half}：4 小节快推 CH2 预告碎拍", "detail_zh": "高速切歌不拖沓，4 小节内迅速把 CH2 推到 92%（关 LOW）。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.48, "u_end": 1.0, "badge": "✂️ 瞬间砍 CH1", "title_zh": f"Bar {half + 1}–{bars}：反拧低音 + 干脆拉下 CH1", "detail_zh": "Bar 5.1 瞬间把低音和主导权交给 B，迅速砍掉 CH1 保持高速律动冲击力。"},
        ]
        tip = "XDJ-RX3 实操：8 小节 DnB 快切——CH2 快速推 90%（关 LOW），第 5 小节第 1 拍瞬间换 LOW 并一把拉下 CH1！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "dnb_echo_tease_slam":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-14, b_high=-4, b_filter=0.45),
            kf(0.45, ch1=1.00, ch2=0.55, a_echo=0.15, b_low=-24, b_mid=-8, b_high=0, b_filter=0.36),
            kf(0.88, ch1=0.88, ch2=0.72, a_low=-18, a_filter=0.58, a_echo=0.75, b_low=-24, b_mid=-2, b_high=1, b_filter=0.18),
            kf(0.95, ch1=0.00, ch2=1.00, xfader=0.95, a_low=-24, a_filter=0.76, a_echo=0.82, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
            kf(1.00, ch1=0.00, ch2=1.00, xfader=1.00, a_low=-24, a_filter=0.80, a_echo=0.60, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.50, "badge": "🎚 高频预告", "title_zh": f"Bar 1–{half}：CH2 轻推 55% 预告 B 碎拍", "detail_zh": "B 带高通与砍低音轻轻切入预告，营造山雨欲来的高速氛围。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.50, "u_end": 0.93, "badge": "🌪 A Echo 清场", "title_zh": f"Bar {half + 1}–{bars}：A 开 3/4 拍 Echo + 高通清场", "detail_zh": "A 推高 Echo 与 HPF 扫出空间，准备迎接 B 的主 Drop。"},
            {"start_bar": bars, "end_bar": bars + 1, "u_start": 0.93, "u_end": 1.0, "badge": "💥 砸入 B Drop", "title_zh": f"Bar {bars + 1}.1：拉死 CH1 满血砸入 B Drop！", "detail_zh": "Drop 第 1 拍瞬间拉死 CH1、顶满 CH2，B 重低音满血轰出！"},
        ]
        tip = "XDJ-RX3 实操：前 4 小节 B 轻露高频预告，后 4 小节给 A 开 Beat FX ECHO(3/4) + 右拧 HPF，Drop 拍点瞬间拉死 CH1 顶满 CH2！"
        return kfs, steps, tip, "match_b_then_restore"

    # ==================== DUBSTEP / TRAP / BASS TECHNIQUES ====================
    if technique == "bass_echo_drop_slam":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, xfader=0.50, a_echo=0.00),
            kf(0.35, ch1=1.00, ch2=0.00, xfader=0.50, a_low=-4, a_filter=0.18, a_echo=0.48),
            kf(0.76, ch1=0.88, ch2=0.00, xfader=0.50, a_low=-18, a_mid=-4, a_filter=0.52, a_echo=0.84),
            kf(0.90, ch1=0.00, ch2=1.00, xfader=0.95, a_low=-24, a_mid=-18, a_filter=0.72, a_echo=0.88, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, xfader=1.00, a_low=-24, a_mid=-24, a_filter=0.78, a_echo=0.65, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": max(1, bars - 2), "u_start": 0.0, "u_end": 0.45, "badge": "🔊 开启 3/4 Echo", "title_zh": f"Bar 1–{max(1, bars - 2)}：A 开 3/4 拍 Echo Out", "detail_zh": f"在 A 的 {anchor_a_label} 开启节拍回声，准备干净退出不撞鼓。"},
            {"start_bar": max(2, bars - 1), "end_bar": bars, "u_start": 0.45, "u_end": 0.88, "badge": "🎛 高通扫空底鼓", "title_zh": f"Bar {max(2, bars - 1)}–{bars}：A 右拧 HPF 留回声尾音", "detail_zh": "把 A 推入高通回声，彻底清空下盘为重型 Drop 或跨速切换腾出空间。"},
            {"start_bar": bars, "end_bar": bars + 1, "u_start": 0.88, "u_end": 1.0, "badge": "💥 硬切砸入 Drop", "title_zh": f"Bar {bars + 1}.1：猛拉 CH1 + 顶满 CH2 砸入 B！", "detail_zh": f"踩准 Bar 1.1 瞬间拉死 CH1、顶满 CH2 切入 B 的 {anchor_b_label}，全频核爆！"},
        ]
        tip = "XDJ-RX3 实操：Beat FX 选 ECHO(3/4 拍)，A 播到尾声开 FX 并右拧 HPF，下一小节第 1 拍猛拉 CH1 同时按 B Hot Cue 硬切顶满 CH2！"
        return kfs, steps, tip, "natural" if not bpm_sync["can_beatmatch"] else "match_b_then_restore"

    if technique == "bass_halftime_tempo_bridge":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-18, b_mid=-8, b_high=-4, a_echo=0.12, ramp_t=0.00),
            kf(0.35, ch1=0.82, ch2=0.65, a_low=-12, a_filter=0.22, a_echo=0.36, b_low=-10, b_mid=-2, b_high=0, ramp_t=0.38),
            kf(0.70, ch1=0.38, ch2=0.95, a_low=-22, a_mid=-10, a_filter=0.45, a_echo=0.48, b_low=-2, b_mid=0, b_high=0, ramp_t=0.82),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_filter=0.60, a_echo=0.30, b_low=0, b_mid=0, b_high=0, ramp_t=1.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.50, "badge": "⏩ Break 推速过桥", "title_zh": f"Bar 1–{half}：在无鼓段慢推 CH2 + 滑动 Tempo", "detail_zh": f"利用 Breakdown 无重底鼓的窗口，CH2 缓推至 75%，同时推动 Tempo 从 {bpm_sync['bpm_a']:.1f} 过渡向 {bpm_sync['bpm_b']:.1f} BPM。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.50, "u_end": 1.0, "badge": "🎚 拉下 CH1 落稳", "title_zh": f"Bar {half + 1}–{bars}：抵达目标 BPM，CH1 淡出退场", "detail_zh": "CH2 推满 100% 且 Tempo 精准落回 B 原速，稳稳迎接 B 的重型主段。"},
        ]
        tip = f"XDJ-RX3 实操（无鼓段变速）：在 A 的 Breakdown 里推起 CH2，顺势把 Tempo 推钮从 {bpm_sync['bpm_a']:.1f} 平滑拨向 {bpm_sync['bpm_b']:.1f} BPM，听众几乎听不出变速！"
        return kfs, steps, tip, "dual_ramp"

    if technique == "bass_lpf_sub_drop":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, xfader=0.50, a_filter=0.00),
            kf(0.40, ch1=1.00, ch2=0.00, xfader=0.50, a_filter=-0.42),
            kf(0.84, ch1=0.92, ch2=0.00, xfader=0.50, a_filter=-0.78, a_echo=0.30),
            kf(0.90, ch1=0.00, ch2=1.00, xfader=0.95, a_filter=-0.85, a_echo=0.45, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
            kf(1.00, ch1=0.00, ch2=1.00, xfader=1.00, a_filter=-0.85, a_echo=0.25, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": bars, "u_start": 0.0, "u_end": 0.88, "badge": "🌊 A 低通沉水", "title_zh": f"Bar 1–{bars}：左拧 A LPF 潜入水下闷响", "detail_zh": "把 A 的 Color FX FILTER 狠狠往左拧（LPF 低通），制造强烈的深海憋闷压迫感。"},
            {"start_bar": bars, "end_bar": bars + 1, "u_start": 0.88, "u_end": 1.0, "badge": "💥 豁然炸出 B Drop", "title_zh": f"Bar {bars + 1}.1：猛拉 CH1 + 全频顶满 CH2！", "detail_zh": "Bar 5.1 瞬间拉死闷响的 CH1、放出全频通透的 B Drop，极致反差感瞬间炸场！"},
        ]
        tip = "XDJ-RX3 实操：A 播到最后 4 小节把 Color FX FILTER 匀速左拧到 8 点钟（LPF 闷声），下一小节第 1 拍猛拉 CH1 同时顶满 CH2 炸出 B！"
        return kfs, steps, tip, "natural" if not bpm_sync["can_beatmatch"] else "match_b_then_restore"

    # ==================== DARKWAVE / COLDWAVE / SYNTH TECHNIQUES ====================
    if technique == "darkwave_vocal_mid_carve":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-8, b_high=-2),
            kf(0.28, ch1=0.96, ch2=0.72, a_mid=-8, b_low=-24, b_mid=-2, b_high=0),
            kf(0.47, ch1=0.92, ch2=0.88, a_mid=-11, a_high=-2, b_low=-24, b_mid=0, b_high=0),
            kf(0.51, ch1=0.80, ch2=1.00, a_low=-24, a_mid=-13, a_high=-4, a_filter=0.14, b_low=0, b_mid=0, b_high=0),
            kf(0.82, ch1=0.32, ch2=1.00, a_low=-24, a_mid=-18, a_high=-10, a_filter=0.36, a_echo=0.22, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_high=-18, a_filter=0.50, a_echo=0.24, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.49, "badge": "🎚 挖 A 中频让位", "title_zh": f"Bar 1–{half}：先收 A 的 MID (-10dB)，CH2 推上 88%", "detail_zh": f"冷潮/后朋克最怕人声与吉他打架：先把 A 的中频挖空让路，B 对速 {pct_txt} 关 LOW 铺入鼓机。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.49, "u_end": 1.0, "badge": "⚡ 换低音 + 轻回声撤 A", "title_zh": f"Bar {half + 1}–{bars}：反拧 LOW，A 带微回声顺滑退场", "detail_zh": "顶满 CH2 交接贝斯低音，CH1 带着一缕清冷回声拉到底，情绪零割裂。"},
        ]
        tip = f"XDJ-RX3 实操（暗潮防人声打架）：先把 A 的 MID 旋钮左拧到 9 点钟挖出中频槽，B 关 LOW 推 CH2 到 85%，Bar {half + 1}.1 互换 LOW 并匀速拉下 CH1！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "darkwave_cold_echo_wash":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, a_echo=0.10, b_low=-18, b_mid=-6, b_high=-4, b_filter=0.16),
            kf(0.35, ch1=0.84, ch2=0.58, a_low=-10, a_mid=-6, a_filter=0.28, a_echo=0.46, b_low=-12, b_mid=-1, b_high=0, b_filter=0.06),
            kf(0.68, ch1=0.42, ch2=0.92, a_low=-22, a_mid=-14, a_filter=0.52, a_echo=0.68, b_low=-2, b_mid=0, b_high=0, b_filter=0.00),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_filter=0.66, a_echo=0.48, b_low=0, b_mid=0, b_high=0, b_filter=0.00),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.50, "badge": "🌫 冷回声铺氛围", "title_zh": f"Bar 1–{half}：A 挂清冷 Echo + 轻 HPF，CH2 缓推 60%", "detail_zh": "让 A 的合成器/冷吉他拉出空间尾音，CH2 轻推带出 B 的标志性暗黑动机。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.50, "u_end": 1.0, "badge": "🎚 顶满 CH2 飘散 CH1", "title_zh": f"Bar {half + 1}–{bars}：A 溶入高通回声，B 全频接管", "detail_zh": "即使两首歌速度或调性略异，也能用空间雾感丝滑衔接。"},
        ]
        tip = "XDJ-RX3 实操：Beat FX 选 ECHO(3/4 拍) 轻开 11 点钟，A 轻拧 HPF 并缓拉 CH1，同时匀速推起 CH2，用空间感无缝过桥！"
        return kfs, steps, tip, "match_b_then_restore" if bpm_sync["can_beatmatch"] else "natural"

    if technique == "darkwave_drum_machine_cut":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-4, b_high=0),
            kf(0.45, ch1=0.98, ch2=0.90, a_mid=-4, b_low=-24, b_mid=0, b_high=0),
            kf(0.50, ch1=0.38, ch2=1.00, a_low=-24, a_mid=-12, a_filter=0.28, b_low=0, b_mid=0, b_high=0),
            kf(0.85, ch1=0.08, ch2=1.00, a_low=-24, a_mid=-20, a_filter=0.52, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-24, a_filter=0.64, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.48, "badge": "🥁 鼓机 Intro 叠拍", "title_zh": f"Bar 1–{half}：CH2 快推至 90% 叠入冰冷鼓机", "detail_zh": f"B 锁拍从 {anchor_b_label} 切入，只露干净鼓点预告节奏切换。"},
            {"start_bar": half + 1, "end_bar": bars, "u_start": 0.48, "u_end": 1.0, "badge": "✂️ 干脆换低音拉 CH1", "title_zh": f"Bar {half + 1}–{bars}：瞬间反拧 LOW + 果断拉下 CH1", "detail_zh": "冷峻利落不拖泥带水，完整保留 Coldwave / EBM 工业节奏感。"},
        ]
        tip = "XDJ-RX3 实操：B 从鼓机前奏（关 LOW）推 CH2 到 90% 叠 4 小节，Bar 5.1 瞬间互换 LOW 并果断拉下 CH1！"
        return kfs, steps, tip, "match_b_then_restore"

    if technique == "darkwave_short_outro_slam":
        kfs = [
            kf(0.00, ch1=1.00, ch2=0.00, a_echo=0.12),
            kf(0.40, ch1=0.96, ch2=0.00, a_low=-8, a_filter=0.25, a_echo=0.52),
            kf(0.84, ch1=0.82, ch2=0.00, a_low=-20, a_filter=0.56, a_echo=0.84),
            kf(0.90, ch1=0.00, ch2=1.00, xfader=0.95, a_low=-24, a_filter=0.72, a_echo=0.82, b_low=0, b_mid=0, b_high=0),
            kf(1.00, ch1=0.00, ch2=1.00, xfader=1.00, a_low=-24, a_filter=0.78, a_echo=0.55, b_low=0, b_mid=0, b_high=0),
        ]
        steps = [
            {"start_bar": 1, "end_bar": bars, "u_start": 0.0, "u_end": 0.88, "badge": "🔊 短尾回声延展", "title_zh": f"Bar 1–{bars}：A 末段拉高 Echo + HPF 延展尾音", "detail_zh": "解决后朋克/乐队曲目尾奏太短的痛点：用 3/4 拍回声自然兜住结尾空白。"},
            {"start_bar": bars, "end_bar": bars + 1, "u_start": 0.88, "u_end": 1.0, "badge": "⚡ 踩拍干净切 B", "title_zh": f"Bar {bars + 1}.1：拉死 CH1、顶满 CH2 切入 B！", "detail_zh": "踩准 Bar 1.1 第 1 拍干净切入下一首，绝不冷场断档。"},
        ]
        tip = "XDJ-RX3 实操（短尾奏救星）：曲尾最后 4 小节给 A 开 Beat FX ECHO(3/4) + 右拧 HPF，回声飘起时直接拉死 CH1 按 B Cue 切入！"
        return kfs, steps, tip, "natural" if not bpm_sync["can_beatmatch"] else "match_b_then_restore"

    # ==================== DEFAULT: HOUSE 16-BAR BASS SWAP ====================
    kfs = [
        kf(0.00, ch1=1.00, ch2=0.00, b_low=-24, b_mid=-8, b_high=-4, b_filter=0.10),
        kf(0.25, ch1=1.00, ch2=0.72, b_low=-24, b_mid=-2, b_high=0, b_filter=0.00),
        kf(0.47, ch1=0.98, ch2=0.88, a_mid=-2, b_low=-24, b_mid=0, b_high=0, b_filter=0.00),
        kf(0.51, ch1=0.90, ch2=1.00, a_low=-24, a_mid=-4, a_high=-1, a_filter=0.05, b_low=0, b_mid=0, b_high=0),
        kf(0.76, ch1=0.52, ch2=1.00, a_low=-24, a_mid=-9, a_high=-5, a_filter=0.22, b_low=0, b_mid=0, b_high=0),
        kf(1.00, ch1=0.00, ch2=1.00, a_low=-24, a_mid=-22, a_high=-14, a_filter=0.45, b_low=0, b_mid=0, b_high=0),
    ]
    steps = [
        {"start_bar": 1, "end_bar": half, "u_start": 0.0, "u_end": 0.49, "badge": "🎚 CH2 推至 88%", "title_zh": f"Bar 1–{half}：B 拨 Tempo 对速，CH2 匀速推至 88%", "detail_zh": f"横推居中，CH1 保持 100%，B 先关 LOW，CH2 从 0% 匀速推到 88% 铺底律动。"},
        {"start_bar": half + 1, "end_bar": half + 2, "u_start": 0.49, "u_end": 0.62, "badge": "⚡ 顶满 CH2 + 换 LOW", "title_zh": f"Bar {half + 1}.1：CH2 推满 100% + 核心低音互换！", "detail_zh": "踩准 Bar 9.1 第 1 拍，顶满 CH2 的同时瞬间把 A LOW 切死、B LOW 归零，无缝移交底鼓重心。"},
        {"start_bar": half + 3, "end_bar": bars, "u_start": 0.62, "u_end": 1.0, "badge": "🎚 CH1 顺滑拉下", "title_zh": f"Bar {half + 3}–{bars}：匀速拉下 CH1 + 轻扫 HPF 退场", "detail_zh": "CH1 从 90% 匀速拉到 0% 并略加 HPF，第 17 小节正好落进 B 的主段/Drop！"},
    ]
    tip = f"XDJ-RX3 实操（传统双竖推）：横推居中，B 拨 Tempo {pct_txt} 对齐，关 B LOW 将 CH2 推到 85%，Bar {half + 1}.1 顶满 CH2 并瞬间互换 LOW，最后匀速拉下 CH1！"
    return kfs, steps, tip, "match_b_then_restore"


def _optimize_mix_window(
    track_a: Dict[str, Any],
    track_b: Dict[str, Any],
    transition_bars: int,
    anchor_mode: str,
    bar_ms_a: float,
    bar_ms_b: float,
    first_a_ms: int,
    first_b_ms: int,
    dur_a_ms: float,
    dur_b_ms: float,
    harmony: Dict[str, Any],
    default_a_ms: int,
    default_b_ms: int,
    default_bar_a: int,
    default_bar_b: int,
) -> Dict[str, Any]:
    """Plan A Sliding-Window Dual-Track Mix-Zone Optimizer.

    Evaluates overlapping 4-bar blocks of Track A (Mix-Out) and Track B (Mix-In)
    using HPSS vocal activity, percussive kick presence, melodic density, and 5D timbre similarity.
    Minimizes vocal-on-vocal clash while preserving clean dancefloor groove & musical phrasing.
    """
    mp_a = infer_mix_profile_from_track(track_a)
    mp_b = infer_mix_profile_from_track(track_b)
    bars_a = mp_a.get("bars") or []
    bars_b = mp_b.get("bars") or []
    timbre_sim, timbre_lbl = compute_timbre_similarity(mp_a, mp_b)
    mood_a = str((mp_a.get("timbre") or {}).get("mood_tag") or "均衡")
    mood_b = str((mp_b.get("timbre") or {}).get("mood_tag") or "均衡")

    k_blocks = max(1, int(round(transition_bars / 4.0)))
    key_ok = bool(harmony.get("compatible", True))

    def _eval_pair(idx_a: int, idx_b: int) -> Tuple[float, float, float]:
        """Return (score, vocal_clash_0_1, melody_clash_0_1) for overlapping k_blocks."""
        if not bars_a or not bars_b:
            return 75.0, 0.0, 0.0
        v_clash_sum = 0.0
        m_clash_sum = 0.0
        w_sum = 0.0
        groove_ok_cnt = 0
        # Weight middle of blend heaviest where CH1 and CH2 are both loud
        for j in range(k_blocks):
            ba = bars_a[min(len(bars_a) - 1, idx_a + j)]
            bb = bars_b[min(len(bars_b) - 1, idx_b + j)]
            u = (j + 0.5) / max(1, k_blocks)
            blend_w = 0.65 + 0.70 * (1.0 - abs(2.0 * u - 1.0))  # peak 1.35 at center
            va = float(ba.get("vocal") or 0.0)
            vb = float(bb.get("vocal") or 0.0)
            ma = float(ba.get("melody") or 0.0)
            mb = float(bb.get("melody") or 0.0)
            ka = float(ba.get("kick") or 0.5)
            kb = float(bb.get("kick") or 0.5)

            v_clash_sum += (va * vb) * blend_w
            m_clash_sum += (ma * mb) * blend_w
            w_sum += blend_w
            if max(ka, kb) >= 0.42:
                groove_ok_cnt += 1

        v_clash = min(1.0, v_clash_sum / max(1e-6, w_sum))
        m_clash = min(1.0, m_clash_sum / max(1e-6, w_sum))

        # Vocal handoff gold bonus: A vocal quiet in 2nd half & B vocal quiet in 1st half, then B blooms!
        b_first_v = float(bars_b[min(len(bars_b) - 1, idx_b)].get("vocal") or 0.0)
        a_last_v = float(bars_a[min(len(bars_a) - 1, idx_a + k_blocks - 1)].get("vocal") or 0.0)
        b_after_v = float(bars_b[min(len(bars_b) - 1, idx_b + k_blocks)].get("vocal") or 0.0) if (idx_b + k_blocks) < len(bars_b) else 0.0
        handoff_bonus = 0.0
        if b_first_v < 0.36 and a_last_v < 0.38:
            handoff_bonus += 10.0
        if b_first_v < 0.36 and b_after_v >= 0.46:
            handoff_bonus += 6.0  # B starts singing right as A exits!

        groove_ratio = groove_ok_cnt / max(1, k_blocks)
        groove_bonus = 0.0 if anchor_mode == "breakdown_blend" else (groove_ratio * 8.0)

        score = 88.0 - (v_clash * 68.0) - (m_clash * (10.0 if key_ok else 32.0)) + handoff_bonus + groove_bonus
        return score, v_clash, m_clash

    # Map default anchor ms to nearest 4-bar block index
    def_idx_a = max(0, min(max(0, len(bars_a) - k_blocks), int(round((default_bar_a - 1) / 4.0)))) if bars_a else 0
    def_idx_b = max(0, min(max(0, len(bars_b) - k_blocks), int(round((default_bar_b - 1) / 4.0)))) if bars_b else 0

    base_score, base_vc, base_mc = _eval_pair(def_idx_a, def_idx_b)
    best_idx_a, best_idx_b = def_idx_a, def_idx_b
    best_score, best_vc, best_mc = base_score, base_vc, base_mc
    shifted = False

    # Allow intelligent sliding-window shift for phrasing blends (keep Drop-Align / Echo-Slam pinned to Drop!)
    allow_shift = anchor_mode in ("outro_to_drop", "breakdown_blend", "double_drop") and len(bars_a) > k_blocks + 1 and len(bars_b) > k_blocks + 1
    if allow_shift:
        # Search candidate Mix-Out blocks in back 50% of A, Mix-In blocks in front 45% of B
        min_a = max(0, int(len(bars_a) * 0.48))
        max_a = max(min_a, len(bars_a) - k_blocks)
        max_b = max(0, min(len(bars_b) - k_blocks, int(len(bars_b) * 0.45)))

        # Only consider candidates aligned to 4-bar boundaries; add slight anchor proximity bias
        for ia in range(min_a, max_a + 1):
            for ib in range(0, max_b + 1):
                sc, vc, mc = _eval_pair(ia, ib)
                # Gentle proximity reward to natural anchor so we only shift when truly cleaner!
                dist_pen = min(8.0, abs(ia - def_idx_a) * 1.1 + abs(ib - def_idx_b) * 1.1)
                adj = sc - dist_pen
                if adj > (best_score + 6.5 if not shifted else best_score):
                    best_score = adj
                    best_idx_a, best_idx_b = ia, ib
                    best_vc, best_mc = vc, mc
                    shifted = (ia != def_idx_a or ib != def_idx_b)

    if shifted and bars_a and bars_b:
        opt_a_ms = int(bars_a[best_idx_a]["start_ms"])
        opt_bar_a = int(bars_a[best_idx_a]["start_bar"])
        opt_b_ms = int(bars_b[best_idx_b]["start_ms"])
        opt_bar_b = int(bars_b[best_idx_b]["start_bar"])
        # Keep safe margins
        opt_a_ms = max(first_a_ms, min(int(dur_a_ms - transition_bars * bar_ms_a - 500), opt_a_ms))
        opt_b_ms = max(first_b_ms, min(int(dur_b_ms - transition_bars * bar_ms_b - 500), opt_b_ms))
    else:
        opt_a_ms, opt_bar_a = default_a_ms, default_bar_a
        opt_b_ms, opt_bar_b = default_b_ms, default_bar_b

    vocal_clash_pct = int(round(best_vc * 100.0))
    melody_clash_pct = int(round(best_mc * 100.0))
    # Overall mix quality combines vocal safety + harmony + timbre similarity
    mix_quality = int(round(
        max(25.0, min(99.0, 0.45 * (100.0 - vocal_clash_pct) + 0.30 * (95.0 if key_ok else 58.0) + 0.25 * timbre_sim))
    ))

    if vocal_clash_pct <= 14:
        vocal_status_zh = f"零人声打架 ({vocal_clash_pct}%)"
        vocal_level = "ok"
    elif vocal_clash_pct <= 36:
        vocal_status_zh = f"轻度人声重叠 ({vocal_clash_pct}%)，建议微收 A 中频"
        vocal_level = "warn"
    else:
        vocal_status_zh = f"人声重叠较高 ({vocal_clash_pct}%)，强烈建议用中频挖槽或 Echo Out"
        vocal_level = "clash"

    if shifted:
        summary_zh = f"✨ 滑窗防撞优化：已将接点微调至 A Bar {opt_bar_a} → B Bar {opt_bar_b}（{vocal_status_zh} · {mood_a}→{mood_b} {timbre_lbl}）"
    else:
        summary_zh = f"🎯 叠轨声学评估：{vocal_status_zh} · {mood_a}→{mood_b} · {timbre_lbl}"

    return {
        "mix_start_a_ms": opt_a_ms,
        "bar_a": opt_bar_a,
        "cue_in_b_ms": opt_b_ms,
        "bar_b": opt_bar_b,
        "shifted": shifted,
        "vocal_clash_pct": vocal_clash_pct,
        "vocal_level": vocal_level,
        "vocal_status_zh": vocal_status_zh,
        "melody_clash_pct": melody_clash_pct,
        "timbre_similarity_pct": timbre_sim,
        "timbre_label_zh": timbre_lbl,
        "mood_a": mood_a,
        "mood_b": mood_b,
        "mix_quality_score": mix_quality,
        "summary_zh": summary_zh,
        "profile_source": mp_a.get("source") or "inferred",
    }


def _best_rate_to_target(raw_bpm: float, target_bpm: float) -> Tuple[float, float, str, bool]:
    b = max(45.0, float(raw_bpm or 124.0))
    t = max(45.0, float(target_bpm))
    cands = [("direct", t / b), ("double", t / (b * 2.0)), ("half", t / (b * 0.5))]
    cands.sort(key=lambda x: abs(x[1] - 1.0))
    mode, ratio = cands[0]
    pct = round((ratio - 1.0) * 100.0, 2)
    fits = 0.90 <= ratio <= 1.10
    return round(max(0.90, min(1.10, ratio)), 5), pct, mode, fits


def build_mix_plan(
    track_a: Dict[str, Any],
    track_b: Dict[str, Any],
    style_override: str = "auto",
    technique_override: str = "auto",
    target_bpm: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute a complete, bar-locked, Drop-aware DJ transition blueprint for Track A -> Track B."""
    style_a, dp_a = infer_style_and_drop_from_track(track_a)
    style_b, dp_b = infer_style_and_drop_from_track(track_b)

    # Resolve legacy aliases smoothly
    tech_req = LEGACY_TECHNIQUE_ALIASES.get(technique_override, technique_override)

    bpm_sync = _evaluate_bpm_sync(track_a.get("bpm") or 124.0, track_b.get("bpm") or 124.0)
    locked_target_bpm: Optional[float] = None
    locked_tempo_mode: Optional[str] = None
    rate_a = 1.0
    if target_bpm and float(target_bpm) >= 50.0:
        tb = round(float(target_bpm), 1)
        ra, pa, _ma, fits_a = _best_rate_to_target(bpm_sync["bpm_a"], tb)
        rb, pb, mb, fits_b = _best_rate_to_target(bpm_sync["bpm_b"], tb)
        a_lbl = f"降 {pa:.1f}%" if pa < -0.15 else (f"升 +{pa:.1f}%" if pa > 0.15 else "原速")
        b_lbl = f"降 {pb:.1f}%" if pb < -0.15 else (f"升 +{pb:.1f}%" if pb > 0.15 else "原速")

        if fits_a and fits_b:
            locked_target_bpm = tb
            locked_tempo_mode = "locked_target"
            rate_a = ra
            bpm_sync["locked_target_bpm"] = tb
            bpm_sync["tempo_shift_point"] = False
            bpm_sync["target_rate_a"] = ra
            bpm_sync["target_rate_b"] = rb
            bpm_sync["target_rate_a_ramp"] = ra
            bpm_sync["pct_diff"] = pb
            bpm_sync["can_beatmatch"] = True
            bpm_sync["sync_mode"] = "double_b" if mb == "double" else ("half_b" if mb == "half" else "direct")
            bpm_sync["desc_zh"] = f"🔒 全场定速 {tb:.1f} BPM（A {a_lbl} · B {b_lbl}，开 Master Tempo）"
        elif fits_a and not fits_b:
            # Localized tempo-shift OUT of the locked Master BPM: keep A steady at tb, bridge into B's natural tempo!
            locked_target_bpm = tb
            locked_tempo_mode = "tempo_shift_out"
            rate_a = ra
            bpm_sync["locked_target_bpm"] = tb
            bpm_sync["tempo_shift_point"] = True
            bpm_sync["target_rate_a"] = ra
            bpm_sync["target_rate_b"] = 1.0
            bpm_sync["target_rate_a_ramp"] = ra
            bpm_sync["can_beatmatch"] = False
            bpm_sync["desc_zh"] = f"⚡ 局部变速点：A 稳在定速 {tb:.1f} BPM ({a_lbl}) → 过桥切入 B 原速 {bpm_sync['bpm_b']:.1f} BPM"
        elif not fits_a and fits_b:
            # Localized tempo-shift BACK INTO the locked Master BPM!
            locked_target_bpm = tb
            locked_tempo_mode = "tempo_shift_in"
            rate_a = 1.0
            bpm_sync["locked_target_bpm"] = tb
            bpm_sync["tempo_shift_point"] = True
            bpm_sync["target_rate_a"] = 1.0
            bpm_sync["target_rate_b"] = rb
            bpm_sync["target_rate_a_ramp"] = 1.0
            bpm_sync["can_beatmatch"] = False
            bpm_sync["desc_zh"] = f"⚡ 局部变速回归：A 原速 {bpm_sync['bpm_a']:.1f} BPM → 过桥回锁 B 定速 {tb:.1f} BPM ({b_lbl})"

    harmony = _evaluate_harmony(track_a.get("camelot") or "", track_b.get("camelot") or "")

    rec_tech, rec_reason = _pick_auto_technique(style_a, style_b, dp_a, dp_b, bpm_sync, harmony)

    if tech_req in MIX_TECHNIQUES:
        active_tech = tech_req
        effective_style = MIX_TECHNIQUES[active_tech]["style"]
        rec_reason = f"已选用「{EDM_STYLE_CATALOG[effective_style]['short']}」技法：{MIX_TECHNIQUES[active_tech]['name_zh']}"
    elif style_override in EDM_STYLE_CATALOG:
        effective_style = style_override
        style_techs = get_techniques_by_style()[effective_style]
        active_tech = next((t["id"] for t in style_techs if t.get("is_default")), style_techs[0]["id"])
        rec_reason = f"按风格「{EDM_STYLE_CATALOG[effective_style]['name_zh']}」匹配招牌技法"
    else:
        active_tech = rec_tech
        effective_style = MIX_TECHNIQUES[active_tech]["style"]

    tech_meta = MIX_TECHNIQUES[active_tech]
    anchor_mode = tech_meta.get("anchor_mode", "outro_to_drop")

    bpm_a = bpm_sync["bpm_a"]
    bpm_b = bpm_sync["bpm_b"]
    if locked_tempo_mode == "locked_target":
        rate_b = bpm_sync["target_rate_b"]
    elif locked_tempo_mode == "tempo_shift_in":
        rate_b = bpm_sync["target_rate_b"]
    elif locked_tempo_mode == "tempo_shift_out":
        rate_b = 1.0
    else:
        rate_b = bpm_sync["target_rate_b"] if bpm_sync["can_beatmatch"] else 1.0
        if anchor_mode == "echo_to_drop" and not bpm_sync["can_beatmatch"]:
            rate_b = 1.0

    bar_ms_a = (60000.0 / max(50.0, bpm_a)) * 4.0
    bar_ms_b_nat = (60000.0 / max(50.0, bpm_b)) * 4.0
    if bpm_sync["sync_mode"] == "double_b":
        bar_ms_b_nat *= 0.5
    elif bpm_sync["sync_mode"] == "half_b":
        bar_ms_b_nat *= 2.0

    dur_a_ms = max(15000.0, float(track_a.get("duration") or 180.0) * 1000.0)
    dur_b_ms = max(15000.0, float(track_b.get("duration") or 180.0) * 1000.0)
    first_a_ms = int(track_a.get("first_beat_ms") or 0)
    first_b_ms = int(track_b.get("first_beat_ms") or 0)

    desired_bars = int(tech_meta["default_bars"])
    max_safe_bars = max(4, int(min(dur_a_ms, dur_b_ms) * 0.44 // bar_ms_a))
    allowed_bars = [b for b in (4, 8, 16, 24) if b <= max_safe_bars] or [4]
    transition_bars = max((b for b in allowed_bars if b <= desired_bars), default=allowed_bars[0])

    phrases_a = track_a.get("phrases") or []
    phrases_b = track_b.get("phrases") or []
    outro_a = next((p for p in reversed(phrases_a) if p.get("kind") == "outro"), None)
    break_a = next((p for p in reversed(phrases_a) if p.get("kind") == "down"), None)
    intro_b = next((p for p in phrases_b if p.get("kind") == "intro"), phrases_b[0] if phrases_b else None)
    drop_a_main = _find_best_drop(track_a, dp_a, prefer="main")
    drop_a_last = _find_best_drop(track_a, dp_a, prefer="last")
    drop_b_first = _find_best_drop(track_b, dp_b, prefer="first")
    drop_b_main = _find_best_drop(track_b, dp_b, prefer="main")

    anchor_a_label = "Outro"
    anchor_b_label = "Intro"
    trans_wall_ms = transition_bars * bar_ms_a

    # ==========================================================
    # Compute Bar-Locked Anchor Points by Technique Anchor Mode
    # ==========================================================
    if anchor_mode == "drop_align":
        target_drop_a = drop_a_main["start_ms"] if drop_a_main else dur_a_ms * 0.45
        target_drop_b = drop_b_main["start_ms"] if drop_b_main else dur_b_ms * 0.35
        bars_before_a = int(max(0, (target_drop_a - first_a_ms) // bar_ms_a))
        bars_before_b = int(max(0, (target_drop_b - first_b_ms) // bar_ms_b_nat))
        avail = min(bars_before_a, bars_before_b)
        if avail < transition_bars:
            transition_bars = 4 if avail >= 4 else max(2, avail)
        trans_wall_ms = transition_bars * bar_ms_a

        raw_a = max(first_a_ms, target_drop_a - transition_bars * bar_ms_a)
        raw_b = max(first_b_ms, target_drop_b - transition_bars * bar_ms_b_nat)
        mix_start_a_ms, bar_a = _snap_ms_to_bar(raw_a, first_a_ms, bar_ms_a, dur_a_ms)
        cue_in_b_ms, bar_b = _snap_ms_to_bar(raw_b, first_b_ms, bar_ms_b_nat, dur_b_ms)
        anchor_a_label = f"{drop_a_main['label'] if drop_a_main else 'Drop'} 前 {transition_bars} 小节 Build"
        anchor_b_label = f"{drop_b_main['label'] if drop_b_main else 'Drop'} 前 {transition_bars} 小节 Build"

    elif anchor_mode == "drop_tail_to_build":
        # A finishes its Drop -> hands off to B's pre-Drop Build-Up!
        if drop_a_last:
            raw_a = max(drop_a_last["start_ms"], drop_a_last["end_ms"] - trans_wall_ms)
            anchor_a_label = f"{drop_a_last['label']} 尾声"
        elif outro_a:
            raw_a = outro_a["start_ms"]
            anchor_a_label = "Outro 起点"
        else:
            raw_a = max(first_a_ms, dur_a_ms - trans_wall_ms - 2 * bar_ms_a)
            anchor_a_label = "尾段"

        if drop_b_first and (drop_b_first["start_ms"] - first_b_ms) >= transition_bars * bar_ms_b_nat:
            raw_b = drop_b_first["start_ms"] - transition_bars * bar_ms_b_nat
            anchor_b_label = f"B {drop_b_first['label']} 前 {transition_bars} 小节 Build"
        else:
            raw_b = intro_b["start_ms"] if intro_b else first_b_ms
            anchor_b_label = "B Build / Intro"
        mix_start_a_ms, bar_a = _snap_ms_to_bar(raw_a, first_a_ms, bar_ms_a, dur_a_ms)
        cue_in_b_ms, bar_b = _snap_ms_to_bar(raw_b, first_b_ms, bar_ms_b_nat, dur_b_ms)

    elif anchor_mode == "double_drop":
        half_b = max(4, transition_bars // 2)
        if drop_a_last and (drop_a_last["end_ms"] - drop_a_last["start_ms"]) >= trans_wall_ms * 0.75:
            raw_a = max(drop_a_last["start_ms"], drop_a_last["end_ms"] - trans_wall_ms)
            anchor_a_label = f"{drop_a_last['label']} 主段"
        elif outro_a:
            raw_a = max(first_a_ms, outro_a["start_ms"] - half_b * bar_ms_a)
            anchor_a_label = "Drop 尾 → Outro"
        else:
            raw_a = max(first_a_ms, dur_a_ms - trans_wall_ms - 2 * bar_ms_a)
            anchor_a_label = "主段后半"

        if drop_b_first and (drop_b_first["start_ms"] - first_b_ms) >= half_b * bar_ms_b_nat:
            raw_b = drop_b_first["start_ms"] - half_b * bar_ms_b_nat
            anchor_b_label = f"{drop_b_first['label']} 前 {half_b} 小节 (Bar {half_b + 1} 双Drop)"
        else:
            raw_b = intro_b["start_ms"] if intro_b else first_b_ms
            anchor_b_label = "Intro Bar 1.1"
        mix_start_a_ms, bar_a = _snap_ms_to_bar(raw_a, first_a_ms, bar_ms_a, dur_a_ms)
        cue_in_b_ms, bar_b = _snap_ms_to_bar(raw_b, first_b_ms, bar_ms_b_nat, dur_b_ms)

    elif anchor_mode == "echo_to_drop":
        if outro_a and outro_a["start_ms"] >= first_a_ms + 4 * bar_ms_a:
            raw_a = max(first_a_ms, outro_a["start_ms"] - 2 * bar_ms_a)
            anchor_a_label = "Drop 尾 / Outro 入口"
        elif drop_a_last:
            raw_a = max(drop_a_last["start_ms"], drop_a_last["end_ms"] - trans_wall_ms)
            anchor_a_label = f"{drop_a_last['label']} 尾声"
        else:
            raw_a = max(first_a_ms, dur_a_ms - trans_wall_ms - 2 * bar_ms_a)
            anchor_a_label = "尾段"

        if drop_b_first and drop_b_first["start_ms"] > first_b_ms:
            raw_b = drop_b_first["start_ms"]
            anchor_b_label = f"🔥 {drop_b_first['label']} Bar 1.1"
        else:
            raw_b = intro_b["start_ms"] if intro_b else first_b_ms
            anchor_b_label = "Intro Bar 1.1"
        mix_start_a_ms, bar_a = _snap_ms_to_bar(raw_a, first_a_ms, bar_ms_a, dur_a_ms)
        cue_in_b_ms, bar_b = _snap_ms_to_bar(raw_b, first_b_ms, bar_ms_b_nat, dur_b_ms)

    elif anchor_mode == "breakdown_blend":
        if break_a and break_a["start_ms"] > dur_a_ms * 0.30 and (dur_a_ms - break_a["start_ms"]) >= trans_wall_ms * 0.75:
            raw_a = break_a["start_ms"]
            anchor_a_label = "Breakdown 旋律段"
        elif outro_a and (dur_a_ms - outro_a["start_ms"]) >= trans_wall_ms * 0.75:
            raw_a = outro_a["start_ms"]
            anchor_a_label = "Outro 和声段"
        else:
            raw_a = max(first_a_ms, dur_a_ms - trans_wall_ms - 2 * bar_ms_a)
            anchor_a_label = "尾声乐句"

        raw_b = intro_b["start_ms"] if intro_b else first_b_ms
        anchor_b_label = "Intro 旋律前奏"
        if drop_b_first and (drop_b_first["start_ms"] - raw_b) > (transition_bars + 8) * bar_ms_b_nat:
            raw_b = drop_b_first["start_ms"] - transition_bars * bar_ms_b_nat
            anchor_b_label = f"{drop_b_first['label']} 前 {transition_bars} 小节"
        mix_start_a_ms, bar_a = _snap_ms_to_bar(raw_a, first_a_ms, bar_ms_a, dur_a_ms)
        cue_in_b_ms, bar_b = _snap_ms_to_bar(raw_b, first_b_ms, bar_ms_b_nat, dur_b_ms)

    else:
        # outro_to_drop
        if outro_a and (dur_a_ms - outro_a["start_ms"]) >= trans_wall_ms * 0.85:
            raw_a = outro_a["start_ms"]
            anchor_a_label = f"Outro ({outro_a.get('bars', transition_bars)}b)"
        elif drop_a_last and (drop_a_last["end_ms"] - trans_wall_ms) >= first_a_ms:
            raw_a = drop_a_last["end_ms"] - trans_wall_ms
            anchor_a_label = f"{drop_a_last['label']} 后 {transition_bars} 小节"
        else:
            raw_a = max(first_a_ms, dur_a_ms - trans_wall_ms - bar_ms_a)
            anchor_a_label = f"尾段 {transition_bars} 小节"

        if drop_b_first and (drop_b_first["start_ms"] - first_b_ms) >= transition_bars * bar_ms_b_nat:
            raw_b = drop_b_first["start_ms"] - transition_bars * bar_ms_b_nat
            anchor_b_label = f"{drop_b_first['label']} 前 {transition_bars} 小节 (精准落 Drop)"
        else:
            raw_b = intro_b["start_ms"] if intro_b else first_b_ms
            anchor_b_label = "Intro Bar 1.1"
        mix_start_a_ms, bar_a = _snap_ms_to_bar(raw_a, first_a_ms, bar_ms_a, dur_a_ms)
        cue_in_b_ms, bar_b = _snap_ms_to_bar(raw_b, first_b_ms, bar_ms_b_nat, dur_b_ms)

    max_start_a = max(first_a_ms, dur_a_ms - trans_wall_ms - 500.0)
    if mix_start_a_ms > max_start_a:
        mix_start_a_ms, bar_a = _snap_ms_to_bar(max_start_a, first_a_ms, bar_ms_a, dur_a_ms)

    # Plan A/B: Run Sliding-Window Dual-Track Vocal-Clash & Timbre Mix-Zone Optimizer!
    smart_mix_audit = _optimize_mix_window(
        track_a,
        track_b,
        transition_bars,
        anchor_mode,
        bar_ms_a,
        bar_ms_b_nat,
        first_a_ms,
        first_b_ms,
        dur_a_ms,
        dur_b_ms,
        harmony,
        mix_start_a_ms,
        cue_in_b_ms,
        bar_a,
        bar_b,
    )
    src_a = str((track_a.get("mix_profile") or {}).get("source") or "inferred")
    src_b = str((track_b.get("mix_profile") or {}).get("source") or "inferred")
    stems_a = bool(track_a.get("stems_ready"))
    stems_b = bool(track_b.get("stems_ready"))
    smart_mix_audit["source_a"] = src_a
    smart_mix_audit["source_b"] = src_b
    smart_mix_audit["demucs_verified"] = (src_a == "demucs" or src_b == "demucs")
    smart_mix_audit["stems_ready_a"] = stems_a
    smart_mix_audit["stems_ready_b"] = stems_b
    smart_mix_audit["vocal_mute_suggestion"] = (
        "a" if (smart_mix_audit["vocal_clash_pct"] >= 18 and stems_a)
        else ("b" if (smart_mix_audit["vocal_clash_pct"] >= 18 and stems_b) else "")
    )
    if smart_mix_audit["shifted"]:
        mix_start_a_ms = smart_mix_audit["mix_start_a_ms"]
        bar_a = smart_mix_audit["bar_a"]
        cue_in_b_ms = smart_mix_audit["cue_in_b_ms"]
        bar_b = smart_mix_audit["bar_b"]
        anchor_a_label = f"✨ 智能防撞出点 Bar {bar_a}"
        anchor_b_label = f"✨ 智能防撞进点 Bar {bar_b}"

    # Give 4 bars of lead-in (or 2 bars for >=16-bar blends) so the user visibly watches the Tempo Fader slide into sync!
    lead_in_bars = 2 if transition_bars >= 16 else 4
    if mix_start_a_ms < first_a_ms + lead_in_bars * bar_ms_a:
        lead_in_bars = max(1, int((mix_start_a_ms - first_a_ms) // bar_ms_a))
    lead_in_a_ms = max(0, int(round(mix_start_a_ms - lead_in_bars * bar_ms_a)))
    mix_end_a_ms = int(round(min(dur_a_ms, mix_start_a_ms + trans_wall_ms)))

    b_entry_u = 0.88 if anchor_mode == "echo_to_drop" else 0.0
    b_start_wall_offset_ms = int(round(trans_wall_ms * b_entry_u))
    mix_end_b_ms = int(round(min(dur_b_ms, cue_in_b_ms + (trans_wall_ms - b_start_wall_offset_ms) * rate_b)))

    keyframes, coach_steps, xdj_rx3_tip, tempo_mode = _build_keyframes_and_steps(
        active_tech, transition_bars, harmony, bpm_sync, anchor_a_label, anchor_b_label
    )
    if locked_tempo_mode:
        tempo_mode = locked_tempo_mode

    eff_bpm_clock = (bpm_a * rate_a) if locked_tempo_mode else bpm_a
    echo_delay_sec = round(min(1.2, max(0.12, (60.0 / max(50.0, eff_bpm_clock)) * 0.75)), 4)
    grouped_techs = get_techniques_by_style()

    return {
        "ok": True,
        "style_a": style_a,
        "style_b": style_b,
        "effective_style": effective_style,
        "style_info": EDM_STYLE_CATALOG.get(effective_style, EDM_STYLE_CATALOG["house"]),
        "recommended_technique": rec_tech,
        "active_technique": active_tech,
        "technique_info": tech_meta,
        "tempo_mode": tempo_mode,
        "locked_target_bpm": locked_target_bpm,
        "reason_zh": rec_reason,
        "bpm_sync": bpm_sync,
        "harmony": harmony,
        "smart_mix_audit": smart_mix_audit,
        "bar_duration_ms": round(bar_ms_a / max(0.5, rate_a), 2),
        "transition_bars": transition_bars,
        "transition_duration_ms": int(round(trans_wall_ms / max(0.5, rate_a))),
        "lead_in_bars": lead_in_bars,
        "echo_delay_sec": echo_delay_sec,
        "deck_a": {
            "track_id": track_a.get("id"),
            "title": track_a.get("title"),
            "artist": track_a.get("artist"),
            "style": style_a,
            "lead_in_ms": lead_in_a_ms,
            "mix_start_ms": mix_start_a_ms,
            "mix_end_ms": mix_end_a_ms,
            "start_bar": bar_a,
            "anchor_label": anchor_a_label,
            "target_rate": rate_a,
            "target_rate_ramp": bpm_sync["target_rate_a_ramp"],
            "drop_ms": drop_a_main["start_ms"] if drop_a_main else None,
            "drop_count": dp_a.get("drop_count", 0),
            "drop_impact": dp_a.get("drop_impact", 0),
        },
        "deck_b": {
            "track_id": track_b.get("id"),
            "title": track_b.get("title"),
            "artist": track_b.get("artist"),
            "style": style_b,
            "cue_in_ms": cue_in_b_ms,
            "mix_end_ms": mix_end_b_ms,
            "entry_u": b_entry_u,
            "start_bar": bar_b,
            "anchor_label": anchor_b_label,
            "target_rate": rate_b,
            "drop_ms": drop_b_first["start_ms"] if drop_b_first else None,
            "drop_count": dp_b.get("drop_count", 0),
            "drop_impact": dp_b.get("drop_impact", 0),
        },
        "automation_keyframes": keyframes,
        "coach_steps": coach_steps,
        "xdj_rx3_tip": xdj_rx3_tip,
        "suggested_cues": {
            "track_a_out": {"hot_cue": 4, "type": "cue", "time_ms": mix_start_a_ms, "comment": f"Out ({tech_meta['short_zh']})"},
            "track_b_in": {"hot_cue": 1, "type": "cue", "time_ms": cue_in_b_ms, "comment": f"In ({tech_meta['short_zh']})"},
        },
        "style_techniques": grouped_techs.get(effective_style, []),
        "techniques_by_style": grouped_techs,
        "available_techniques": list(MIX_TECHNIQUES.values()),
        "available_styles": list(EDM_STYLE_CATALOG.values()),
    }
