#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["soundcard", "numpy"]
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
import socket
import sys
import threading
import time
import urllib.request
import warnings
from pathlib import Path

import numpy as np

warnings.simplefilter("ignore")

W, H = 128, 64
SR = 44100
WINDOW = 2048                     # vzorků do FFT (46 ms)
CHUNK = 512                       # po tolika vzorcích se čte ze zvukovky
STOP_FILE = Path(__file__).with_name("eq.stop")
SILENCE_LEVEL = 0.0015            # pod tím je ticho
SILENCE_CLEAR_AFTER = 30.0        # po tolika vteřinách ticha uvolni displej (vypálení OLEDu)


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

    def run(self):
        warnings.simplefilter("ignore")
        try:
            import soundcard as sc
            spk = sc.default_speaker()
            mic = sc.get_microphone(str(spk.name), include_loopback=True)
            with mic.recorder(samplerate=SR, channels=1, blocksize=CHUNK) as rec:
                buf = np.zeros(WINDOW, dtype=np.float32)
                while True:
                    data = rec.record(numframes=CHUNK).reshape(-1).astype(np.float32)
                    n = min(len(data), WINDOW)
                    buf = np.concatenate([buf[n:], data[-n:]])
                    with self.lock:
                        self.buf = buf
        except Exception as e:
            self.error = e

    def read(self):
        with self.lock:
            return self.buf


def band_edges(nbars, lo=45.0, hi=16000.0):
    """Logaritmicky rozdělená pásma -> indexy v FFT."""
    freqs = [lo * (hi / lo) ** (i / nbars) for i in range(nbars + 1)]
    return [max(1, int(f * WINDOW / SR)) for f in freqs]


def spectrum(samples, edges, win):
    mag = np.abs(np.fft.rfft(samples * win)) / len(samples)
    return np.array([mag[a:max(a + 1, b)].max() for a, b in zip(edges, edges[1:])], dtype=np.float32)


# ---------------------------------------------------------------- obraz
def render(levels, peaks, bar_w, gap):
    """levels/peaks 0..1 -> nabalený 1bitový snímek 128x64."""
    img = np.zeros((H, W), dtype=np.uint8)
    x = 0
    for lv, pk in zip(levels, peaks):
        h = int(round(lv * (H - 1)))
        if h > 0:
            img[H - h:H, x:x + bar_w] = 1
        else:
            img[H - 1:H, x:x + bar_w] = 1              # základna, ať sloupec nezmizí
        y = H - 1 - int(round(pk * (H - 1)))
        if 0 <= y < H - 1:
            img[max(0, y - 1):y + 1, x:x + bar_w] = 1  # 2px čepička
        x += bar_w + gap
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
    print(f"ekvalizér běží: {args.bars} sloupců x {bar_w} px, strop {args.fps:g} fps, "
          f"{args.conns} spojení -> {HOST}", flush=True)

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
                if cap.error:
                    # typicky přepnutí na sluchátka nebo uspání zvukovky: zkus to znovu
                    if now - cap_restarted > 3:
                        print(f"zvuk vypadl ({cap.error}); otevírám zvukovku znovu", flush=True)
                        cap = Capture()
                        cap.start()
                        cap_restarted = now
                    time.sleep(0.5)
                    continue
                samples = cap.read()
                loud = float(np.abs(samples).max())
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

            pusher.publish(render(levels, peaks, bar_w, gap))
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
