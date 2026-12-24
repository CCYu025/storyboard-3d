"""《雪停之前》配樂試聽：同一份音符同時輸出合成音訊與 MIDI。

用法: python scenes/mv010/score.py      （需要 numpy、ffmpeg）→ scenes/mv010/music/
時間單位都是「拍」，起點與 shots.yaml 的 counts 累計一致，所以每個音都對得上剪接點。
"""
import re
import struct
import subprocess
import wave
from pathlib import Path

import numpy as np

SR, BPM, BEATS = 44100, 72, 72
SPB = 60 / BPM
OUT = Path(__file__).parent / "music"
NAMES = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}

# 主題：前半句停在 E（懸著），後半句才回到 D（解決）
THEME_A = [("A4", 0, 1), ("D5", 1, 1), ("F#5", 2, 1.5), ("E5", 3.5, 0.5)]
THEME_B = [("G5", 0, 1), ("F#5", 1, 0.5), ("E5", 1.5, 0.5), ("D5", 2, 2)]
CHORDS = {"D": "D3 A3 D4 F#4", "Bm": "B2 F#3 B3 D4", "G": "G2 D3 B3 D4", "Gmaj7": "G2 D3 F#3 B3", "D/F#": "F#2 D3 A3 D4",
          "Em7": "E2 B2 G3 D4", "Asus": "A2 E3 A3 D4", "A": "A2 E3 A3 C#4"}


def midi(name):
    n, o = re.fullmatch(r"([A-G]#?)(\d)", name).groups()
    return NAMES[n] + 12 * (int(o) + 1)


def compose():
    """回傳 {樂器: [(起拍, 長度, MIDI 音高, 力度 0–1)]}。"""
    t = {k: [] for k in ("piano", "music_box", "strings", "cello", "bell")}
    put = lambda i, b, d, n, v: t[i].append((b, d, midi(n), v))

    def line(i, start, notes, v, up=0, hold=1.0):
        for n, b, d in notes:
            t[i].append((start + b, d * hold, midi(n) + up, v))

    def pad(start, dur, chord, v):
        for n in CHORDS[chord].split():
            put("strings", start, dur, n, v)

    def arp(start, beats, chord, v, order=(0, 1, 2, 3, 2, 1, 2, 3)):
        c = CHORDS[chord].split()
        for k in range(int(beats * 2)):
            put("piano", start + k / 2, 1.5 if k % 8 else 3, c[order[k % 8]], v * (1.15 if k % 8 == 0 else 0.85))

    # 1 雪夜（0–12）：單音，只有前半句
    line("piano", 1, THEME_A, .42, hold=2.2)
    line("piano", 8, THEME_A, .46, hold=2.2)
    put("piano", 8, 4, "D3", .30)
    # 2 店內（12–28）：和弦一直不解決
    for b, c in ((12, "Bm"), (16, "Gmaj7"), (20, "Em7"), (24, "Asus")):
        arp(b, 4, c, .34 if b != 16 else .26)
        pad(b, 4.2, c, .22 + (b - 12) * .008)
    line("piano", 19, [("F#5", 0, 1), ("E5", 1, 2)], .42, hold=1.5)
    line("piano", 22, [("D5", 0, 1), ("C#5", 1, 2)], .40, hold=1.5)
    put("cello", 25, 3, "E3", .40)
    # 3 離開（28–45）：大提琴接手，樂器逐一退出
    for b, d, c, v in ((28, 4.2, "Bm", .27), (32, 3.2, "Gmaj7", .28), (35, 3.2, "Em7", .20)):
        pad(b, d, c, v)
    arp(28, 4, "Bm", .36); arp(32, 3, "Gmaj7", .36)
    line("cello", 28, THEME_A, .48, up=-12)
    line("cello", 32, [("B4", 0, 1.5), ("A4", 1.5, 1.5), ("G4", 3, 3), ("E4", 6, 3)], .44, up=-12)
    put("piano", 38, 3, "G3", .30); put("piano", 38, 3, "B3", .28)
    put("piano", 41, 2.4, "A4", .36); put("piano", 42, 2, "D5", .34); put("piano", 43, 1.6, "E5", .30)
    # 4 擋路的貓（45–48）：靜音，只留風聲
    # 5 回憶（48–55）：音樂盒第一次奏完整主題
    line("music_box", 48, THEME_A + [(n, b + 4, d) for n, b, d in THEME_B], .60, up=12, hold=1.5)
    for k, n in enumerate("D5 A5 F#5 A5 B4 F#5 D5 F#5 G4 D5 B4 A4 D5 A5".split()):
        put("music_box", 48 + k / 2, 1, n, .24)
    pad(48, 2.2, "D", .24); pad(50, 2.2, "Bm", .32); pad(52, 1.2, "G", .46); pad(53, 1.2, "A", .48); pad(54, 1.6, "D", .40)
    # 6 忍住 → 燭火（55–63）：音樂盒漸遠，鋼琴接回
    line("music_box", 55, THEME_A[:3], .22, up=12, hold=1.5)
    line("piano", 58, [("A4", 0, 1), ("D5", 1, 1), ("E5", 2, 1)], .40, hold=1.8)
    put("piano", 58, 3, "G3", .30); put("piano", 58, 3, "D4", .26)
    pad(58, 3.1, "Em7", .22); pad(61, 2.1, "A", .40)
    put("piano", 61, 2, "A2", .36); put("piano", 61.5, 1.5, "E3", .32); put("piano", 62, 1, "A3", .36); put("piano", 62.5, .6, "C#4", .40)
    # 7 回來（63–67）：門鈴一聲，全體奏前半句
    for n, v in (("D6", .5), ("A6", .4)):
        put("bell", 63, 3, n, v)
    line("piano", 63, THEME_A, .72, hold=1.6); line("piano", 63, THEME_A, .46, up=12, hold=1.4)
    line("strings", 63, THEME_A, .62); line("cello", 63, THEME_A, .55, up=-12); line("music_box", 63, THEME_A, .30, up=12, hold=1.5)
    pad(63, 1.1, "A", .50); pad(64, 2.1, "D", .60); pad(66, 1.2, "G", .56)
    arp(64, 2, "D", .50); arp(66, 1, "G", .50)
    # 8 雪停（67–72）：鋼琴獨自補完後半句，落在主和弦
    line("piano", 67, THEME_B[:3], .44, hold=1.6)
    for n, v in (("D5", .42), ("D3", .32), ("A3", .26), ("F#4", .24)):
        put("piano", 69, 3, n, v)
    pad(67, 1.4, "Asus", .16)
    return t


