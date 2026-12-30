#!/usr/bin/env python3
"""Single-entry cross-platform desktop launcher for DJ USB Studio (macOS & Windows 11).

- Default invocation: checks/starts the background FastAPI server on 127.0.0.1:17890
  (detached cleanly so macOS Dock icons never bounce or hang), waits for /api/health
  bypassing any OS HTTP proxy, opens & activates the chromeless desktop window, then exits 0.
- `--server` invocation: runs the actual Uvicorn server and writes/cleans `data/server.pid`.
"""

from __future__ import annotations

import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"
PORT = 17890
URL = f"http://{HOST}:{PORT}"

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
PID_FILE = DATA_DIR / "server.pid"
SERVER_LOG = DATA_DIR / "server.log"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Direct opener that ignores macOS/Windows system proxies (Clash/Surge/etc.) for localhost checks
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def is_server_alive(timeout: float = 0.6) -> bool:
    try:
        with _DIRECT_OPENER.open(f"{URL}/api/health", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def is_port_in_use() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((HOST, PORT)) == 0


def _cleanup_stale_pid() -> None:
    """If a previous server PID is wedged/unresponsive on the port, terminate it cleanly."""
    if not PID_FILE.is_file():
        return
    try:
        old_pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        if old_pid > 0 and old_pid != os.getpid():
            os.kill(old_pid, signal.SIGTERM)
            time.sleep(0.35)
    except Exception:
        pass
    try:
        PID_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def open_desktop_window() -> None:
    """Open URL in Chrome/Edge --app chromeless desktop mode and bring it to foreground."""
    sys_name = platform.system()
    if sys_name == "Darwin":
        mac_browsers = [
            ("Google Chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            ("Microsoft Edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            ("Brave Browser", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
        ]
        for app_name, exe in mac_browsers:
            if os.path.isfile(exe):
                try:
                    subprocess.Popen(
                        [exe, f"--app={URL}", "--new-window", "--window-size=1420,900"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    # Ensure macOS brings the newly created app window to the front immediately
                    time.sleep(0.25)
                    subprocess.run(
                        ["osascript", "-e", f'tell application "{app_name}" to activate'],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=3,
                    )
                    return
                except Exception:
                    continue
        subprocess.Popen(["open", URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return

    candidates = []
    if sys_name == "Windows":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(local_app, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
        ]
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    for exe in candidates:
        if os.path.isfile(exe):
            try:
                kwargs: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
                if sys_name == "Windows":
                    kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
                else:
                    kwargs["start_new_session"] = True
                subprocess.Popen([exe, f"--app={URL}", "--new-window", "--window-size=1420,900"], **kwargs)
                return
            except Exception:
                continue

    webbrowser.open(URL)


def _spawn_detached_server() -> None:
    """Spawn `launch.py --server` completely detached from the launcher process."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    log_fp = open(SERVER_LOG, "a", encoding="utf-8")
    env = os.environ.copy()
    env.setdefault("NO_PROXY", "127.0.0.1,localhost")

    cmd = [sys.executable, str(Path(__file__).resolve()), "--server"]
    sys_name = platform.system()
    if sys_name == "Windows":
        subprocess.Popen(
            cmd,
            cwd=str(ROOT_DIR),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log_fp,
            stderr=log_fp,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW,
            close_fds=True,
        )
    else:
        subprocess.Popen(
            cmd,
            cwd=str(ROOT_DIR),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log_fp,
            stderr=log_fp,
            start_new_session=True,
            close_fds=True,
        )
    log_fp.close()


def _run_server() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")

    import uvicorn
    from backend.server import app

    try:
        uvicorn.run(
            app,
            host=HOST,
            port=PORT,
            log_level="warning",
        )
    finally:
        try:
            if PID_FILE.is_file() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                PID_FILE.unlink(missing_ok=True)
        except Exception:
            pass


def main() -> None:
    if "--server" in sys.argv:
        _run_server()
        return

    # 1. Already healthy -> open & focus desktop window immediately and exit launcher!
    if is_server_alive():
        open_desktop_window()
        return

    # 2. Port occupied by a wedged/stale server -> clean up stale PID before relaunching
    if is_port_in_use():
        _cleanup_stale_pid()

    # 3. Spawn background server detached so macOS Dock icon never hangs or bounces
    _spawn_detached_server()

    # 4. Wait until FastAPI health endpoint responds (usually < 0.8s, max 12s)
    deadline = time.monotonic() + 12.0
    while time.monotonic() < deadline:
        if is_server_alive(timeout=0.4):
            break
        time.sleep(0.12)

    open_desktop_window()


if __name__ == "__main__":
    main()
