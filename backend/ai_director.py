"""Plan C+ (v1.9.0): Multi-Provider AI Music Director & Transition Coach for DJ USB Studio.

Supported AI Providers (selectable & persisted locally in SQLite settings):
1. `ollama`       - Local Ollama daemon (100% offline, bypasses OS proxy)
2. `codex`        - Local OpenAI Codex CLI (`codex exec --sandbox read-only --ephemeral`)
3. `antigravity`  - Local Antigravity CLI (`agy -p ...`)
4. `gemini_cli`   - Local Gemini API CLI (`gemini-api generate`) / Gemini CLI / Claude CLI
5. `openai_api`   - Any OpenAI-compatible HTTP API (OpenAI / DeepSeek / OpenRouter / SiliconFlow / LM Studio / Custom)
6. `gemini_api`   - Google Gemini REST API (`generativelanguage.googleapis.com`)

Design guarantees:
- Compact pipe-delimited track table + short integer indices (`1..N`) instead of raw UUIDs.
- Defensive JSON extraction & truncated-JSON auto-repair across all providers.
- Deterministic Python validation guarantees zero dropped or duplicated tracks.
- API keys stored strictly in local `data/library.db` and masked in all status responses.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from .dj_mix_engine import MIX_TECHNIQUES

DEFAULT_OLLAMA_URL = os.environ.get("DJUSB_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_PREFERRED_OLLAMA_PREFIXES = (
    "qwen4",
    "gemma4",
    "qwen3",
    "qwen2.5",
    "gemma3",
    "llama3",
    "deepseek",
    "mistral",
)

DEFAULT_AI_CONFIG: Dict[str, Any] = {
    "provider": "ollama",
    "ollama_url": DEFAULT_OLLAMA_URL,
    "ollama_model": "",
    "codex_bin": "",
    "codex_model": "",
    "antigravity_bin": "",
    "antigravity_model": "",
    "cli_tool": "auto",  # auto | gemini-api | gemini | claude
    "cli_bin": "",
    "cli_model": "",
    "openai_base_url": "https://api.openai.com/v1",
    "openai_api_key": "",
    "openai_model": "gpt-4o-mini",
    "gemini_api_key": "",
    "gemini_model": "gemini-2.5-flash",
}


def merge_ai_config(saved: Optional[Dict[str, Any]] = None, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = dict(DEFAULT_AI_CONFIG)
    if isinstance(saved, dict):
        for k, v in saved.items():
            if k in cfg and v is not None:
                cfg[k] = v
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if k in cfg and v is not None:
                # Preserve existing secret if UI sends empty string unless explicitly clearing
                if k in ("openai_api_key", "gemini_api_key") and str(v) == "" and not overrides.get(f"clear_{k}"):
                    continue
                cfg[k] = v
    return cfg


def _mask_secret(val: str) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "••••"
    return f"{s[:4]}••••{s[-4:]}"


def sanitize_ai_config_for_ui(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Never send raw API keys back in public state/status payloads; return masked previews instead."""
    out = dict(cfg)
    raw_oai = str(out.pop("openai_api_key", "") or "").strip()
    raw_gem = str(out.pop("gemini_api_key", "") or "").strip()
    out["has_openai_key"] = bool(raw_oai)
    out["openai_key_masked"] = _mask_secret(raw_oai)
    out["has_gemini_key"] = bool(raw_gem)
    out["gemini_key_masked"] = _mask_secret(raw_gem)
    return out


