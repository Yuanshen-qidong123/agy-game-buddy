"""agy-game-buddy local control console (stdlib only).

Serves a small browser UI on http://127.0.0.1:9890 that starts/stops the screenshot
daemon, edits config.json, tests capture / TTS and previews peek.jpg.

Run:
    python scripts/console_server.py
    python scripts/console_server.py --port 9890 --no-browser
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PLUGIN_ROOT / "config.json"
PEEK_PATH = PLUGIN_ROOT / "peek.jpg"
DAEMON_PY = PLUGIN_ROOT / "scripts" / "peek_daemon.py"
SAY_PY = PLUGIN_ROOT / "scripts" / "say.py"
DAEMON_LOG = PLUGIN_ROOT / "daemon.log"
DAEMON_PID = PLUGIN_ROOT / "daemon.pid"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9890
TTS_TEST_TEXT = "你好呀，语音播报测试成功。"
INTERVAL_MIN = 3
INTERVAL_MAX = 30

CONFIG_DEFAULTS = {
    "mode": "hotkey",
    "hotkey": "F9",
    "interval_sec": 8,
    "all_screens": False,
    "tts_enabled": False,
    "tts_url": "http://127.0.0.1:9880/tts",
}
HOTKEY_CHOICES = ("F8", "F9", "F10", "F12")


def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False


def normalize_config(raw) -> dict:
    if not isinstance(raw, dict):
        raw = {}
    mode = raw.get("mode")
    if mode not in ("hotkey", "auto"):
        mode = CONFIG_DEFAULTS["mode"]

    hotkey = str(raw.get("hotkey", CONFIG_DEFAULTS["hotkey"])).strip().upper()
    if hotkey not in HOTKEY_CHOICES:
        hotkey = CONFIG_DEFAULTS["hotkey"]

    try:
        interval = int(round(float(raw.get("interval_sec", CONFIG_DEFAULTS["interval_sec"]))))
    except (TypeError, ValueError):
        interval = CONFIG_DEFAULTS["interval_sec"]
    interval = max(INTERVAL_MIN, min(INTERVAL_MAX, interval))

    tts_url = str(raw.get("tts_url") or CONFIG_DEFAULTS["tts_url"]).strip()
    if not tts_url:
        tts_url = CONFIG_DEFAULTS["tts_url"]

    return {
        "mode": mode,
        "hotkey": hotkey,
        "interval_sec": interval,
        "all_screens": _to_bool(raw.get("all_screens", CONFIG_DEFAULTS["all_screens"])),
        "tts_enabled": _to_bool(raw.get("tts_enabled", CONFIG_DEFAULTS["tts_enabled"])),
        "tts_url": tts_url,
    }


def load_config() -> dict:
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    return normalize_config(raw)


def save_config(config: dict) -> None:
    text = json.dumps(normalize_config(config), ensure_ascii=False, indent=2) + "\n"
    temp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, CONFIG_PATH)
    except OSError:
        try:
            temp.unlink()
        except OSError:
            pass


def peek_info() -> dict:
    try:
        stat = PEEK_PATH.stat()
        return {
            "exists": True,
            "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "mtime_ts": stat.st_mtime,
            "size": stat.st_size,
        }
    except OSError:
        return {"exists": False, "mtime": None, "mtime_ts": 0, "size": 0}


class ConsoleApp:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.config = load_config()
        save_config(self.config)
        self.proc: subprocess.Popen | None = None

    # ---------- config ----------
    def get_config(self) -> dict:
        with self.lock:
            return dict(self.config)

    def update_config(self, patch: dict) -> dict:
        with self.lock:
            old = dict(self.config)
            merged = dict(old)
            if isinstance(patch, dict):
                for key in CONFIG_DEFAULTS:
                    if key in patch:
                        merged[key] = patch[key]
            new = normalize_config(merged)
            self.config = new
            save_config(new)
        daemon_keys = ("mode", "hotkey", "interval_sec", "all_screens")
        if any(old[key] != new[key] for key in daemon_keys):
            self._restart_if_running()
        return self.state()

    # ---------- daemon process ----------
    @staticmethod
    def _alive(pid: int) -> bool:
        if sys.platform == "win32":
            try:
                handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, int(pid))
            except Exception:
                return False
            if not handle:
                return False
            try:
                ctypes.windll.kernel32.CloseHandle(handle)
            except Exception:
                pass
            return True
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False

    @staticmethod
    def _read_pid() -> int | None:
        try:
            text = DAEMON_PID.read_text(encoding="utf-8").strip()
            return int(text) if text else None
        except (OSError, ValueError):
            return None

    @staticmethod
    def _write_pid(pid: int) -> None:
        try:
            DAEMON_PID.write_text(str(int(pid)), encoding="utf-8")
        except OSError:
            pass

    @staticmethod
    def _clear_pid() -> None:
        try:
            DAEMON_PID.unlink()
        except OSError:
            pass

    @staticmethod
    def _build_args(config: dict) -> list[str]:
        args = [sys.executable, str(DAEMON_PY), "--out", str(PEEK_PATH)]
        if config["mode"] == "hotkey":
            args += ["--mode", "hotkey", "--key", config["hotkey"]]
        else:
            args += ["--mode", "auto", "--interval", str(config["interval_sec"])]
        if config["all_screens"]:
            args.append("--all")
        return args

    def _status_locked(self) -> dict:
        if self.proc is not None:
            if self.proc.poll() is None:
                return {"running": True, "pid": self.proc.pid}
            self.proc = None
            self._clear_pid()
        pid = self._read_pid()
        if pid is not None and self._alive(pid):
            return {"running": True, "pid": pid}
        if pid is not None:
            self._clear_pid()
        return {"running": False, "pid": None}

    def status(self) -> dict:
        with self.lock:
            return self._status_locked()

    def start_daemon(self) -> dict:
        with self.lock:
            state = self._status_locked()
            if state["running"]:
                return state
            args = self._build_args(dict(self.config))
            env = os.environ.copy()
            env["PYTHONUTF8"] = "1"
            log = open(DAEMON_LOG, "w", encoding="utf-8")
            try:
                self.proc = subprocess.Popen(
                    args,
                    cwd=str(PLUGIN_ROOT),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    env=env,
                )
            finally:
                log.close()
            self._write_pid(self.proc.pid)
        time.sleep(0.35)
        with self.lock:
            if self.proc is not None and self.proc.poll() is not None:
                self.proc = None
                self._clear_pid()
            return self._status_locked()

    def stop_daemon(self) -> dict:
        with self.lock:
            proc = self.proc
            self.proc = None
            pid = self._read_pid()
            self._clear_pid()
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        elif proc is None and pid is not None and self._alive(pid):
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                pass
        return self.status()

    def _restart_if_running(self) -> None:
        with self.lock:
            running = self._status_locked()["running"]
        if running:
            self.stop_daemon()
            self.start_daemon()

    # ---------- one-shot tests ----------
    @staticmethod
    def _run_test(args: list[str], timeout: float) -> dict:
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        try:
            result = subprocess.run(
                args,
                cwd=str(PLUGIN_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "detail": f"超过 {timeout:g} 秒没完成，服务可能卡住了。"}
        except OSError as exc:
            return {"ok": False, "detail": str(exc)}
        detail = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part and part.strip())
        return {"ok": result.returncode == 0, "detail": detail[-500:]}

    def test_capture(self) -> dict:
        with self.lock:
            config = dict(self.config)
        args = [sys.executable, str(DAEMON_PY), "--once", "--out", str(PEEK_PATH)]
        if config["all_screens"]:
            args.append("--all")
        return self._run_test(args, timeout=30)

    def test_tts(self) -> dict:
        with self.lock:
            config = dict(self.config)
        args = [sys.executable, str(SAY_PY), TTS_TEST_TEXT, "--tts-url", config["tts_url"]]
        return self._run_test(args, timeout=200)

    # ---------- state ----------
    @staticmethod
    def log_tail(max_lines: int = 10) -> list[str]:
        try:
            text = DAEMON_LOG.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        return text.splitlines()[-max_lines:]

    def state(self) -> dict:
        with self.lock:
            config = dict(self.config)
            daemon = self._status_locked()
        return {
            "config": config,
            "daemon": daemon,
            "peek": peek_info(),
            "log": self.log_tail(),
            "python": sys.executable,
            "plugin_root": str(PLUGIN_ROOT),
        }


class Handler(BaseHTTPRequestHandler):
    server_version = "agy-game-buddy-console/0.1"

    @property
    def app(self) -> ConsoleApp:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args) -> None:  # keep the console quiet while polling
        return

    def _send(self, code: int, body, content_type: str) -> None:
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, payload: dict, code: int = 200) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send(200, PAGE_HTML, "text/html; charset=utf-8")
        elif path == "/api/state":
            self._json(self.app.state())
        elif path == "/peek.jpg":
            try:
                data = PEEK_PATH.read_bytes()
            except OSError:
                self._send(404, "还没有截图", "text/plain; charset=utf-8")
                return
            self._send(200, data, "image/jpeg")
        elif path == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
        else:
            self._send(404, "not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if 0 < length <= 1_000_000 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(payload, dict):
                payload = {}
        except (ValueError, UnicodeDecodeError):
            self._json({"error": "请求格式不对"}, 400)
            return

        try:
            if path == "/api/config":
                self._json(self.app.update_config(payload))
            elif path == "/api/daemon/start":
                status = self.app.start_daemon()
                if status["running"]:
                    self._json(self.app.state())
                else:
                    tail = "\n".join(self.app.log_tail()[-6:])
                    self._json(
                        {"error": "截屏守护没起来，看看日志：\n" + (tail or "（没有日志）"), "state": self.app.state()},
                        500,
                    )
            elif path == "/api/daemon/stop":
                self.app.stop_daemon()
                self._json(self.app.state())
            elif path == "/api/capture":
                self._json(self.app.test_capture())
            elif path == "/api/tts-test":
                self._json(self.app.test_tts())
            else:
                self._json({"error": "not found"}, 404)
        except Exception as exc:  # keep the server alive on unexpected errors
            self._json({"error": str(exc)}, 500)


PAGE_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AGY 游戏陪玩 · 控制台</title>
<style>
:root{
  --bg:#f2f5fb; --card:#fff; --ink:#1b2333; --muted:#7c869c; --line:#e7eaf3;
  --accent:#5b6cff; --accent2:#8b5cf6; --ok:#12a56f; --danger:#e5484d; --off:#9aa3b5;
  --shadow:0 12px 32px rgba(30,42,90,.08); --radius:18px;
}
*{box-sizing:border-box}
body{
  margin:0; color:var(--ink);
  font-family:"Segoe UI","Microsoft YaHei",system-ui,-apple-system,sans-serif;
  background:
    radial-gradient(1000px 520px at 8% -10%, #dfe6ff 0%, transparent 60%),
    radial-gradient(900px 520px at 100% 0%, #ffe7f1 0%, transparent 55%),
    var(--bg);
  min-height:100vh;
}
.wrap{max-width:1180px;margin:0 auto;padding:26px 20px 42px}
.top{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:20px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:12px}
.logo{width:46px;height:46px;border-radius:14px;display:grid;place-items:center;font-size:24px;
  background:linear-gradient(135deg,#e6e9ff,#f8e5ff);box-shadow:var(--shadow)}
.brand h1{margin:0;font-size:20px;letter-spacing:.2px}
.brand p{margin:2px 0 0;font-size:12.5px;color:var(--muted)}
.pill{display:flex;align-items:center;gap:8px;padding:8px 14px;border-radius:999px;background:#fff;
  border:1px solid var(--line);font-size:13.5px;color:var(--muted);box-shadow:var(--shadow)}
.pill .dot{width:9px;height:9px;border-radius:50%;background:var(--off);box-shadow:0 0 0 4px rgba(154,163,181,.15)}
.pill.running{color:#0d8a5f}
.pill.running .dot{background:var(--ok);box-shadow:0 0 0 4px rgba(18,165,111,.15)}
.layout{display:grid;grid-template-columns:minmax(0,1.08fr) minmax(0,.92fr);gap:18px;align-items:start}
@media (max-width:900px){.layout{grid-template-columns:1fr}}
.col{display:flex;flex-direction:column;gap:16px;min-width:0}
.card{background:var(--card);border:1px solid rgba(231,234,243,.9);border-radius:var(--radius);
  box-shadow:var(--shadow);padding:18px 18px 16px}
.card-head{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin-bottom:12px}
.card-head h2{margin:0;font-size:15px;font-weight:650}
.hint{font-size:12px;color:var(--muted)}
.row{display:flex;gap:10px;flex-wrap:wrap;margin-top:10px}
button{font:inherit}
.btn{appearance:none;border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:12px;
  padding:10px 16px;font-size:13.5px;font-weight:600;cursor:pointer;
  transition:transform .08s ease, box-shadow .15s ease, opacity .15s}
.btn:hover:not(:disabled){transform:translateY(-1px);box-shadow:0 6px 16px rgba(40,55,110,.10)}
.btn:disabled{opacity:.45;cursor:not-allowed}
.btn.primary{color:#fff;border:0;background:linear-gradient(135deg,var(--accent),var(--accent2));
  box-shadow:0 8px 18px rgba(91,108,255,.28)}
.btn.ghost{background:#f6f7fc}
.meta{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:14px 0 2px;font-size:13px}
.meta div{background:#f7f8fd;border:1px solid var(--line);border-radius:12px;padding:10px 12px;
  display:flex;flex-direction:column;gap:3px;min-width:0}
.meta span{color:var(--muted);font-size:12px}
.meta b{font-weight:650;overflow-wrap:anywhere}
.meta b.ok{color:#0d8a5f}
.meta b.off{color:var(--muted)}
.segmented{display:flex;gap:6px;background:#f1f3fa;border-radius:14px;padding:5px}
.segmented button{flex:1;border:0;background:transparent;padding:10px 8px;border-radius:10px;cursor:pointer;
  font-size:13.5px;font-weight:600;color:var(--muted);transition:all .15s}
.segmented button.active{background:#fff;color:var(--ink);box-shadow:0 3px 10px rgba(40,55,110,.10)}
.field{display:flex;flex-direction:column;gap:6px;margin-top:14px;font-size:13px}
.field label{font-weight:600;display:flex;justify-content:space-between;align-items:center}
.field b{color:var(--accent);font-weight:650}
select,input[type=text]{font:inherit;font-size:13.5px;padding:9px 11px;border-radius:11px;border:1px solid var(--line);
  background:#fbfcff;color:var(--ink);outline:none;width:100%}
select:focus,input[type=text]:focus{border-color:#b9c2ff;box-shadow:0 0 0 3px rgba(91,108,255,.12)}
input[type=range]{width:100%;accent-color:var(--accent)}
.help{margin:6px 0 0;font-size:12px;color:var(--muted);line-height:1.55}
.switch-row{display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:13.5px;
  font-weight:600;cursor:pointer}
.switch-row input{display:none}
.switch{width:44px;height:26px;border-radius:999px;background:#dfe3ee;position:relative;transition:background .18s;flex:none}
.switch::after{content:"";position:absolute;top:3px;left:3px;width:20px;height:20px;border-radius:50%;background:#fff;
  box-shadow:0 1px 3px rgba(20,30,60,.25);transition:transform .18s}
.switch-row input:checked + .switch{background:linear-gradient(135deg,var(--accent),var(--accent2))}
.switch-row input:checked + .switch::after{transform:translateX(18px)}
.preview-card{position:sticky;top:20px}
@media (max-width:900px){.preview-card{position:static}}
.preview{position:relative;background:#f4f6fc;border:1px dashed #d5dbec;border-radius:14px;min-height:230px;
  display:flex;align-items:center;justify-content:center;overflow:hidden}
.preview img{display:none;width:100%;height:auto}
.empty{text-align:center;color:var(--muted);font-size:13px;line-height:1.7;padding:28px 16px}
.empty small{font-size:12px;color:#9aa3b5}
.log-card summary{cursor:pointer;font-size:13.5px;font-weight:650;list-style:none;
  display:flex;align-items:center;justify-content:space-between}
.log-card summary::-webkit-details-marker{display:none}
.log-card summary::after{content:"展开";font-size:12px;font-weight:500;color:var(--muted)}
.log-card[open] summary::after{content:"收起"}
.log-card pre{margin:12px 0 0;max-height:190px;overflow:auto;background:#0f1526;color:#cfd6ff;border-radius:12px;
  padding:12px;font-size:11.5px;line-height:1.6;white-space:pre-wrap;word-break:break-all}
.toast{position:fixed;left:50%;bottom:26px;transform:translate(-50%,20px);opacity:0;pointer-events:none;
  background:#1c2333;color:#fff;padding:11px 18px;border-radius:999px;font-size:13.5px;
  box-shadow:0 14px 34px rgba(20,30,60,.25);transition:all .22s ease;z-index:10;max-width:min(90vw,560px)}
.toast.show{opacity:1;transform:translate(-50%,0)}
.toast.err{background:#c7343a}
</style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <div class="brand">
      <div class="logo">🎮</div>
      <div>
        <h1>AGY 游戏陪玩控制台</h1>
        <p>反重力插件 agy-game-buddy · 只在本机 127.0.0.1 运行</p>
      </div>
    </div>
    <div class="pill" id="statusPill"><span class="dot"></span><span id="statusText">连接中…</span></div>
  </div>

  <div class="layout">
    <div class="col">
      <div class="card">
        <div class="card-head"><h2>截屏守护</h2><span class="hint" id="daemonModeHint">—</span></div>
        <div class="row">
          <button class="btn primary" id="btnStart" type="button">▶ 启动</button>
          <button class="btn ghost" id="btnStop" type="button">■ 停止</button>
        </div>
        <div class="meta">
          <div><span>运行状态</span><b id="daemonState" class="off">已停止</b></div>
          <div><span>最后截屏</span><b id="lastShot">还没有</b></div>
        </div>
        <div class="row">
          <button class="btn" id="btnCapture" type="button">立即截一帧测试</button>
        </div>
        <p class="help">守护进程在后台抓屏，把画面存成 peek.jpg（长边 1280）。启动后按热键，或者等定时抓屏，右边预览就会更新。</p>
      </div>

      <div class="card">
        <div class="card-head"><h2>截屏模式</h2><span class="hint">切模式会自动重启守护</span></div>
        <div class="segmented" id="modeSeg">
          <button type="button" data-mode="hotkey">F9 省额度模式</button>
          <button type="button" data-mode="auto">定时实时模式</button>
        </div>
        <div class="field" id="fieldHotkey">
          <label>热键</label>
          <select id="hotkey">
            <option value="F8">F8</option>
            <option value="F9">F9</option>
            <option value="F10">F10</option>
            <option value="F12">F12</option>
          </select>
          <p class="help">按下热键才截一张，轻“嘀”一声，适合滚动额度用户。</p>
        </div>
        <div class="field" id="fieldInterval">
          <label>间隔 <b id="intervalLabel">8 秒</b></label>
          <input type="range" id="interval" min="3" max="30" step="1" value="8">
          <p class="help">每隔这么多秒自动看一次屏，适合无限额度或本地视觉模型；画面几乎没变时不会重复写盘。</p>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><h2>截屏范围</h2></div>
        <label class="switch-row">
          <span>截取所有屏幕（多屏）</span>
          <input type="checkbox" id="allScreens">
          <span class="switch"></span>
        </label>
        <p class="help">关掉只截主屏；打开会把副屏也拼进来。</p>
      </div>

      <div class="card">
        <div class="card-head"><h2>语音播报</h2><span class="hint">默认关闭，纯文字</span></div>
        <label class="switch-row">
          <span>启用本地语音</span>
          <input type="checkbox" id="ttsEnabled">
          <span class="switch"></span>
        </label>
        <div class="field">
          <label>TTS 地址</label>
          <input type="text" id="ttsUrl" placeholder="http://127.0.0.1:9880/tts">
        </div>
        <div class="row">
          <button class="btn" id="btnTtsTest" type="button">试听语音测试</button>
        </div>
        <p class="help">开启后陪玩时 AI 会读 config.json 的 tts_enabled，用本地 TTS 念一句点评；关掉就纯文字。玩大型 3D 游戏时建议关掉，TTS 会临时占用显存。</p>
      </div>
    </div>

    <div class="col">
      <div class="card preview-card">
        <div class="card-head"><h2>最新画面</h2><span class="hint" id="peekMeta"></span></div>
        <div class="preview">
          <img id="peekImg" alt="peek.jpg 预览">
          <div class="empty" id="peekEmpty">还没有截图<br><small>启动守护后按一下热键，或点“立即截一帧测试”</small></div>
        </div>
        <p class="help">每 2 秒自动刷新一次。</p>
      </div>
      <details class="card log-card">
        <summary>运行日志</summary>
        <pre id="logBox">暂无日志</pre>
      </details>
    </div>
  </div>
</div>
<div class="toast" id="toast"></div>

<script>
const $ = (id) => document.getElementById(id);
let state = null;

function toast(text, kind) {
  const el = $('toast');
  el.textContent = text;
  el.className = 'toast show' + (kind === 'err' ? ' err' : '');
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => { el.className = 'toast'; }, 2800);
}

async function api(path, body) {
  const init = { method: body === undefined ? 'GET' : 'POST' };
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body);
  }
  const response = await fetch(path, init);
  let data = {};
  try { data = await response.json(); } catch (err) { data = {}; }
  if (!response.ok) throw new Error(data.error || ('请求失败 ' + response.status));
  return data;
}

function render() {
  if (!state) return;
  const c = state.config;
  const d = state.daemon;
  $('statusPill').classList.toggle('running', d.running);
  $('statusText').textContent = d.running ? '截屏守护运行中' : '截屏守护已停止';
  $('daemonState').textContent = d.running ? ('运行中 · PID ' + d.pid) : '已停止';
  $('daemonState').className = d.running ? 'ok' : 'off';
  $('lastShot').textContent = state.peek.exists ? state.peek.mtime : '还没有';
  $('daemonModeHint').textContent = c.mode === 'hotkey' ? ('热键 ' + c.hotkey) : ('每 ' + c.interval_sec + ' 秒');
  $('btnStart').disabled = d.running;
  $('btnStop').disabled = !d.running;

  document.querySelectorAll('#modeSeg button').forEach((b) => {
    b.classList.toggle('active', b.dataset.mode === c.mode);
  });
  $('fieldHotkey').style.display = c.mode === 'hotkey' ? '' : 'none';
  $('fieldInterval').style.display = c.mode === 'auto' ? '' : 'none';
  $('hotkey').value = c.hotkey;
  if (document.activeElement !== $('interval')) {
    $('interval').value = c.interval_sec;
    $('intervalLabel').textContent = c.interval_sec + ' 秒';
  }
  $('allScreens').checked = c.all_screens;
  $('ttsEnabled').checked = c.tts_enabled;
  if (document.activeElement !== $('ttsUrl')) $('ttsUrl').value = c.tts_url;
  $('peekMeta').textContent = state.peek.exists ? state.peek.mtime : '';
  $('logBox').textContent = (state.log && state.log.length) ? state.log.join('\n') : '暂无日志';
}

function refreshPeek() {
  const probe = new Image();
  probe.onload = () => {
    $('peekImg').src = probe.src;
    $('peekImg').style.display = 'block';
    $('peekEmpty').style.display = 'none';
  };
  probe.onerror = () => {
    $('peekImg').style.display = 'none';
    $('peekEmpty').style.display = 'block';
  };
  probe.src = '/peek.jpg?t=' + Date.now();
}

async function refresh() {
  try {
    state = await api('/api/state');
    render();
    refreshPeek();
  } catch (err) {
    $('statusPill').classList.remove('running');
    $('statusText').textContent = '控制台连接断开';
  }
}

async function saveConfig(patch, message) {
  try {
    state = await api('/api/config', patch);
    render();
    if (message) toast(message);
  } catch (err) {
    toast(err.message, 'err');
    refresh();
  }
}

document.querySelectorAll('#modeSeg button').forEach((b) => {
  b.addEventListener('click', () => saveConfig({ mode: b.dataset.mode }, '已切换为' + (b.dataset.mode === 'hotkey' ? 'F9 省额度模式' : '定时实时模式')));
});
$('hotkey').addEventListener('change', (e) => saveConfig({ hotkey: e.target.value }, '热键已改为 ' + e.target.value));
$('interval').addEventListener('input', (e) => { $('intervalLabel').textContent = e.target.value + ' 秒'; });
$('interval').addEventListener('change', (e) => saveConfig({ interval_sec: Number(e.target.value) }, '间隔已设为 ' + e.target.value + ' 秒'));
$('allScreens').addEventListener('change', (e) => saveConfig({ all_screens: e.target.checked }, e.target.checked ? '已切到多屏' : '已切回主屏'));
$('ttsEnabled').addEventListener('change', (e) => saveConfig({ tts_enabled: e.target.checked }, e.target.checked ? '本地语音已开启' : '已切回纯文字'));
$('ttsUrl').addEventListener('change', (e) => saveConfig({ tts_url: e.target.value.trim() }, 'TTS 地址已保存'));

$('btnStart').addEventListener('click', async () => {
  $('btnStart').disabled = true;
  try { await api('/api/daemon/start', {}); toast('截屏守护已启动'); }
  catch (err) { toast(err.message, 'err'); }
  finally { refresh(); }
});

$('btnStop').addEventListener('click', async () => {
  try { await api('/api/daemon/stop', {}); toast('截屏守护已停止'); }
  catch (err) { toast(err.message, 'err'); }
  finally { refresh(); }
});

$('btnCapture').addEventListener('click', async () => {
  const btn = $('btnCapture');
  btn.disabled = true;
  btn.textContent = '截屏中…';
  try {
    const r = await api('/api/capture', {});
    toast(r.ok ? '截好了，看右边预览' : ('截屏失败：' + (r.detail || '未知错误')), r.ok ? '' : 'err');
  } catch (err) { toast(err.message, 'err'); }
  finally { btn.disabled = false; btn.textContent = '立即截一帧测试'; refresh(); }
});

$('btnTtsTest').addEventListener('click', async () => {
  const btn = $('btnTtsTest');
  btn.disabled = true;
  btn.textContent = '试听中…';
  try {
    const r = await api('/api/tts-test', {});
    toast(r.ok ? '语音服务正常，应该听到了' : ('语音失败：' + (r.detail || '未知错误').slice(0, 160)), r.ok ? '' : 'err');
  } catch (err) { toast(err.message, 'err'); }
  finally { btn.disabled = false; btn.textContent = '试听语音测试'; }
});

refresh();
setInterval(refresh, 2000);
</script>
</body>
</html>
"""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="agy-game-buddy 本地可视化控制台（默认 http://127.0.0.1:9890）。")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"监听端口（默认 {DEFAULT_PORT}）。")
    parser.add_argument("--no-browser", action="store_true", help="启动时不自动打开浏览器。")
    args = parser.parse_args(argv)

    app = ConsoleApp()
    try:
        server = ThreadingHTTPServer((DEFAULT_HOST, args.port), Handler)
    except OSError as exc:
        print(f"[console] 端口 {args.port} 启动失败: {exc}", file=sys.stderr)
        print("[console] 是不是已经开了一个控制台？关掉旧的或换 --port 试试。", file=sys.stderr)
        return 1
    server.app = app  # type: ignore[attr-defined]

    url = f"http://{DEFAULT_HOST}:{args.port}/"
    print(f"[console] 控制台已启动: {url}", flush=True)
    print(f"[console] 配置: {CONFIG_PATH}", flush=True)
    print("[console] 按 Ctrl+C 退出（会一并停止截屏守护）。", flush=True)

    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\n[console] 正在退出…")
    finally:
        app.stop_daemon()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