def tone(kind, m, dur, vel, rng):
    """單音合成；回傳單聲道波形。"""
    f = 440 * 2 ** ((m - 69) / 12)
    tail = {"piano": 1.2, "music_box": 1.6, "strings": .5, "cello": .4, "bell": 2.5}[kind]
    t = np.arange(int((dur * SPB + tail) * SR)) / SR
    if kind in ("strings", "cello"):
        out = np.zeros_like(t)
        voices = (-5, 0, 6) if kind == "strings" else (0,)
        for cents in voices:                                     # 多把琴微微走音，聽起來才像合奏
            vib = 1 + .0025 * np.minimum(t / .6, 1) * np.sin(2 * np.pi * (5.1 + rng.random() * .5) * t + rng.random() * 6)
            ph = 2 * np.pi * np.cumsum(f * 2 ** (cents / 1200) * vib) / SR + rng.random() * 6
            for k in range(1, 13):
                if f * k < 6000:
                    out += np.sin(k * ph) / k ** 1.25 * np.exp(-f * k / (1500 + 2200 * vel))
        end = dur * SPB
        env = np.minimum(t / (.35 if kind == "strings" else .12), 1) * np.clip(1 - (t - end) / tail, 0, 1)
        return out / len(voices) * env ** 1.5 * vel
    partials = {"piano": [(k * np.sqrt(1 + .0004 * k * k), 1 / k ** 1.5 * np.exp(-k * (1 - vel) * .35), .55 + .45 * k) for k in range(1, 11)],
                "music_box": [(1, 1, 1.6), (2.0, .18, 2.6), (5.4, .22, 7), (8.9, .06, 12)],
                "bell": [(1, 1, 1.1), (2.76, .5, 2), (5.4, .25, 4), (8.9, .1, 7)]}[kind]
    base = (f / 262) ** .5 if kind == "piano" else 1             # 高音衰減較快
    out = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-d * base * t) for r, a, d in partials if f * r < 16000)
    out *= np.minimum(t / (.006 if kind == "piano" else .002), 1)
    end = dur * SPB
    return out * np.where(t > end, np.exp(-(t - end) * 5), 1) * np.minimum((t[-1] - t) / .05, 1) * vel


def fft_filter(x, gain):
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(np.fft.rfft(x) * gain(f), len(x))


