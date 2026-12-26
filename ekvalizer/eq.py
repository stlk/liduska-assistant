#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["soundcard", "numpy", "pillow", "winsdk"]
# ///
"""Živý ekvalizér na Liduščině displeji.

Odposlouchává, co jde do reproduktorů (WASAPI loopback), spočítá spektrum
a posílá na displej 128x64 snímky s poskakujícími sloupci.

    uv run eq.py                      # spustí ekvalizér
    uv run eq.py --demo               # testovací obrazec bez zvuku
    uv run eq.py --bars 24 --gain 1.5

Zastavení: Ctrl+C, nebo vytvoř soubor eq.stop vedle skriptu.
"""
import argparse
import http.client
import json
import math
import os
import re
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
import warnings
from pathlib import Path

# Windows Application Control umí zablokovat kopii python.exe, kterou si uv dělá pro
# virtuální prostředí. Když vedle skriptu leží složka libs/, bereme knihovny z ní a
# skript pak jede i pod původním, podepsaným interpretem. Viz README.
_libs = Path(__file__).with_name("libs")
if _libs.is_dir():
    sys.path.insert(0, str(_libs))

import numpy as np
from PIL import Image, ImageDraw, ImageFont

warnings.simplefilter("ignore")

W, H = 128, 64
SR = 44100
WINDOW = 2048                     # vzorků do FFT (46 ms)
CHUNK = 512                       # po tolika vzorcích se čte ze zvukovky
STOP_FILE = Path(__file__).with_name("eq.stop")
SILENCE_LEVEL = 0.0015            # pod tím je ticho
SILENCE_CLEAR_AFTER = 30.0        # po tolika vteřinách ticha uvolni displej (vypálení OLEDu)
BAR_H = 18                        # výška sloupců, když se nahoře píše text
LYRIC_H = H - BAR_H - 2           # místo na text
LYRIC_STALE = 8.0                 # po tolika vteřinách bez další řádky text zmizí
LRCLIB = "https://lrclib.net/api"
UA = "liduska-assistant-lyrics/1.0 (+https://github.com/stlk/liduska-assistant)"
FONTS = ["C:/Windows/Fonts/tahoma.ttf", "C:/Windows/Fonts/verdana.ttf",
         "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]


def resolve_host():
    host = os.environ.get("LIDUSKA_HOST", "liduska-assistant.local")
    name, _, port = host.partition(":")
    try:
        name = socket.getaddrinfo(name, None, socket.AF_INET)[0][4][0]
    except OSError:
        pass
    return name, int(port) if port else 80


HOST, PORT = resolve_host()


class Pusher:
    """Několik držených spojení naráz: displej odbavuje požadavky souběžně,
    takže jedno spojení (~13 fps) strop panelu nevytáhne. Vlákna vždy berou
    nejnovější snímek; starší se zahazují, aby obraz nezaostával za hudbou."""

    def __init__(self, nconns, fps_int):
        self.cond = threading.Condition()
        self.seq = 0            # číslo posledního připraveného snímku
        self.dispatched = 0     # nejvyšší číslo, které už někdo odeslal
        self.body = None
        self.sent = 0
        self.fails = 0
        self.last_error = None
        self.stopping = False
        self.fps_int = fps_int
        self.threads = [threading.Thread(target=self._run, daemon=True) for _ in range(nconns)]

    def start(self):
        for t in self.threads:
            t.start()

    def publish(self, body):
        with self.cond:
            self.seq += 1
            self.body = body
            self.cond.notify()

    def stop(self):
        with self.cond:
            self.stopping = True
            self.cond.notify_all()

    def _run(self):
        conn = None
        while True:
            with self.cond:
                while not self.stopping and self.seq <= self.dispatched:
                    self.cond.wait(0.5)
                if self.stopping:
                    break
                seq, body = self.seq, self.body
                self.dispatched = seq          # starší snímek už nikdo neposílá
            try:
                if conn is None:
                    conn = http.client.HTTPConnection(HOST, PORT, timeout=8)
                conn.request("POST", f"/liduska/image?fps={self.fps_int}&seconds=0&loop=1", body=body,
                             headers={"Content-Type": "application/octet-stream", "Connection": "keep-alive"})
                conn.getresponse().read()
                with self.cond:
                    self.sent += 1
                    self.fails = 0
            except Exception as e:
                try:
                    conn.close()
                except Exception:
                    pass
                conn = None
                with self.cond:
                    self.fails += 1
                    self.last_error = e
                time.sleep(0.3)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def clear_display():
    try:
        urllib.request.urlopen(urllib.request.Request(
            f"http://{HOST}:{PORT}/button/Clear/press", data=b"", method="POST"), timeout=8).read()
    except Exception as e:
        print(f"displej se nepodarilo uvolnit: {e}", file=sys.stderr)


# ---------------------------------------------------------------- zvuk
class Capture(threading.Thread):
    """Drží posledních WINDOW vzorků; čte po malých blocích, ať zvukovka nepřetéká."""
    daemon = True

    def __init__(self):
        super().__init__()
        self.buf = np.zeros(WINDOW, dtype=np.float32)
        self.lock = threading.Lock()
        self.error = None
        self.device = None       # z kterého výstupu odposloucháváme
        self.blocks = 0          # přečtené bloky; podle nich se pozná zaseknutý proud
        self.quit = False        # až record() vrátí řízení, vlákno skončí

    def run(self):
        warnings.simplefilter("ignore")
        try:
            import soundcard as sc
            spk = sc.default_speaker()
            self.device = str(spk.name)
            mic = sc.get_microphone(str(spk.name), include_loopback=True)
            with mic.recorder(samplerate=SR, channels=1, blocksize=CHUNK) as rec:
                buf = np.zeros(WINDOW, dtype=np.float32)
                while not self.quit:
                    data = rec.record(numframes=CHUNK).reshape(-1).astype(np.float32)
                    n = min(len(data), WINDOW)
                    buf = np.concatenate([buf[n:], data[-n:]])
                    with self.lock:
                        self.buf = buf
                        self.blocks += 1
        except Exception as e:
            self.error = e

    def read(self):
        with self.lock:
            return self.buf, self.blocks


def default_speaker_name():
    """Jméno výchozího výstupu; None, když se ho nepodařilo zjistit."""
    try:
        import soundcard as sc
        return str(sc.default_speaker().name)
    except Exception:
        return None


def band_edges(nbars, lo=45.0, hi=16000.0):
    """Logaritmicky rozdělená pásma -> indexy v FFT."""
    freqs = [lo * (hi / lo) ** (i / nbars) for i in range(nbars + 1)]
    return [max(1, int(f * WINDOW / SR)) for f in freqs]


def spectrum(samples, edges, win):
    mag = np.abs(np.fft.rfft(samples * win)) / len(samples)
    return np.array([mag[a:max(a + 1, b)].max() for a, b in zip(edges, edges[1:])], dtype=np.float32)



# ---------------------------------------------------------------- text písně
def parse_lrc(text):
    """LRC -> [(vteřina, řádka)], seřazeno. Prázdné řádky jsou pauzy, nechávají se."""
    out = []
    for raw in text.splitlines():
        tags = re.findall(r"\[(\d+):(\d+(?:[.:]\d+)?)\]", raw)
        body = re.sub(r"\[[^\]]*\]", "", raw).strip()
        for mm, ss in tags:
            out.append((int(mm) * 60 + float(ss.replace(":", ".")), body))
    return sorted(out)


def fetch_lyrics(artist, title, album=None, duration=None):
    """Synchronizovaný text z LRCLIB; vrací [] když není."""
    def call(path, params):
        url = f"{LRCLIB}/{path}?" + urllib.parse.urlencode(params)
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=10) as r:
            return json.load(r)

    rec = None
    try:
        q = {"artist_name": artist, "track_name": title}
        if album:
            q["album_name"] = album
        if duration:
            q["duration"] = int(duration)
        rec = call("get", q)
    except Exception:
        try:                                  # přesná shoda nevyšla, zkus fulltext
            res = call("search", {"q": f"{artist} {title}"})
            rec = next((x for x in res if x.get("syncedLyrics")), None)
        except Exception:
            return []
    if not rec or not rec.get("syncedLyrics"):
        return []
    return parse_lrc(rec["syncedLyrics"])


