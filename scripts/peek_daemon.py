"""agy-game-buddy desktop screenshot daemon.

Only Python stdlib + Pillow are required. Windows only for hotkey mode.

Modes:
  --mode hotkey --key F9      Grab the screen when the key is pressed (default).
  --mode auto --interval 8    Grab the screen every N seconds; skip writing when
                              the picture barely changed (--min-change, 0 disables).
  --wait-change               Do not grab: wait until peek.jpg changes, then exit.
                              Exit code 0 = new picture, 3 = timeout. Used by the
                              agent skill to re-arm its watch loop.
  --once                      Grab once, save, and exit (console "capture now" button).

The hotkey is read through user32.GetAsyncKeyState, which polls the system-wide key
state, so games that swallow keys cannot block it.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageGrab, ImageStat

try:
    import winsound
except ImportError:  # non-Windows
    winsound = None

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = PLUGIN_ROOT / "peek.jpg"
PID_FILE = PLUGIN_ROOT / "daemon.pid"
MAX_LONG_SIDE = 1280
JPEG_QUALITY = 85
DIFF_SIZE = (64, 36)
POLL_SECONDS = 0.05
WAIT_TIMEOUT_EXIT = 3

# Named virtual keys; F1..F24 are handled separately, 0xNN hex codes are accepted too.
KEY_NAMES = {
    "TAB": 0x09,
    "ENTER": 0x0D,
    "ESC": 0x1B,
    "SPACE": 0x20,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "END": 0x23,
    "HOME": 0x24,
    "PRINTSCREEN": 0x2C,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "PAUSE": 0x13,
    "SCROLLLOCK": 0x91,
}


def parse_key(name: str) -> int:
    """Turn a friendly key name such as F9 / PRINTSCREEN / 0x78 into a virtual-key code."""
    text = name.strip().upper().replace(" ", "")
    if text.startswith("0X"):
        try:
            vk = int(text, 16)
        except ValueError:
            vk = -1
        if 1 <= vk <= 254:
            return vk
    if text in KEY_NAMES:
        return KEY_NAMES[text]
    if text.startswith("F") and text[1:].isdigit():
        number = int(text[1:])
        if 1 <= number <= 24:
            return 0x70 + number - 1
    raise ValueError(
        f"不认识的按键 {name!r}。可用：F1-F24、PRINTSCREEN、PAUSE、HOME、END、"
        "INSERT、DELETE、PAGEUP、PAGEDOWN、SCROLLLOCK、0x78 这类虚拟键码。"
    )


def grab_screen(all_screens: bool) -> Image.Image:
    """Grab the primary screen (or all screens) and shrink the long side to <= 1280."""
    image = ImageGrab.grab(all_screens=all_screens)
    width, height = image.size
    longest = max(width, height)
    if longest > MAX_LONG_SIDE:
        scale = MAX_LONG_SIDE / longest
        image = image.resize(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.LANCZOS,
        )
    return image.convert("RGB")


def save_jpeg(image: Image.Image, path: Path) -> None:
    """Write atomically so the reader never sees a half-written peek.jpg."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        image.save(temp, "JPEG", quality=JPEG_QUALITY)
        os.replace(temp, path)
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass


def diff_thumb(image: Image.Image) -> Image.Image:
    return image.convert("L").resize(DIFF_SIZE, Image.BILINEAR)


def diff_score(previous: Image.Image, current: Image.Image) -> float:
    """Mean absolute luminance difference, 0..255."""
    return ImageStat.Stat(ImageChops.difference(previous, current)).mean[0]


def beep(no_beep: bool) -> None:
    if no_beep or winsound is None:
        return
    try:
        winsound.Beep(1000, 70)
    except Exception:
        pass


def write_pid_file() -> None:
    """Let console_server.py see daemons started from a .bat file too."""
    try:
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass


def clear_pid_file() -> None:
    try:
        if PID_FILE.exists() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
            PID_FILE.unlink()
    except OSError:
        pass


def run_hotkey(args: argparse.Namespace, out_path: Path, vk: int, key_label: str) -> int:
    if sys.platform != "win32":
        print("[peek] 热键模式只支持 Windows。", file=sys.stderr)
        return 1

    user32 = ctypes.windll.user32
    was_down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
    print(f"[peek] 热键模式：按 {key_label} 截图，Ctrl+C 退出。输出 -> {out_path}", flush=True)

    write_pid_file()
    count = 0
    try:
        while True:
            down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
            if down and not was_down:
                try:
                    image = grab_screen(args.all)
                    save_jpeg(image, out_path)
                    count += 1
                    print(
                        f"[peek] #{count} {datetime.now():%H:%M:%S} 已保存 {out_path} "
                        f"({image.width}x{image.height})",
                        flush=True,
                    )
                    beep(args.no_beep)
                except Exception as exc:  # keep the daemon alive on transient failures
                    print(f"[peek] 截屏失败: {exc}", flush=True)
            was_down = down
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print("\n[peek] 已停止。")
        return 0
    finally:
        clear_pid_file()