def render(tracks):
    rng = np.random.default_rng(7)
    n = int(BEATS * SPB * SR)
    buf = np.zeros((2, n + 6 * SR))
    mix = {"piano": (.30, -.12), "music_box": (.24, .25), "strings": (.11, .0), "cello": (.26, .2), "bell": (.10, -.35)}
    for kind, notes in tracks.items():
        gain, pan = mix[kind]
        for b, d, m, v in notes:
            w, i = tone(kind, m, d, v, rng) * gain, int(b * SPB * SR)
            p = pan + (.35 * np.clip((m - 60) / 24, -1, 1) if kind in ("piano", "strings") else 0)
            w = w[:buf.shape[1] - i]
            buf[0, i:i + len(w)] += w * np.sqrt((1 - p) / 2)
            buf[1, i:i + len(w)] += w * np.sqrt((1 + p) / 2)
    # 殘響：左右各一段衰減雜訊
    t = np.arange(int(2.4 * SR)) / SR
    size = buf.shape[1] + len(t)
    for c in range(2):
        ir = fft_filter(rng.standard_normal(len(t)), lambda f: (f > 200) / (1 + (f / 3500) ** 2)) * np.exp(-t * 2.6)
        ir /= np.sqrt((ir ** 2).sum())
        buf[c] += .28 * np.fft.irfft(np.fft.rfft(buf[c], size) * np.fft.rfft(ir, size), size)[:buf.shape[1]]
    music, t = buf[:, :n], np.arange(n) / SR
    music /= np.abs(music).max()
    cut = np.interp(t / SPB, [0, 44.4, 45, 47.98, 48, 72], [1, 1, 0, 0, 1, 1])          # 貓出現的那一拍，連餘音一起收掉
    # 風聲：戶外段落大、店內小，靜音段最清楚
    level = np.interp(t / SPB, [0, 1, 8, 12, 40, 42, 45, 47.5, 49, 55, 57, 58, 61, 63, 65, 66, 68, 72], [0, 1, .8, .15, .15, .6, .9, .9, .1, .1, .2, .6, .5, .5, .05, .05, .2, 0])
    gust = .7 + .3 * np.sin(2 * np.pi * .13 * t) * np.sin(2 * np.pi * .05 * t + 1)
    wind = np.stack([fft_filter(rng.standard_normal(n), lambda f: (f / 250) / (1 + (f / 420) ** 3)) for _ in range(2)])
    wind *= .035 / wind.std() * level * gust
    out = music * cut * .85 + wind
    out *= np.minimum((t[-1] - t) / .8, 1)
    out = np.tanh(out * 1.7 / np.abs(out).max())                 # 柔和壓縮：拉高安靜段，不削波
    return out * .85 / np.abs(out).max()


def write_midi(tracks, path):
    """Format 1 MIDI；每個樂器一軌，可直接拖進 DAW 換音色。"""
    tpq, prog = 480, {"piano": 0, "music_box": 10, "strings": 48, "cello": 42, "bell": 14}

    def var(x):
        b = [x & 127]
        while x := x >> 7:
            b.insert(0, x & 127 | 128)
        return bytes(b)

    chunk = lambda d: b"MTrk" + struct.pack(">I", len(d)) + d
    end = b"\x00\xff\x2f\x00"
    out = [chunk(b"\x00\xff\x51\x03" + int(6e7 / BPM).to_bytes(3, "big") + b"\x00\xff\x58\x04\x04\x02\x18\x08" + b"\x00\xff\x59\x02\x02\x00" + end)]
    for ch, (k, notes) in enumerate(tracks.items()):
        ev = []
        for p in {n[2] for n in notes}:                          # 同音重疊時，前一個音先收掉
            same = sorted(n for n in notes if n[2] == p)
            for x, y in zip(same, [*same[1:], None]):
                stop = min(x[0] + x[1], y[0] if y else BEATS, BEATS)
                if stop > x[0]:
                    ev += [(round(x[0] * tpq), 1, p, max(1, int(x[3] * 127))), (round(stop * tpq), 0, p, 0)]
        d, now = b"\x00\xff\x03" + var(len(k)) + k.encode() + bytes([0, 0xC0 | ch, prog[k]]), 0
        for tick, on, p, v in sorted(ev):
            d += var(tick - now) + bytes([(0x90 if on else 0x80) | ch, p, v])
            now = tick
        out.append(chunk(d + end))
    path.write_bytes(b"MThd" + struct.pack(">IHHH", 6, 1, len(out), tpq) + b"".join(out))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    score = compose()
    write_midi(score, OUT / "score.mid")
    pcm = (render(score).T * 32767).astype("<i2")
    tmp = OUT / "guide.wav"
    with wave.open(str(tmp), "wb") as w:
        w.setparams((2, 2, SR, 0, "NONE", ""))
        w.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-c:a", "libmp3lame", "-b:a", "192k", str(OUT / "guide.mp3")], check=True)
    tmp.unlink()
    print("配樂:", OUT)
