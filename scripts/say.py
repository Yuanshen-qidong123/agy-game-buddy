"""Optional local TTS playback for agy-game-buddy.

POST {"text": "..."} to a local TTS HTTP service (default http://127.0.0.1:9880/tts),
receive WAV bytes and play them with winsound. No TTS service? Use --text-only, or
just answer in text.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path

try:
    import winsound
except ImportError:  # non-Windows
    winsound = None

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TTS_URL = "http://127.0.0.1:9880/tts"
DEFAULT_WAV_DIR = PLUGIN_ROOT / "outputs" / "tts"


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="用本地 TTS 服务把一句话念出来；没有服务时用 --text-only 走纯文字模式。"
    )
    parser.add_argument("text", help="要念的内容。")
    parser.add_argument(
        "--tts-url",
        default=DEFAULT_TTS_URL,
        help=f"本地 TTS 服务地址（默认 {DEFAULT_TTS_URL}）。",
    )
    parser.add_argument("--voice", help="参考音色 WAV 路径（透传给服务的 ref_audio_path，可省略用服务默认音色）。")
    parser.add_argument("--out", type=Path, help="另存一份 WAV 到指定路径。")
    parser.add_argument("--no-play", action="store_true", help="只合成不播放（不指定 --out 时自动存到 outputs/tts/）。")
    parser.add_argument("--text-only", action="store_true", help="纯文字模式：不调用 TTS，直接把文字打印出来。")
    parser.add_argument("--timeout", type=float, default=180.0, help="请求超时秒数（默认 180）。")
    return parser.parse_args(argv)


def fetch_wav(url: str, text: str, voice: str | None, timeout: float) -> bytes:
    payload: dict = {"text": text}
    if voice:
        payload["ref_audio_path"] = voice
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def play(path: Path) -> None:
    if winsound is None:
        raise RuntimeError("当前系统没有 winsound，不能播放音频。")
    winsound.PlaySound(str(path), winsound.SND_FILENAME)


def main(argv=None) -> int:
    args = parse_args(argv)

    if args.text_only:
        print(args.text)
        return 0

    try:
        wav = fetch_wav(args.tts_url, args.text, args.voice, args.timeout)
    except Exception as exc:
        print(f"[say] TTS 服务调用失败: {exc}", file=sys.stderr)
        print("[say] 本地 TTS 服务可能没启动；可改用 --text-only 或直接文字回复。", file=sys.stderr)
        return 1

    saved: Path | None = None
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(wav)
        saved = args.out

    if args.no_play:
        if saved is None:
            DEFAULT_WAV_DIR.mkdir(parents=True, exist_ok=True)
            saved = DEFAULT_WAV_DIR / f"say_{datetime.now():%Y%m%d_%H%M%S}.wav"
            saved.write_bytes(wav)
        print(f"[say] 已保存（未播放）: {saved}")
        return 0

    temp_path: Path | None = None
    try:
        if saved is not None:
            play_path = saved
        else:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
                handle.write(wav)
                temp_path = Path(handle.name)
            play_path = temp_path
        try:
            play(play_path)
        except Exception as exc:
            print(f"[say] 播放失败: {exc}", file=sys.stderr)
            return 1
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except OSError:
                pass

    print(f"[say] 已播报: {args.text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
