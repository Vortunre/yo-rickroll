#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rick.py — Рикролл, превращённый в символы и проигранный прямо в командной строке.

  python rick.py                       играть клип по умолчанию
  python rick.py -u <ссылка|id>        любое видео RuTube
  python rick.py --mode blocks         гладкий режим полублоков (цвет)
  python rick.py --snapshot out.txt    сохранить один кадр символами

Конвейер: RuTube API -> HLS (m3u8) -> ffmpeg -> RGB-кадры -> символы -> консоль.
"""

from __future__ import annotations

import argparse
import ctypes
import http.cookiejar as cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")

DEFAULT_URL = "https://rutube.ru/video/c6cc4d620b1d4338901770a44b3e82f4/"
DEFAULT_COOKIES = os.path.join(os.path.expanduser("~"), "Downloads", "rutube.ru_cookies.txt")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# от тёмного к светлому: плотность символа ≈ яркость пикселя
RAMP = " .:-=+*#%@"

RESET = b"\x1b[0m"
HIDE_CURSOR = b"\x1b[?25l"
SHOW_CURSOR = b"\x1b[?25h"
ALT_ON = b"\x1b[?1049h\x1b[2J\x1b[H"
ALT_OFF = b"\x1b[?1049l"


# --------------------------------------------------------------------------- #
# консоль
# --------------------------------------------------------------------------- #
def enable_vt() -> None:
    """Включить обработку ANSI-последовательностей в старом cmd.exe."""
    if os.name != "nt":
        return
    try:
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, mode.value | 0x0004)
    except Exception:
        pass


def out(data: bytes) -> None:
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def term_size() -> tuple[int, int]:
    try:
        sz = shutil.get_terminal_size(fallback=(110, 32))
        return sz.columns, sz.lines
    except Exception:
        return 110, 32


def locate(name: str) -> str | None:
    """Ищет ffmpeg/ffprobe/ffplay: env -> PATH -> рядом со скриптом -> ffmpeg.path."""
    env = os.environ.get("RICK_" + name.upper().replace(".EXE", ""))
    if env and os.path.isfile(env):
        return env

    found = shutil.which(name) or shutil.which(name + ".exe")
    if found:
        return found

    local = os.path.join(HERE, name)
    if os.path.isfile(local):
        return local

    cfg = os.path.join(HERE, "ffmpeg.path")
    if os.path.isfile(cfg):
        try:
            with open(cfg, encoding="utf-8-sig") as f:
                for line in f:
                    line = line.strip().strip('"')
                    if not line:
                        continue
                    cand = os.path.join(os.path.dirname(line), name)
                    for c in (cand, cand + ".exe"):
                        if os.path.isfile(c):
                            return c
        except OSError:
            pass
    return None


def ffmpeg() -> str:
    exe = locate("ffmpeg")
    if not exe:
        sys.exit("ffmpeg не найден: добавьте в PATH, положите рядом или укажите --ffmpeg")
    return exe


def ffprobe() -> str | None:
    return locate("ffprobe")


def ffplay() -> str | None:
    return locate("ffplay")


# --------------------------------------------------------------------------- #
# RuTube
# --------------------------------------------------------------------------- #
def video_id(text: str) -> str:
    text = text.strip()
    for pat in (r"/video/([0-9a-zA-Z]{32})", r"/(?:private|embed)/([0-9a-zA-Z]{32})",
                r"^([0-9a-zA-Z]{32})$"):
        m = re.search(pat, text)
        if m:
            return m.group(1)
    sys.exit(f"Не понял ссылку: {text}")


def load_cookies(path: str | None):
    jar = cookiejar.MozillaCookieJar()
    for c in (path, DEFAULT_COOKIES,
              os.path.join(os.path.expanduser("~"), "Downloads", "rutube.ru_cookies.txt")):
        if c and os.path.isfile(c):
            try:
                jar.load(c, ignore_discard=True, ignore_expires=True)
                if len(jar):
                    return jar
            except Exception:
                pass
    return jar


def resolve_stream(url: str, cookies: str | None) -> dict:
    import urllib.error
    import urllib.request

    vid = video_id(url)
    jar = load_cookies(cookies)
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    api = f"https://rutube.ru/api/play/options/{vid}/?format=json"
    req = urllib.request.Request(api, headers={
        "User-Agent": UA,
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        "Accept": "application/json, text/plain, */*",
    })
    try:
        with opener.open(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        sys.exit(f"RuTube API вернул {e.code}: {e.reason}")
    except Exception as e:
        sys.exit(f"RuTube недоступен: {e}")
    bal = data.get("video_balancer") or {}
    m3u8 = bal.get("m3u8") or bal.get("default")
    if not m3u8:
        sys.exit("В ответе RuTube нет m3u8 — видео приватное или удалено.")
    return {
        "id": vid,
        "title": (data.get("title") or "Rick Astley — Never Gonna Give You Up").strip(),
        "duration": (data.get("duration") or 0) / 1000.0,
        "m3u8": m3u8,
        "cookies": jar,
    }


def download_clip(info: dict, seconds: float, start: float, refresh: bool) -> str:
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"{info['id']}_{int(start)}_{int(seconds)}.mp4")
    if not refresh and os.path.isfile(path) and os.path.getsize(path) > 200_000:
        return path

    sys.stderr.write(f"скачиваю {int(seconds)} с с RuTube...\n")
    sys.stderr.flush()
    cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-t", str(seconds), "-i", info["m3u8"], "-c", "copy",
            "-bsf:a", "aac_adtstoasc", path]
    t0 = time.perf_counter()
    subprocess.run(cmd, check=False)
    if not os.path.isfile(path) or os.path.getsize(path) < 200_000:
        sys.exit("Не удалось скачать поток. Проверьте cookies (--cookies).")
    sys.stderr.write(f"готово: {os.path.getsize(path) / 1e6:.1f} МБ "
                     f"за {time.perf_counter() - t0:.1f} с\n")
    return path


def probe(path: str) -> tuple[float, int, int]:
    exe = ffprobe()
    dur, w, h = 0.0, 0, 0
    if not exe:
        return dur, w, h
    try:
        r = subprocess.run([exe, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height:format=duration",
                            "-of", "default=nw=1", path],
                           capture_output=True, text=True, timeout=20)
        for line in r.stdout.splitlines():
            k, _, v = line.partition("=")
            if k == "duration":
                dur = float(v or 0)
            elif k == "width":
                w = int(v or 0)
            elif k == "height":
                h = int(v or 0)
    except Exception:
        pass
    return dur, w or 640, h or 480


# --------------------------------------------------------------------------- #
# пиксели -> символы
# --------------------------------------------------------------------------- #
def _luma_table():
    return [0.299, 0.587, 0.114]


class Encoder:
    def __init__(self, width: int, height: int, mode: str, color: bool,
                 ramp: str, gamma: float = 1.0, stretch: bool = True,
                 luma: float = 205.0, clahe: bool = True):
        self.w, self.h, self.mode, self.color = width, height, mode, color
        self.ramp, self.gamma, self.stretch = ramp, gamma, stretch
        # в режиме символов цвет подтягивается по яркости, иначе мелкий глиф
        # тёмно-синей стены просто не видно на чёрном фоне
        self.luma_target = luma if (mode == "ascii" and color) else 0.0
        self.luma_cap = 4.0
        self.use_clahe = clahe and mode == "ascii"
        self.fg_cache: dict[int, bytes] = {}
        self.bg_cache: dict[int, bytes] = {}
        self.ramp_bytes = [c.encode("utf-8") for c in ramp]
        try:
            import numpy  # noqa: F401
            self.np = numpy
        except Exception:
            self.np = None
        self.cv2 = None
        self.clahe = None
        if self.np is not None:
            try:
                import cv2
                self.cv2 = cv2
                self.clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
            except Exception:
                self.cv2 = None

    # --- цвет -------------------------------------------------------------
    def fg(self, r: int, g: int, b: int) -> bytes:
        if self.luma_target:
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            k = min(self.luma_cap, self.luma_target / max(1.0, lum))
            r = min(255, int(r * k))
            g = min(255, int(g * k))
            b = min(255, int(b * k))
        key = (r >> 3) << 10 | (g >> 3) << 5 | (b >> 3)
        s = self.fg_cache.get(key)
        if s is None:
            s = b"\x1b[38;2;%d;%d;%dm" % ((r & 0xF8) | 4, (g & 0xF8) | 4, (b & 0xF8) | 4)
            self.fg_cache[key] = s
        return s

    def bg(self, r: int, g: int, b: int) -> bytes:
        key = (r >> 3) << 10 | (g >> 3) << 5 | (b >> 3)
        s = self.bg_cache.get(key)
        if s is None:
            s = b"\x1b[48;2;%d;%d;%dm" % ((r & 0xF8) | 4, (g & 0xF8) | 4, (b & 0xF8) | 4)
            self.bg_cache[key] = s
        return s

    # --- тон --------------------------------------------------------------
    def indices(self, buf: bytes):
        """Индекс символа рампы для каждого пикселя (0..len(ramp)-1)."""
        n = len(self.ramp)
        w, h = self.w, self.h
        np = self.np
        if np is not None:
            rgb = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            stretch = self.stretch
            if self.use_clahe and self.clahe is not None:
                gray = self.cv2.cvtColor(rgb, self.cv2.COLOR_RGB2GRAY)
                lum = self.clahe.apply(gray).astype(np.float32)
                stretch = False          # CLAHE уже выровнял локальный контраст
            else:
                lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
            if stretch:
                lo, hi = np.percentile(lum, 1.5), np.percentile(lum, 98.5)
                if hi - lo < 25:            # плоский кадр — не разгоняем шум
                    lo, hi = 0.0, 255.0
                lum = (lum - lo) * (255.0 / max(1.0, hi - lo))
                np.clip(lum, 0, 255, out=lum)
            lum = (lum / 255.0) ** self.gamma
            idx = np.clip(lum * (n - 1), 0, n - 1).astype(np.int16)
            return idx
        lo, hi = 0, 255
        if self.stretch:
            step = 3 * 7
            vals = [buf[i] * 0.299 + buf[i + 1] * 0.587 + buf[i + 2] * 0.114
                    for i in range(0, min(len(buf), w * h * 3) - 2, step)]
            vals.sort()
            lo = vals[len(vals) // 20] if vals else 0
            hi = vals[-max(1, len(vals) // 20)] if vals else 255
            if hi - lo < 25:
                lo, hi = 0, 255
        rows = []
        for y in range(h):
            row = []
            for x in range(w):
                i = (y * w + x) * 3
                l = (buf[i] * 0.299 + buf[i + 1] * 0.587 + buf[i + 2] * 0.114)
                l = (l - lo) * (255.0 / max(1.0, hi - lo))
                l = min(255.0, max(0.0, l)) / 255.0
                l = min(1.0, l ** self.gamma)
                row.append(min(n - 1, int(l * (n - 1))))
            rows.append(row)
        return rows

    # --- кадр -> строки ----------------------------------------------------
    def ascii_rows(self, buf: bytes) -> list[bytes]:
        w, h, ramp = self.w, self.h, self.ramp_bytes
        n = len(ramp)
        idx = self.indices(buf)
        rows = []
        for y in range(h):
            line = bytearray()
            cur = -1
            for x in range(w):
                i = (y * w + x) * 3
                ch = min(n - 1, max(0, int(idx[y][x])))
                if ch == 0:
                    line += b" "
                    continue
                if self.color:
                    c = self.fg(buf[i], buf[i + 1], buf[i + 2])
                    if c is not cur:
                        line += c
                        cur = c
                line += ramp[ch]
            line += RESET + b"\r\n"
            rows.append(bytes(line))
        return rows

    def block_rows(self, buf: bytes) -> list[bytes]:
        w = self.w
        rows = []
        half = "\u2580".encode("utf-8")
        for y in range(0, self.h - 1, 2):
            line = bytearray()
            cur_f = cur_b = b""
            for x in range(w):
                i = (y * w + x) * 3
                j = ((y + 1) * w + x) * 3
                tr, tg, tb = buf[i], buf[i + 1], buf[i + 2]
                br, bg_, bb = buf[j], buf[j + 1], buf[j + 2]
                if abs(tr - br) < 12 and abs(tg - bg_) < 12 and abs(tb - bb) < 12:
                    c = self.bg(tr, tg, tb)
                    if c is not cur_b:
                        line += c
                        cur_b = c
                    line += b" "
                    continue
                cf = self.fg(tr, tg, tb)
                cb = self.bg(br, bg_, bb)
                if cf is not cur_f:
                    line += cf
                    cur_f = cf
                if cb is not cur_b:
                    line += cb
                    cur_b = cb
                line += half
            line += RESET + b"\r\n"
            rows.append(bytes(line))
        return rows

    def rows(self, buf: bytes) -> list[bytes]:
        return self.block_rows(buf) if self.mode == "blocks" else self.ascii_rows(buf)


def fit_geometry(cols: int, rows: int, mode: str, vw: int, vh: int) -> tuple[int, int, int, int]:
    """Размер кадра в пикселях и итоговое полотно (px, py) для letterbox."""
    if mode == "blocks":
        max_w, max_h = cols, 2 * (rows - 1)
        eff_h = vh
    else:
        # символ выше, чем шире: по вертикали пиксель считается в 2 раза больше
        max_w, max_h = cols, (rows - 1)
        eff_h = vh / 2.0
    s = min(max_w / vw, max_h / eff_h)
    w = max(2, int(vw * s))
    h = max(2, int(eff_h * s))
    if mode == "blocks":
        h = max(2, h + (h & 1))
    return w, h, max_w, max_h


def vf_chain(w: int, h: int, W: int, H: int) -> str:
    return (f"scale={w}:{h}:flags=lanczos,"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black")


# --------------------------------------------------------------------------- #
# плеер
# --------------------------------------------------------------------------- #
def status_line(title: str, dur: float, t: float, cols: int, paused: bool = False) -> bytes:
    title = title if len(title) <= max(12, cols - 30) else title[: max(12, cols - 31)] + "…"
    clock = f"{int(t) // 60:02d}:{int(t) % 60:02d}"
    total = f"{int(dur) // 60:02d}:{int(dur) % 60:02d}" if dur else "--:--"
    barw = max(6, min(20, cols - len(title) - 22))
    p = min(1.0, max(0.0, t / dur)) if dur else 0.0
    fill = int(barw * p)
    bar = "█" * fill + "·" * (barw - fill)
    icon = "❚❚" if paused else "♪"
    text = f" {icon} {title}  {clock}/{total} [{bar}] "
    text = text[:cols]
    return b"\x1b[0m\x1b[7m" + text.ljust(cols).encode("utf-8", "replace")[:cols] + RESET


def play(clip: str, info: dict, args) -> None:
    cols, rows = term_size()
    if args.width:
        cols = args.width
    dur, vw, vh = probe(clip)
    dur = dur or info.get("duration") or 0
    w, h, W, H = fit_geometry(cols, rows, args.mode, vw, vh)

    enc = Encoder(W, H, args.mode, args.color, args.ramp, args.gamma, args.stretch, args.luma, args.clahe)
    fps = args.fps
    frame_bytes = W * H * 3

    cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", clip, "-an",
           "-vf", f"fps={fps}," + vf_chain(w, h, W, H),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]

    audio = None
    if not args.no_audio:
        fp = ffplay()
        if fp:
            audio = subprocess.Popen(
                [fp, "-nodisp", "-autoexit", "-loglevel", "quiet", "-infbuf", clip],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            bufsize=frame_bytes * 3)
    assert proc.stdout

    out(ALT_ON + HIDE_CURSOR)
    t0 = time.perf_counter()
    shown = 0
    try:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if not buf or len(buf) < frame_bytes:
                break
            now = time.perf_counter() - t0
            target = shown / fps
            lag = now - target
            if lag > 0.3:
                shown += 1
                continue
            if lag < -0.001:
                time.sleep(-lag)

            body = b"".join(enc.rows(buf))
            t_play = shown / fps
            out(b"\x1b[H" + body + status_line(info["title"], dur, t_play, cols))
            shown += 1
            if args.duration and t_play >= args.duration:
                break
    except KeyboardInterrupt:
        pass
    finally:
        for p in (proc, audio):
            if p:
                try:
                    p.kill()
                except Exception:
                    pass
        out(RESET + SHOW_CURSOR + ALT_OFF)


def snapshot(clip: str, dest: str, at: float, args) -> None:
    cols, rows = term_size()
    if args.width:
        cols = args.width
    dur, vw, vh = probe(clip)
    w, h, W, H = fit_geometry(cols, rows, args.mode, vw, vh)
    cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-ss", str(at), "-i", clip,
           "-frames:v", "1", "-vf", vf_chain(w, h, W, H),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    r = subprocess.run(cmd, capture_output=True)
    need = W * H * 3
    if len(r.stdout) < need:
        sys.exit("Не удалось получить кадр: " + r.stderr.decode("utf-8", "replace")[:300])
    enc = Encoder(W, H, args.mode, False if args.snapshot_plain else args.color,
                  args.ramp, args.gamma, args.stretch, args.luma, args.clahe)
    txt = b"".join(enc.rows(r.stdout[:need]))
    if args.snapshot_plain:
        clean = re.sub(rb"\x1b\[[0-9;?]*[a-zA-Z]", b"", txt)
        clean = clean.replace(b"\r\n", b"\n")
        with open(dest, "w", encoding="utf-8") as f:
            f.write(clean.decode("utf-8"))
    else:
        with open(dest, "wb") as f:
            f.write(txt)


# --------------------------------------------------------------------------- #
# экспорт автономной ANSI-анимации (проигрывается без Python и ffmpeg)
# --------------------------------------------------------------------------- #
def export_ansi(clip: str, dest: str, seconds: float, fps: int, args,
                cols: int = 110, rows: int = 32) -> None:
    mode = getattr(args, "mode", "blocks")
    dur, vw, vh = probe(clip)
    w, h, W, H = fit_geometry(cols, rows, mode, vw, vh)
    boost_luma = args.luma if args.luma else 205.0
    enc = Encoder(W, H, mode, True, args.ramp, 1.0, True, boost_luma, True)
    cmd = [ffmpeg(), "-hide_banner", "-loglevel", "error", "-t", str(seconds), "-i", clip,
           "-an", "-vf", f"fps={fps}," + vf_chain(w, h, W, H),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            bufsize=W * H * 3 * 3)
    assert proc.stdout
    need = W * H * 3
    frames = 0
    with open(dest, "wb") as f:
        while True:
            buf = proc.stdout.read(need)
            if not buf or len(buf) < need:
                break
            frame = b"\x1b[H" + b"".join(enc.rows(buf))
            f.write(len(frame).to_bytes(4, "little"))
            f.write(frame)
            frames += 1
    try:
        proc.kill()
    except Exception:
        pass
    size = os.path.getsize(dest)
    sys.stderr.write(f"экспортировано {frames} кадров, {size / 1e6:.1f} МБ -> {dest}\n")


# --------------------------------------------------------------------------- #
# офлайн-анимация (ни ffmpeg, ни сети, ни RuTube)
# --------------------------------------------------------------------------- #
def play_anim(path: str, fps: int, loops: int) -> None:
    with open(path, "rb") as f:
        data = f.read()
    frames: list[bytes] = []
    i = 0
    while i + 4 <= len(data):
        n = int.from_bytes(data[i:i + 4], "little")
        i += 4
        if n <= 0 or i + n > len(data):
            break
        frames.append(data[i:i + n])
        i += n
    if not frames:
        sys.exit(f"анимация пустая или повреждена: {path}")

    enable_vt()
    out(ALT_ON + HIDE_CURSOR)
    step = 1.0 / max(1, fps)
    try:
        for _ in range(max(1, loops)):
            t0 = time.perf_counter()
            for k, frame in enumerate(frames):
                out(frame)
                lag = (k + 1) * step - (time.perf_counter() - t0)
                if lag > 0.002:
                    time.sleep(lag)
    except KeyboardInterrupt:
        pass
    finally:
        out(RESET + SHOW_CURSOR + ALT_OFF)


# --------------------------------------------------------------------------- #
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Рикролл в символах прямо в командной строке.")
    ap.add_argument("-u", "--url", default=DEFAULT_URL, help="ссылка RuTube или id видео")
    ap.add_argument("--cookies", default=None)
    ap.add_argument("--mode", choices=["ascii", "blocks"], default="blocks")
    ap.add_argument("--ramp", default=RAMP)
    ap.add_argument("--gamma", type=float, default=1.0)
    ap.add_argument("--luma", type=float, default=205.0, help="целевая яркость цвета символов (0 = без подтяжки)")
    ap.add_argument("--no-stretch", dest="stretch", action="store_false",
                    help="не растягивать контраст по кадру")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--width", type=int, default=0)
    ap.add_argument("--duration", type=float, default=0.0,
                    help="сколько секунд играть (0 — весь скачанный клип)")
    ap.add_argument("--clip-seconds", type=float, default=150.0,
                    help="сколько секунд скачать с RuTube")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--no-color", dest="color", action="store_false")
    ap.add_argument("--no-clahe", dest="clahe", action="store_false", help="выключить локальное выравнивание контраста")
    ap.add_argument("--snapshot", default=None)
    ap.add_argument("--at", type=float, default=8.0)
    ap.add_argument("--snapshot-plain", action="store_true")
    ap.add_argument("--redownload", action="store_true")
    ap.add_argument("--export", default=None, help="сохранить автономную ANSI-анимацию в файл")
    ap.add_argument("--export-seconds", type=float, default=12.0)
    ap.add_argument("--export-fps", type=int, default=18)
    ap.add_argument("--anim", nargs="?", const="auto", default=None,
                    help="проиграть готовую анимацию (по умолчанию rick.dat рядом) без сети")
    ap.add_argument("--loops", type=int, default=2, help="повторов для --anim")
    args = ap.parse_args(argv)

    enable_vt()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if args.anim is not None:
        path = args.anim if args.anim != "auto" else os.path.join(HERE, "rick.dat")
        if not os.path.isfile(path):
            sys.exit(f"нет файла анимации: {path}")
        play_anim(path, 18, max(1, args.loops))
        return 0

    info = resolve_stream(args.url, args.cookies)
    sys.stderr.write(f"видео: {info['title']}\n")
    clip = download_clip(info, args.clip_seconds, args.start, args.redownload)

    if args.export:
        export_ansi(clip, args.export, args.export_seconds, args.export_fps, args)
        return 0
    if args.snapshot:
        snapshot(clip, args.snapshot, args.at, args)
        sys.stderr.write(f"кадр сохранён: {args.snapshot}\n")
        return 0

    play(clip, info, args)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