class NowPlaying(threading.Thread):
    """Co hraje (Windows SMTC) a text k tomu. Pozici mezi dotazy dopočítává z hodin."""
    daemon = True

    def __init__(self, offset=0.0):
        super().__init__()
        self.lock = threading.Lock()
        self.offset = offset
        self.key = None            # (interpret, skladba)
        self.lines = []
        self.pos = 0.0             # pozice při posledním dotazu
        self.pos_at = time.monotonic()
        self.playing = False
        self.note = None           # co napsat do logu (nová skladba, text nenalezen)
        self.drift = 0.0           # o kolik se dopočítaná pozice minula se skutečnou
        self.error = None

    def run(self):
        """Pozici hlásí přehrávač zřídka a skokem, takže se ptáme 10x za vteřinu
        a hodiny ukotvíme přesně v okamžiku, kdy se ohlášená hodnota změní.
        Mezi tím se dopočítává z hodin. Jméno skladby stačí hlídat jednou za vteřinu."""
        import asyncio
        from winsdk.windows.media.control import \
            GlobalSystemMediaTransportControlsSessionManager as Manager

        loop = asyncio.new_event_loop()
        seen = {}                       # klíč -> text (i prázdný, ať se nehledá pořád)
        last_pos = None
        tick = 0
        try:
            mgr = loop.run_until_complete(Manager.request_async())
        except Exception as e:
            self.error = e
            return

        while True:
            tick += 1
            try:
                s = mgr.get_current_session()
                if s is None:
                    with self.lock:
                        self.playing = False
                    time.sleep(0.5)
                    continue

                tl = s.get_timeline_properties()
                pos = tl.position.total_seconds()
                playing = int(s.get_playback_info().playback_status) == 4

                if pos != last_pos:                       # čerstvý údaj: ukotvi hodiny
                    now = time.monotonic()
                    with self.lock:
                        if self.playing and last_pos is not None:
                            # o kolik se naše dopočítaná pozice minula se skutečnou
                            self.drift = pos - (self.pos + (now - self.pos_at))
                        self.pos, self.pos_at = pos, now
                    last_pos = pos
                with self.lock:
                    self.playing = playing

                if tick % 10 == 1:                        # jméno skladby stačí jednou za vteřinu
                    props = loop.run_until_complete(s.try_get_media_properties_async())
                    key = (props.artist or "", props.title or "")
                    if key[1]:
                        if key not in seen:
                            seen[key] = fetch_lyrics(key[0], key[1], props.album_title or "",
                                                     tl.end_time.total_seconds())
                            found = len(seen[key])
                            self.note = (f"{key[0]} - {key[1]}: "
                                         + (f"text {found} radku" if found else "text nenalezen"))
                        with self.lock:
                            self.key, self.lines = key, seen[key]
            except Exception as e:
                self.error = e
                time.sleep(2)
                continue
            time.sleep(0.1)

    def line_now(self):
        """Řádka, která právě zní, nebo None."""
        with self.lock:
            if not self.playing or not self.lines:
                return None
            t = self.pos + (time.monotonic() - self.pos_at) + self.offset
            lines = self.lines
        prev = None
        for when, text in lines:
            if when > t:
                break
            prev = (when, text)
        if prev is None or not prev[1]:
            return None
        return None if t - prev[0] > LYRIC_STALE else prev[1]


