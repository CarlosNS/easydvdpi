"""Fit a subtitle to a film by listening to pieces of it. Runs on its own, with the
Python of the sync venv (numpy, webrtcvad):

    python escucha.py film subtitle.srt out.srt [pieces heard at the same time, 3]

It listens to one minute out of every four, spread over the whole film (a slow drift
only shows with pieces from both ends), and slides / stretches the subtitle until its
lines fall where people speak. Only what was heard counts: ffsubsync's own sampling
takes the gaps for silence and got a 110 min film wrong. If the best match does not
stand out (loud films), it listens to another quarter, until two of them agree on their
own: with the subtitles of another film they never do.

Prints 'P <percent> <round>' while it works and 'R <offset> <scale> <confidence> <share>'
at the end. Exit code 3: it could not be sure, and nothing is written."""

import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np

HZ = 100                    # speech yes/no, every 10 ms
RATE = 16000
PIECE = 60                  # seconds listened in a row
ROUNDS = (0, 2, 1, 3)       # which minute of each group of four, in this order
MAX_OFFSET = 60
SURE = 6                    # how far the best match stands out (deviations) to need no more:
                            # right subtitles 3-9 with a quarter, another film's up to 3.7
FPS = (24000 / 1001, 24.0, 25.0)
SCALES = sorted({round(a / b, 6) for a in FPS for b in FPS})
TIME = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})")


def read_srt(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc).replace("\r\n", "\n")
        except UnicodeDecodeError:
            pass


def seconds(m):
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4].ljust(3, "0")) / 1000


def spans(text):
    """[(start, end)] of every line on screen."""
    out = []
    for line in text.split("\n"):
        if "-->" in line:
            t = [seconds(m) for m in TIME.finditer(line)]
            if len(t) == 2 and t[1] > t[0]:
                out.append((t[0], min(t[1], t[0] + 10)))
    return out


def shift(text, offset, scale):
    def one(m):
        ms = max(0, round((seconds(m) * scale + offset) * 1000))
        return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
    return "\n".join(TIME.sub(one, l) if "-->" in l else l for l in text.split("\n"))


def duration(film):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", film], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL).stdout)


def hear(film, start):
    """Speech (0/1) every 10 ms of one piece."""
    import webrtcvad
    vad = webrtcvad.Vad(3)
    pcm = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-t", str(PIECE),
                          "-i", film, "-vn", "-sn", "-dn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                         stdin=subprocess.DEVNULL, capture_output=True).stdout
    size = RATE // HZ * 2
    return np.array([vad.is_speech(pcm[i:i + size], RATE) for i in range(0, len(pcm) - size + 1, size)],
                    dtype=np.float32)


def _curves(speech, heard, lines, scales, hz):
    """For each scale, how well the lines fit at every offset, counting only what was heard."""
    n = 1
    while n < len(speech) + 2 * MAX_OFFSET * hz:
        n *= 2
    total = heard.sum()
    centred = (speech - speech.sum() / total) * heard
    var = max(1e-6, (centred ** 2).sum())
    f_speech, f_heard = np.fft.rfft(centred, n), np.fft.rfft(heard, n)
    lags = np.arange(-int(MAX_OFFSET * hz), int(MAX_OFFSET * hz) + 1)
    for scale in scales:
        subs = np.zeros(n, dtype=np.float32)
        for a, b in lines:
            subs[round(a * scale * hz):min(len(speech), round(b * scale * hz))] = 1
        f = np.conj(np.fft.rfft(subs))
        together = np.fft.irfft(f_speech * f, n)[lags]
        shown = np.fft.irfft(f_heard * f, n)[lags]
        spread = np.maximum(shown - shown ** 2 / total, total * 0.01)
        yield lags / hz, together / np.sqrt(var * spread)


def match(speech, heard, lines):
    """(offset, scale, confidence). First every scale in steps of 80 ms, which is quick
    even on a Pi 3; then the best one again in steps of 10 ms."""
    step = 8
    cut = len(speech) // step * step
    rough = (speech * heard)[:cut].reshape(-1, step).mean(axis=1)
    rough_heard = (heard[:cut].reshape(-1, step).mean(axis=1) > 0.5).astype(np.float32)
    best = None
    for scale, (lags, curve) in zip(SCALES, _curves(rough * rough_heard, rough_heard, lines,
                                                    SCALES, HZ / step)):
        at = int(curve.argmax())
        if best is None or curve[at] > best[0]:
            away = curve[np.abs(lags - lags[at]) > 5]
            best = curve[at], scale, float(lags[at]), float((curve[at] - away.mean()) / away.std())
    _, scale, near, sure = best
    lags, curve = next(_curves(speech * heard, heard, lines, [scale], HZ))
    curve = np.where(np.abs(lags - near) < 0.3, curve, -1)
    return float(lags[curve.argmax()]), scale, sure


def agree(one, other):
    return abs(one[0] - other[0]) < 1 and abs(one[1] - other[1]) < 0.0005


def decide(speech, heard, lines, quarters):
    """((offset, scale, confidence), accepted) with everything heard so far. quarters: what
    each round said on its own; this adds the last one."""
    last = np.zeros_like(heard)
    for m in range(len(heard) // (PIECE * HZ) + 1):
        if m % 4 == ROUNDS[len(quarters)]:
            last[m * PIECE * HZ:(m + 1) * PIECE * HZ] = 1
    last *= heard
    if not last.any():
        quarters.append((1e9, 0, 0))
        return (0.0, 1.0, 0.0), False
    alone = match(speech, last, lines)
    found = match(speech, heard, lines) if quarters else alone
    twice = any(agree(alone, q) for q in quarters) and agree(found, alone)
    quarters.append(alone)
    return found, found[2] >= SURE or twice


def main(film, sub, out, together=3):
    text = read_srt(sub)
    lines = spans(text)
    length = duration(film)
    speech = np.zeros(int(length * HZ) + 1, dtype=np.float32)
    heard = np.zeros_like(speech)
    minutes = range(max(1, int(length // PIECE)))
    quarters = []
    for number, which in enumerate(ROUNDS, 1):
        todo = [m * PIECE for m in minutes if m % 4 == which]
        with ThreadPoolExecutor(int(together)) as pool:      # (a very short film may have empty rounds)
            jobs = {pool.submit(hear, film, s): s for s in todo}
            for k, job in enumerate(as_completed(jobs), 1):
                a, got = jobs[job] * HZ, job.result()
                got = got[:len(speech) - a]
                speech[a:a + len(got)] = got
                heard[a:a + len(got)] = 1
                print("P", 100 * k // len(todo), number, flush=True)
        (offset, scale, sure), accepted = decide(speech, heard, lines, quarters)
        print("M", number, offset, scale, round(sure, 2), flush=True)
        if accepted:
            with open(out, "w", encoding="utf-8") as f:
                f.write(shift(text, offset, scale))
            print("R", offset, scale, round(sure, 2), number / 4, flush=True)
            return 0
    return 3


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