# ==========================================
# Cross-Platform CLI Discovery & HTTP Helpers
# ==========================================
def _build_augmented_env() -> Dict[str, str]:
    env = os.environ.copy()
    home = str(Path.home())
    extra_dirs: List[str] = []
    if platform.system() == "Windows":
        appdata = env.get("APPDATA", "")
        localapp = env.get("LOCALAPPDATA", "")
        for p in (
            os.path.join(appdata, "npm") if appdata else "",
            os.path.join(localapp, "Programs", "Antigravity", "bin") if localapp else "",
            os.path.join(home, ".local", "bin"),
            os.path.join(home, ".cargo", "bin"),
        ):
            if p and os.path.isdir(p):
                extra_dirs.append(p)
    else:
        candidates = [
            f"{home}/.local/bin",
            f"{home}/.npm-global/bin",
            f"{home}/.antigravity/antigravity/bin",
            f"{home}/.antigravity-ide/antigravity-ide/bin",
            f"{home}/.hermes/node/bin",
            f"{home}/.volta/bin",
            f"{home}/.bun/bin",
            f"{home}/.cargo/bin",
            "/opt/homebrew/bin",
            "/usr/local/bin",
            "/Applications/Antigravity.app/Contents/Resources/bin",
            "/Applications/Antigravity.app/Contents/Resources/app/bin",
        ]
        # Also include active nvm / fnm node bin dirs if present
        nvm_dir = Path(home) / ".nvm" / "versions" / "node"
        if nvm_dir.is_dir():
            for child in sorted(nvm_dir.iterdir(), reverse=True):
                b = child / "bin"
                if b.is_dir():
                    candidates.append(str(b))
        for p in candidates:
            if os.path.isdir(p):
                extra_dirs.append(p)

    cur_path = env.get("PATH", "")
    sep = ";" if platform.system() == "Windows" else ":"
    merged = sep.join(extra_dirs + ([cur_path] if cur_path else []))
    env["PATH"] = merged
    return env


def _find_cli_binary(names: List[str], custom_path: str = "") -> str:
    if custom_path:
        cp = Path(custom_path).expanduser()
        if cp.is_file() and os.access(str(cp), os.X_OK):
            return str(cp)
    env = _build_augmented_env()
    search_path = env.get("PATH", "")
    for name in names:
        hit = shutil.which(name, path=search_path)
        if hit:
            return hit
    return ""