def run_auto(args: argparse.Namespace, out_path: Path) -> int:
    interval = max(0.5, args.interval)
    print(f"[peek] 实时模式：每 {interval:g} 秒抓屏，Ctrl+C 退出。输出 -> {out_path}", flush=True)
    if args.min_change > 0:
        print(f"[peek] 画面差异阈值 {args.min_change:g}（0-255），几乎没变时跳过写盘。", flush=True)

    write_pid_file()
    count = 0
    previous = None
    try:
        while True:
            started = time.monotonic()
            try:
                image = grab_screen(args.all)
            except Exception as exc:
                print(f"[peek] 抓屏失败: {exc}", flush=True)
                image = None

            if image is not None:
                thumb = diff_thumb(image)
                changed = (
                    previous is None
                    or args.min_change <= 0
                    or diff_score(previous, thumb) >= args.min_change
                )
                if changed:
                    try:
                        save_jpeg(image, out_path)
                        count += 1
                        previous = thumb
                        print(
                            f"[peek] #{count} {datetime.now():%H:%M:%S} 已保存 {out_path} "
                            f"({image.width}x{image.height})",
                            flush=True,
                        )
                    except Exception as exc:
                        print(f"[peek] 保存失败: {exc}", flush=True)

            delay = interval - (time.monotonic() - started)
            if delay > 0:
                time.sleep(delay)
    except KeyboardInterrupt:
        print("\n[peek] 已停止。")
        return 0
    finally:
        clear_pid_file()


def _read_marker(marker: Path) -> float | None:
    try:
        text = marker.read_text(encoding="utf-8").strip()
        return float(text) if text else None
    except (OSError, ValueError):
        return None


def _write_marker(marker: Path, mtime: float) -> None:
    try:
        marker.write_text(repr(mtime), encoding="utf-8")
    except OSError:
        pass


def run_wait(out_path: Path, timeout: float) -> int:
    """Block until peek.jpg changes, then exit 0; exit 3 on timeout.

    A small peek.jpg.seen marker remembers the last reported frame, so a picture
    captured while the agent was busy still wakes the next wait (not lost).
    """
    marker = out_path.with_name(out_path.name + ".seen")
    baseline = _read_marker(marker)
    if baseline is None:
        try:
            baseline = out_path.stat().st_mtime if out_path.exists() else 0.0
        except OSError:
            baseline = 0.0
        _write_marker(marker, baseline)

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if out_path.exists():
                mtime = out_path.stat().st_mtime
                if mtime > baseline:
                    _write_marker(marker, mtime)
                    print(f"[peek] 新画面已就绪：{out_path}")
                    return 0
        except OSError:
            pass
        time.sleep(0.3)

    print(f"[peek] {timeout:g} 秒内没有新画面。")
    return WAIT_TIMEOUT_EXIT


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="agy-game-buddy 桌面截屏守护：热键模式或实时模式，把画面存成 peek.jpg（长边 <= 1280）。"
    )
    parser.add_argument(
        "--mode",
        choices=("hotkey", "auto"),
        default="hotkey",
        help="hotkey=按键才截图（默认，省额度）；auto=定时自动截图（实时模式）。",
    )
    parser.add_argument("--key", default="F9", help="热键模式的按键名或 0x 虚拟键码（默认 F9）。")
    parser.add_argument("--interval", type=float, default=8.0, help="auto 模式的抓屏间隔秒数（默认 8）。")
    parser.add_argument(
        "--min-change",
        type=float,
        default=0.5,
        help="auto 模式的画面差异阈值 0-255，低于它就跳过写盘；0 表示每次都写（默认 0.5）。",
    )
    parser.add_argument("--all", action="store_true", help="截取所有屏幕（默认只截主屏）。")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="输出 JPEG 路径（默认插件目录下的 peek.jpg）。")
    parser.add_argument("--no-beep", action="store_true", help="热键模式截图成功时不响。")
    parser.add_argument(
        "--wait-change",
        action="store_true",
        help="不截屏：等 peek.jpg 更新后退出（0=已更新，3=超时），给技能续挂监听用。",
    )
    parser.add_argument("--timeout", type=float, default=60.0, help="--wait-change 的等待秒数（默认 60）。")
    parser.add_argument("--once", action="store_true", help="只抓一帧保存后立刻退出（控制台“立即截一帧测试”用）。")
    args = parser.parse_args(argv)
    args.out = args.out.expanduser()

    if args.once:
        try:
            image = grab_screen(args.all)
            save_jpeg(image, args.out)
        except Exception as exc:
            print(f"[peek] 截屏失败: {exc}", file=sys.stderr)
            return 1
        beep(args.no_beep)
        print(f"[peek] 已保存 {args.out} ({image.width}x{image.height})")
        return 0

    if args.wait_change:
        return run_wait(args.out, max(1.0, args.timeout))

    if args.mode == "hotkey":
        try:
            vk = parse_key(args.key)
        except ValueError as exc:
            parser.error(str(exc))
        return run_hotkey(args, args.out, vk, args.key.strip().upper())

    return run_auto(args, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