def load_font():
    for path in FONTS:
        try:
            return ImageFont.truetype(path, 11)
        except OSError:
            continue
    return ImageFont.load_default()


_text_cache = {}


def text_bitmap(text, font):
    """Text zalomený na šířku displeje jako pole 0/1; výsledek se cachuje."""
    hit = _text_cache.get(text)
    if hit is not None:
        return hit
    im = Image.new("L", (W, LYRIC_H), 0)
    d = ImageDraw.Draw(im)
    d.fontmode = "1"                              # bez vyhlazování: ostré pixely
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if d.textlength(t, font=font) <= W - 2:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    lines = lines[:3]
    lh = 13
    y = max(0, (LYRIC_H - len(lines) * lh) // 2)
    for ln in lines:
        d.text(((W - d.textlength(ln, font=font)) // 2, y), ln, fill=255, font=font)
        y += lh
    arr = (np.array(im) >= 128).astype(np.uint8)
    if len(_text_cache) > 64:
        _text_cache.clear()
    _text_cache[text] = arr
    return arr


# ---------------------------------------------------------------- obraz
def render(levels, peaks, bar_w, gap, lyric=None, font=None):
    """levels/peaks 0..1 (+ případná řádka textu) -> nabalený 1bitový snímek 128x64."""
    img = np.zeros((H, W), dtype=np.uint8)
    area = BAR_H if lyric else H          # s textem se sloupce schoulí dolů
    top = H - area
    x = 0
    for lv, pk in zip(levels, peaks):
        h = int(round(lv * (area - 1)))
        if h > 0:
            img[H - h:H, x:x + bar_w] = 1
        else:
            img[H - 1:H, x:x + bar_w] = 1              # základna, ať sloupec nezmizí
        y = H - 1 - int(round(pk * (area - 1)))
        if top <= y < H - 1:
            img[max(top, y - 1):y + 1, x:x + bar_w] = 1  # 2px čepička
        x += bar_w + gap
    if lyric:
        img[0:LYRIC_H, :] |= text_bitmap(lyric, font)
    return np.packbits(img, axis=1).tobytes()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bars", type=int, default=16, help="počet sloupců (výchozí 16)")
    ap.add_argument("--fps", type=float, default=30, help="strop snímků za sekundu (výchozí 30, strop panelu)")
    ap.add_argument("--conns", type=int, default=3, help="kolik spojení posílá souběžně (výchozí 3)")
    ap.add_argument("--gain", type=float, default=1.0, help="násobič citlivosti")
    ap.add_argument("--demo", action="store_true", help="umělé vlny místo zvuku")
    ap.add_argument("--seconds", type=float, default=0, help="po tolika vteřinách skončit (0 = dokud neukončíš)")
    ap.add_argument("--log", metavar="SOUBOR", help="psát hlášky do souboru (pro běh bez konzole)")
    ap.add_argument("--no-lyrics", action="store_true", help="nezobrazovat text písně")
    ap.add_argument("--lyrics-offset", type=float, default=0.0,
                    help="posun textu ve vteřinách (+ = dřív), když nesedí na hudbu)")
    args = ap.parse_args()

    if args.log:
        log = Path(args.log)
        if log.exists() and log.stat().st_size > 2_000_000:   # ať neroste donekonečna
            log.replace(log.with_suffix(log.suffix + ".old"))
        # BOM jen u nového souboru, ať Poznámkový blok i PowerShell čtou diakritiku správně
        enc = "utf-8-sig" if not log.exists() or log.stat().st_size == 0 else "utf-8"
        stream = open(log, "a", encoding=enc, buffering=1)
        sys.stdout = sys.stderr = stream
        print(f"\n=== start {time.strftime('%Y-%m-%d %H:%M:%S')} ===", flush=True)

    gap = 1
    bar_w = max(2, (W - gap * (args.bars - 1)) // args.bars)
    if args.bars * bar_w + gap * (args.bars - 1) > W:
        sys.exit(f"{args.bars} sloupců se na 128 px nevejde")

    edges = band_edges(args.bars)
    win = np.hanning(WINDOW)
    levels = np.zeros(args.bars, dtype=np.float32)
    peaks = np.zeros(args.bars, dtype=np.float32)
    agc = 0.02                                       # běžící maximum pro automatickou citlivost

    font = load_font()
    np_thread = None
    if not args.no_lyrics and not args.demo:
        np_thread = NowPlaying(args.lyrics_offset)
        np_thread.start()

    cap = None
    if not args.demo:
        cap = Capture()
        cap.start()
        time.sleep(0.6)
        if cap.error:
            sys.exit(f"zvuk se nepodařilo odposlechnout: {cap.error}")

    STOP_FILE.unlink(missing_ok=True)
    period = 1.0 / args.fps
    fps_int = max(1, min(30, int(round(args.fps))))
    pusher = Pusher(args.conns, fps_int)
    pusher.start()
    started = last_report = time.time()
    silent_since = None
    cleared = False
    sent = fails = last_sent = 0
    reported_error = False
    backing_off = False
    cap_restarted = 0.0
    last_blocks, blocks_at = 0, time.time()   # hlídač: kdy naposled přišly vzorky
    device_checked = 0.0                      # kdy se naposled ověřil výchozí výstup
    hushed_since = None                       # od kdy hraje přehrávač do ticha
    print(f"ekvalizér běží: {args.bars} sloupců x {bar_w} px, strop {args.fps:g} fps, "
          f"{args.conns} spojení, text písně {'ne' if args.no_lyrics else 'ano'} -> {HOST}", flush=True)

    try:
        while True:
            t0 = time.perf_counter()
            now = time.time()
            if STOP_FILE.exists():
                print("nalezen eq.stop, končím", flush=True)
                break
            if args.seconds and now - started > args.seconds:
                print("uplynul zadaný čas, končím", flush=True)
                break

            if args.demo:
                t = now * 2.2
                raw = np.clip([0.45 + 0.5 * math.sin(t + i * 0.7) * math.sin(t * 0.37 + i)
                               for i in range(args.bars)], 0, 1).astype(np.float32)
                loud = 1.0
            else:
                samples, blocks = cap.read()
                if blocks != last_blocks:
                    last_blocks, blocks_at = blocks, now
                loud = float(np.abs(samples).max())

                # Hlídač zvukovky. Přepnutí výstupu ani uspání zvukovky nemusí vyhodit
                # výjimku — proud jen zmlkne a tváří se jako ticho —, takže samotné
                # cap.error nestačí; bez tohohle displej zůstane viset na obličeji.
                reason = None
                if cap.error:
                    reason = f"zvuk vypadl ({cap.error})"
                elif now - blocks_at > 4:
                    reason = "zvukovka přestala dodávat vzorky"
                elif loud >= SILENCE_LEVEL:
                    hushed_since = None
                elif np_thread is not None and np_thread.playing:
                    hushed_since = hushed_since or now
                    if now - hushed_since > 12:
                        reason = "přehrávač hraje, ale do odposlechu nejde nic"
                if reason is None and now - device_checked > 2:
                    device_checked = now
                    name = default_speaker_name()
                    if name and cap.device and name != cap.device:
                        reason = f"výstup se přepnul na {name}"

                if reason is not None:
                    if now - cap_restarted > 3:
                        print(f"[{time.strftime('%H:%M:%S')}] {reason}; "
                              "otevírám zvukovku znovu", flush=True)
                        cap.quit = True            # staré vlákno skončí, až record() povolí
                        cap = Capture()
                        cap.start()
                        cap_restarted = now
                        hushed_since = None
                        last_blocks, blocks_at = 0, now + 2   # nech nový proud naběhnout
                    time.sleep(0.5)
                    continue
                mag = spectrum(samples, edges, win) ** 0.42      # komprese dynamiky
                agc = max(float(mag.max()), agc * 0.96, 0.02)    # automatická citlivost
                raw = np.clip(mag / agc * args.gain, 0, 1)

            # ticho -> uvolni displej, ať se neupaluje stejný obraz
            if not args.demo and loud < SILENCE_LEVEL:
                silent_since = silent_since or now
                if now - silent_since > SILENCE_CLEAR_AFTER:
                    if not cleared:
                        clear_display()
                        cleared = True
                        print("ticho, displej uvolněn; čekám na hudbu", flush=True)
                    time.sleep(0.4)
                    continue
            else:
                silent_since = None
                cleared = False

            # rychlý náběh, pomalý pád -> sloupce poskakují do rytmu
            levels = np.where(raw > levels, raw, levels * 0.72 + raw * 0.28)
            peaks = np.maximum(levels, peaks - 0.035)

            lyric = np_thread.line_now() if np_thread is not None else None
            if np_thread is not None and np_thread.note:
                print(f"[{time.strftime('%H:%M:%S')}] {np_thread.note}", flush=True)
                np_thread.note = None
            pusher.publish(render(levels, peaks, bar_w, gap, lyric, font))
            with pusher.cond:
                sent, fails, err = pusher.sent, pusher.fails, pusher.last_error
            if fails == 1 and err is not None and not reported_error:
                print(f"displej neodpovídá ({err}); zkouším dál", flush=True)
                reported_error = True
            elif fails == 0:
                reported_error = False
            if fails > 40:
                if not backing_off:
                    print("displej nedosažitelný; zkouším dál pomaleji", flush=True)
                    backing_off = True
                time.sleep(5)
            elif backing_off and fails == 0:
                print("displej zase odpovídá", flush=True)
                backing_off = False
            if now - last_report >= 10:
                rate = (sent - last_sent) / max(0.001, now - last_report)
                print(f"[{time.strftime('%H:%M:%S')}] {sent} snimku ({rate:.1f}/s), "
                      f"hlasitost {loud:.3f}, nejvyssi sloupec {float(levels.max()):.2f}", flush=True)
                last_report, last_sent = now, sent

            time.sleep(max(0, period - (time.perf_counter() - t0)))
    except KeyboardInterrupt:
        print("\npřerušeno", flush=True)
    finally:
        pusher.stop()
        print(f"odesláno {pusher.sent} snímků; vracím obličej", flush=True)
        clear_display()
        STOP_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