def _http_json(
    url: str,
    payload: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 120.0,
    bypass_proxy: bool = False,
) -> Dict[str, Any]:
    hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data is not None else "GET")
    opener = _DIRECT_OPENER if bypass_proxy else urllib.request.build_opener()
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def _is_local_url(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1", "0.0.0.0")
    except Exception:
        return False


def _pick_default_ollama_model(model_names: List[str]) -> str:
    if not model_names:
        return ""
    for pref in _PREFERRED_OLLAMA_PREFIXES:
        for name in model_names:
            if name.lower().startswith(pref):
                return name
    return model_names[0]


def _probe_ollama(base_url: str) -> Dict[str, Any]:
    url = (base_url or DEFAULT_OLLAMA_URL).rstrip("/")
    try:
        data = _http_json(f"{url}/api/tags", timeout=1.2, bypass_proxy=_is_local_url(url))
        raw_models = data.get("models") or []
        names = [str(m.get("name") or "").strip() for m in raw_models if m.get("name")]
        if not names:
            return {
                "available": False,
                "models": [],
                "default_model": "",
                "reason": "Ollama 已运行但未检测到已下载模型，请先执行 ollama pull gemma4 或 ollama pull qwen3。",
            }
        return {
            "available": True,
            "models": names,
            "default_model": _pick_default_ollama_model(names),
            "reason": "",
        }
    except Exception:
        return {
            "available": False,
            "models": [],
            "default_model": "",
            "reason": f"未检测到本地 Ollama ({url})。",
        }


def get_ai_director_status(saved_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Probe all 6 AI providers (Ollama, Codex CLI, Antigravity CLI, Gemini/Claude CLI, OpenAI API, Gemini API)."""
    cfg = merge_ai_config(saved_config)

    ollama_info = _probe_ollama(str(cfg.get("ollama_url") or DEFAULT_OLLAMA_URL))
    codex_bin = _find_cli_binary(["codex", "codex.cmd"], str(cfg.get("codex_bin") or ""))
    agy_bin = _find_cli_binary(["agy", "agy.cmd", "antigravity"], str(cfg.get("antigravity_bin") or ""))

    gemini_api_bin = _find_cli_binary(["gemini-api", "gemini-api.exe"], "")
    gemini_bin = _find_cli_binary(["gemini", "gemini.cmd"], "")
    claude_bin = _find_cli_binary(["claude", "claude.cmd"], "")
    cli_custom = str(cfg.get("cli_bin") or "").strip()
    detected_clis: List[Dict[str, str]] = []
    if gemini_api_bin:
        detected_clis.append({"id": "gemini-api", "label": "gemini-api CLI", "path": gemini_api_bin})
    if gemini_bin:
        detected_clis.append({"id": "gemini", "label": "Gemini CLI", "path": gemini_bin})
    if claude_bin:
        detected_clis.append({"id": "claude", "label": "Claude Code CLI", "path": claude_bin})
    if cli_custom and _find_cli_binary([], cli_custom):
        detected_clis.insert(0, {"id": "custom", "label": Path(cli_custom).name, "path": cli_custom})

    oai_url = str(cfg.get("openai_base_url") or "").strip()
    oai_key = str(cfg.get("openai_api_key") or "").strip()
    oai_ready = bool(oai_url and (oai_key or _is_local_url(oai_url)))

    gem_key = str(cfg.get("gemini_api_key") or "").strip()
    gem_ready = bool(gem_key)

    providers = {
        "ollama": {
            "id": "ollama",
            "name": "本地 Ollama（离线免费）",
            "available": ollama_info["available"],
            "models": ollama_info["models"],
            "default_model": cfg.get("ollama_model") or ollama_info["default_model"],
            "detail": f"已就绪 {len(ollama_info['models'])} 个本地模型" if ollama_info["available"] else ollama_info["reason"],
        },
        "codex": {
            "id": "codex",
            "name": "本地 Codex CLI",
            "available": bool(codex_bin),
            "binary": codex_bin,
            "default_model": str(cfg.get("codex_model") or ""),
            "detail": f"已检测到 {codex_bin}" if codex_bin else "未检测到 codex 命令（可 npm i -g @openai/codex 或手动填路径）",
        },
        "antigravity": {
            "id": "antigravity",
            "name": "本地 Antigravity CLI (agy)",
            "available": bool(agy_bin),
            "binary": agy_bin,
            "default_model": str(cfg.get("antigravity_model") or ""),
            "detail": f"已检测到 {agy_bin}" if agy_bin else "未检测到 agy 命令（安装 Antigravity CLI 或手动指定路径即可直连）",
        },
        "gemini_cli": {
            "id": "gemini_cli",
            "name": "本地 Gemini / Claude CLI",
            "available": len(detected_clis) > 0,
            "clis": detected_clis,
            "default_model": str(cfg.get("cli_model") or ""),
            "detail": f"已检测到 {', '.join(c['label'] for c in detected_clis)}" if detected_clis else "未检测到 gemini-api / gemini / claude CLI",
        },
        "openai_api": {
            "id": "openai_api",
            "name": "OpenAI / DeepSeek / 兼容 API",
            "available": oai_ready,
            "default_model": str(cfg.get("openai_model") or "gpt-4o-mini"),
            "detail": f"{oai_url} · {cfg.get('openai_model') or 'gpt-4o-mini'}" if oai_ready else "请填写 Base URL、API Key 与模型名（支持 DeepSeek / OpenRouter / LM Studio）",
        },
        "gemini_api": {
            "id": "gemini_api",
            "name": "Google Gemini 官方 API",
            "available": gem_ready,
            "default_model": str(cfg.get("gemini_model") or "gemini-2.5-flash"),
            "detail": f"Gemini API · {cfg.get('gemini_model') or 'gemini-2.5-flash'}" if gem_ready else "请填写 Google AI Studio API Key (AIza...)",
        },
    }

    active_provider = str(cfg.get("provider") or "ollama")
    if active_provider not in providers:
        active_provider = "ollama"
    active_info = providers[active_provider]
    any_available = any(p["available"] for p in providers.values())

    # Preserve legacy top-level keys (`available`, `models`, `default_model`) for seamless compatibility
    return {
        "available": active_info["available"] or any_available,
        "active_available": active_info["available"],
        "active_provider": active_provider,
        "active_provider_name": active_info["name"],
        "active_detail": active_info["detail"],
        "base_url": str(cfg.get("ollama_url") or DEFAULT_OLLAMA_URL),
        "models": ollama_info["models"],
        "default_model": active_info.get("default_model") or ollama_info["default_model"],
        "reason": "" if active_info["available"] else active_info["detail"],
        "providers": providers,
        "config": sanitize_ai_config_for_ui(cfg),
    }


# ==========================================
# Defensive JSON Extraction & Truncation Repair
# ==========================================
def _try_parse_json_dict(s: str) -> Optional[Dict[str, Any]]:
    try:
        obj = json.loads(s, strict=False)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    cleaned = re.sub(r",\s*([}\]])", r"\1", s)
    try:
        obj = json.loads(cleaned, strict=False)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    return None


def _repair_truncated_json(s: str) -> Optional[Dict[str, Any]]:
    """Recover a valid JSON dict even if a model got truncated near the end of an array/object."""
    first = s.find("{")
    if first < 0:
        return None
    body = s[first:].strip()
    candidates = [body]
    for m in reversed(list(re.finditer(r'[\}\]\d"]', body))):
        pos = m.end()
        if pos < len(body) - 1:
            candidates.append(body[:pos])
        if len(candidates) >= 18:
            break

    for cand in candidates:
        cand = cand.rstrip(" \t\r\n,:")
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
    s = str(text or "").strip()
    s = re.sub(r"<think>[\s\S]*?</think>", "", s, flags=re.IGNORECASE).strip()
    # Extract fenced json block if present anywhere inside conversational reply
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", s, flags=re.IGNORECASE)
    if fence:
        inner = fence.group(1).strip()
        p_inner = _try_parse_json_dict(inner)
        if p_inner:
            return p_inner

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
    raise ValueError(f"AI 未返回有效 JSON 格式{reason_hint}，请重试或切换引擎/模型。")


# ==========================================
# Provider Dispatchers
# ==========================================
def _call_ollama(system_prompt: str, user_prompt: str, cfg: Dict[str, Any], model_override: str, timeout: float, num_predict: int) -> Dict[str, Any]:
    url = str(cfg.get("ollama_url") or DEFAULT_OLLAMA_URL).rstrip("/")
    info = _probe_ollama(url)
    if not info["available"]:
        raise RuntimeError(info["reason"])
    chosen = (model_override or str(cfg.get("ollama_model") or "")).strip()
    if chosen not in info["models"]:
        chosen = info["default_model"]

    t0 = time.time()
    payload = {
        "model": chosen,
        "stream": False,
        "think": False,
        "format": "json",
        "options": {"temperature": 0.35, "num_ctx": 16384, "num_predict": num_predict},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    try:
        resp = _http_json(f"{url}/api/chat", payload=payload, timeout=timeout, bypass_proxy=_is_local_url(url))
    except urllib.error.HTTPError as exc:
        if exc.code == 400:
            payload.pop("think", None)
            resp = _http_json(f"{url}/api/chat", payload=payload, timeout=timeout, bypass_proxy=_is_local_url(url))
        else:
            raise RuntimeError(f"Ollama 请求失败 (HTTP {exc.code})：{exc.reason}")

    msg = resp.get("message") or {}
    content = str(msg.get("content") or resp.get("response") or "").strip()
    if not content and msg.get("thinking"):
        content = str(msg.get("thinking") or "").strip()
    return {
        "provider": "ollama",
        "model": f"Ollama · {chosen}",
        "elapsed_sec": round(time.time() - t0, 2),
        "data": _extract_json_object(content, done_reason=str(resp.get("done_reason") or "")),
    }


def _call_codex_cli(system_prompt: str, user_prompt: str, cfg: Dict[str, Any], model_override: str, timeout: float) -> Dict[str, Any]:
    bin_path = _find_cli_binary(["codex", "codex.cmd"], str(cfg.get("codex_bin") or ""))
    if not bin_path:
        raise RuntimeError("未找到本机 `codex` CLI。请先安装（npm i -g @openai/codex && codex login）或在设置中指定 codex 可执行文件路径。")
    chosen = (model_override or str(cfg.get("codex_model") or "")).strip()
    combined = f"{system_prompt}\n\n---\n\n{user_prompt}\n\n请只输出纯 JSON 对象，不要包含额外解释文字。"
    t0 = time.time()

    with tempfile.TemporaryDirectory() as td:
        out_file = Path(td) / "codex_last.txt"
        cmd = [
            bin_path,
            "exec",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--ephemeral",
            "-o",
            str(out_file),
        ]
        if chosen:
            cmd.extend(["-m", chosen])
        cmd.append("-")

        proc = subprocess.run(
            cmd,
            input=combined,
            capture_output=True,
            text=True,
            env=_build_augmented_env(),
            timeout=timeout,
        )
        content = out_file.read_text(encoding="utf-8", errors="replace").strip() if out_file.is_file() else ""
        if not content:
            content = (proc.stdout or "").strip()
        if proc.returncode != 0 and not content:
            err = (proc.stderr or proc.stdout or "").strip()[-320:]
            raise RuntimeError(f"Codex CLI 执行失败 (code {proc.returncode})：{err}")

    return {
        "provider": "codex",
        "model": f"Codex CLI{f' · {chosen}' if chosen else ''}",
        "elapsed_sec": round(time.time() - t0, 2),
        "data": _extract_json_object(content),
    }


def _call_antigravity_cli(system_prompt: str, user_prompt: str, cfg: Dict[str, Any], model_override: str, timeout: float) -> Dict[str, Any]:
    bin_path = _find_cli_binary(["agy", "agy.cmd", "antigravity"], str(cfg.get("antigravity_bin") or ""))
    if not bin_path:
        raise RuntimeError("未找到本机 `agy` (Antigravity CLI)。请安装 Antigravity CLI 并在终端登录，或在设置中指定 agy 路径。")
    chosen = (model_override or str(cfg.get("antigravity_model") or "")).strip()
    combined = f"{system_prompt}\n\n---\n\n{user_prompt}\n\n请严格只输出纯 JSON 对象。"
    t0 = time.time()

    cmd = [bin_path, "-p", combined, "--output-format", "text"]
    if chosen:
        cmd.extend(["--model", chosen])
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env=_build_augmented_env(),
        timeout=timeout,
    )
    content = (proc.stdout or "").strip()
    if proc.returncode != 0 and not content:
        err = (proc.stderr or "").strip()[-320:]
        raise RuntimeError(f"Antigravity CLI (agy) 执行失败 (code {proc.returncode})：{err}")

    return {
        "provider": "antigravity",
        "model": f"Antigravity CLI{f' · {chosen}' if chosen else ''}",
        "elapsed_sec": round(time.time() - t0, 2),
        "data": _extract_json_object(content),
    }


def _call_gemini_or_claude_cli(system_prompt: str, user_prompt: str, cfg: Dict[str, Any], model_override: str, timeout: float) -> Dict[str, Any]:
    pref = str(cfg.get("cli_tool") or "auto").strip().lower()
    custom_bin = str(cfg.get("cli_bin") or "").strip()
    chosen_model = (model_override or str(cfg.get("cli_model") or "")).strip()
    combined = f"{system_prompt}\n\n---\n\n{user_prompt}\n\n请严格只输出纯 JSON 对象。"
    t0 = time.time()

    tool_kind = ""
    bin_path = ""
    if custom_bin and _find_cli_binary([], custom_bin):
        bin_path = _find_cli_binary([], custom_bin)
        bn = Path(bin_path).name.lower()
        tool_kind = "claude" if "claude" in bn else ("gemini-api" if "gemini-api" in bn else "gemini")
    else:
        order = ["gemini-api", "gemini", "claude"] if pref == "auto" else [pref, "gemini-api", "gemini", "claude"]
        for cand in order:
            hit = _find_cli_binary([cand, f"{cand}.cmd", f"{cand}.exe"], "")
            if hit:
                tool_kind = cand
                bin_path = hit
                break

    if not bin_path:
        raise RuntimeError("未检测到本机 `gemini-api` / `gemini` / `claude` CLI。")

    if tool_kind == "gemini-api":
        cmd = [bin_path, "generate", "--stream=false"]
        if chosen_model:
            cmd.extend(["--model", chosen_model])
        cmd.append(combined)
        proc = subprocess.run(cmd, capture_output=True, text=True, env=_build_augmented_env(), timeout=timeout)
    elif tool_kind == "claude":
        cmd = [bin_path, "-p", "--output-format", "text"]
        if chosen_model:
            cmd.extend(["--model", chosen_model])
        proc = subprocess.run(cmd, input=combined, capture_output=True, text=True, env=_build_augmented_env(), timeout=timeout)
    else:
        cmd = [bin_path, "-p", combined]
        if chosen_model:
            cmd.extend(["-m", chosen_model])
        proc = subprocess.run(cmd, capture_output=True, text=True, env=_build_augmented_env(), timeout=timeout)

    content = (proc.stdout or "").strip()
    if proc.returncode != 0 and not content:
        err = (proc.stderr or "").strip()[-320:]
        raise RuntimeError(f"{tool_kind} CLI 执行失败 (code {proc.returncode})：{err}")

    return {
        "provider": "gemini_cli",
        "model": f"{tool_kind}{f' · {chosen_model}' if chosen_model else ''}",
        "elapsed_sec": round(time.time() - t0, 2),
        "data": _extract_json_object(content),
    }


def _call_openai_compat_api(system_prompt: str, user_prompt: str, cfg: Dict[str, Any], model_override: str, timeout: float, max_tokens: int) -> Dict[str, Any]:
    base_url = str(cfg.get("openai_base_url") or "https://api.openai.com/v1").strip().rstrip("/")
    api_key = str(cfg.get("openai_api_key") or "").strip()
    model = (model_override or str(cfg.get("openai_model") or "gpt-4o-mini")).strip()
    if not base_url:
        raise RuntimeError("请填写 OpenAI 兼容 API 的 Base URL。")
    if not api_key and not _is_local_url(base_url):
        raise RuntimeError("请先填写 API Key 再调用云端 API。")

    endpoint = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
    headers: Dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload: Dict[str, Any] = {
        "model": model,
        "temperature": 0.35,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    t0 = time.time()
    bypass = _is_local_url(endpoint)
    try:
        resp = _http_json(endpoint, payload=payload, headers=headers, timeout=timeout, bypass_proxy=bypass)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")[:300] if hasattr(exc, "read") else str(exc.reason)
        # Some OpenAI-compatible providers reject response_format=json_object -> retry once without it
        if exc.code == 400 and "response_format" in err_body.lower():
            payload.pop("response_format", None)
            resp = _http_json(endpoint, payload=payload, headers=headers, timeout=timeout, bypass_proxy=bypass)
        else:
            raise RuntimeError(f"API 请求失败 (HTTP {exc.code})：{err_body}")
    except Exception as exc:
        raise RuntimeError(f"连接 API 失败：{exc}")

    choices = resp.get("choices") or []
    msg = (choices[0].get("message") or {}) if choices else {}
    content = str(msg.get("content") or "").strip()
    finish_reason = str(choices[0].get("finish_reason") or "") if choices else ""
    return {
        "provider": "openai_api",
        "model": f"API · {model}",
        "elapsed_sec": round(time.time() - t0, 2),
        "data": _extract_json_object(content, done_reason=finish_reason),
    }


def _call_gemini_rest_api(system_prompt: str, user_prompt: str, cfg: Dict[str, Any], model_override: str, timeout: float, max_tokens: int) -> Dict[str, Any]:
    api_key = str(cfg.get("gemini_api_key") or "").strip()
    model = (model_override or str(cfg.get("gemini_model") or "gemini-2.5-flash")).strip()
    if not api_key:
        raise RuntimeError("请先填写 Google Gemini API Key (AIza...)。")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model, safe='')}:generateContent?key={urllib.parse.quote(api_key, safe='')}"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.35,
            "maxOutputTokens": max_tokens,
            "responseMimeType": "application/json",
        },
    }
    t0 = time.time()
    try:
        resp = _http_json(url, payload=payload, timeout=timeout, bypass_proxy=False)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")[:300] if hasattr(exc, "read") else str(exc.reason)
        raise RuntimeError(f"Gemini API 请求失败 (HTTP {exc.code})：{err_body}")
    except Exception as exc:
        raise RuntimeError(f"连接 Gemini API 失败：{exc}")

    cands = resp.get("candidates") or []
    parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
    content = "".join(str(p.get("text") or "") for p in parts).strip()
    finish_reason = str(cands[0].get("finishReason") or "") if cands else ""
    return {
        "provider": "gemini_api",
        "model": f"Gemini · {model}",
        "elapsed_sec": round(time.time() - t0, 2),
        "data": _extract_json_object(content, done_reason=finish_reason),
    }


def _call_active_provider_json(
    system_prompt: str,
    user_prompt: str,
    saved_config: Optional[Dict[str, Any]] = None,
    provider_override: str = "",
    model_override: str = "",
    timeout: float = 150.0,
    num_predict: int = 4096,
) -> Dict[str, Any]:
    cfg = merge_ai_config(saved_config)
    provider = (provider_override or str(cfg.get("provider") or "ollama")).strip().lower()

    if provider == "ollama":
        return _call_ollama(system_prompt, user_prompt, cfg, model_override, timeout, num_predict)
    if provider == "codex":
        return _call_codex_cli(system_prompt, user_prompt, cfg, model_override, timeout)
    if provider == "antigravity":
        return _call_antigravity_cli(system_prompt, user_prompt, cfg, model_override, timeout)
    if provider == "gemini_cli":
        return _call_gemini_or_claude_cli(system_prompt, user_prompt, cfg, model_override, timeout)
    if provider == "openai_api":
        return _call_openai_compat_api(system_prompt, user_prompt, cfg, model_override, timeout, num_predict)
    if provider == "gemini_api":
        return _call_gemini_rest_api(system_prompt, user_prompt, cfg, model_override, timeout, num_predict)
    raise ValueError(f"不支持的 AI 引擎类型：{provider}")


def test_ai_connection(saved_config: Optional[Dict[str, Any]] = None, provider_override: str = "", model_override: str = "") -> Dict[str, Any]:
    """Quick 1-sentence JSON ping to confirm the selected provider & credentials work end-to-end."""
    res = _call_active_provider_json(
        system_prompt='你是连接测试助手，只返回 JSON：{"ok": true, "greeting": "DJ USB Studio 连接成功"}',
        user_prompt="请返回上述测试 JSON。",
        saved_config=saved_config,
        provider_override=provider_override,
        model_override=model_override,
        timeout=45.0,
        num_predict=128,
    )
    return {
        "ok": True,
        "provider": res["provider"],
        "model": res["model"],
        "elapsed_sec": res["elapsed_sec"],
        "greeting": str((res["data"] or {}).get("greeting") or "连接成功"),
    }


# ==========================================
# Compact Track Formatting & DJ Workflows
# ==========================================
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
    provider: str = "",
    saved_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Ask active AI Music Director provider to craft a cohesive DJ set order, chapters & transition notes."""
    playable = [t for t in tracks if t.get("file_path")]
    if len(playable) < 2:
        raise ValueError("当前歌单至少需要 2 首已匹配本地音频的曲目才能执行 AI 音乐总监编排。")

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

    res = _call_active_provider_json(
        system_prompt,
        user_prompt,
        saved_config=saved_config,
        provider_override=provider,
        model_override=model,
        timeout=150.0,
        num_predict=4096,
    )
    raw = res["data"]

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
        "provider": res["provider"],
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
    provider: str = "",
    saved_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Ask active AI DJ Coach provider for bespoke transition guidance for Deck A -> Deck B."""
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

    res = _call_active_provider_json(
        system_prompt,
        user_prompt,
        saved_config=saved_config,
        provider_override=provider,
        model_override=model,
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
        "provider": res["provider"],
        "model": res["model"],
        "elapsed_sec": res["elapsed_sec"],
        "headline_zh": str(raw.get("headline_zh") or "AI 混音总监点评").strip(),
        "why_it_works_zh": str(raw.get("why_it_works_zh") or "").strip(),
        "pro_move_zh": str(raw.get("pro_move_zh") or "").strip(),
        "suggested_technique_id": sug_tech,
        "suggested_technique_name": MIX_TECHNIQUES[sug_tech]["short_zh"],
        "use_vocal_mute": use_vm,
    }
