#!/usr/bin/env python3
"""Reels: HTML s funkcí render(t) a window.CFG -> MP4 1080x1920, 30 fps.

python3 render_reel.py reel.html vystup/ [hlas.mp3]   celé video (reel.mp4, cover.jpg)
python3 render_reel.py reel.html vystup/ --t 0.8 4 9   jen kontrolní snímky (nahled.jpg)
Hudba i zvuky se počítají v numpy, takže bez licencí; pod hlasem se ztiší.
"""
import sys, pathlib, subprocess, wave
from multiprocessing import Pool
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

FPS, SR, WORKERS = 30, 48000, 4


def shoot(job):
    url, times, names = job
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--allow-file-access-from-files"])
        pg = b.new_page(viewport={"width": 1080, "height": 1920})
        pg.goto(url)
        pg.evaluate("Promise.all([...document.fonts].map(f => f.load())).then(() => 0)")
        pg.evaluate("render(0)"); pg.wait_for_timeout(300)
        cfg = pg.evaluate("window.CFG")
        for t, n in zip(times, names):
            pg.evaluate(f"render({t})"); pg.screenshot(path=n, type="jpeg", quality=94)
        b.close()
    return cfg


def audio(cfg, voice, path):
    n = int(SR * cfg["dur"]); t = np.arange(n) / SR; rng = np.random.default_rng(3)
    bed, fx, v = np.zeros(n), np.zeros(n), np.zeros(n)

    def add(o, at, s):
        k = max(0, int(at * SR)); s = s[:max(0, n - k)]; o[k:k + len(s)] += s

    def tone(f, d, dec):
        x = np.arange(int(d * SR)) / SR
        return sum(g * np.sin(2 * np.pi * f * (i + 1) * x) for i, g in enumerate((1, .35, .12))) * np.exp(-x * dec) * np.minimum(1, x / .004)

    def noise(d, k):
        return np.convolve(rng.standard_normal(int(d * SR)), np.ones(k) / k, "same")

    beat = 60 / 112
    chords = [(220, [440, 523.25, 659.25, 783.99]), (174.61, [349.23, 440, 523.25, 659.25]),
              (130.81, [392, 523.25, 659.25, 783.99]), (196, [392, 493.88, 587.33, 783.99])]
    for k in range(int(cfg["dur"] / beat) + 1):
        at = k * beat; root, notes = chords[k // 4 % 4]
        if k % 4 == 0:
            x = np.arange(int(4 * beat * SR)) / SR; e = np.minimum(1, x / .25) * np.minimum(1, (4 * beat - x) / .25)
            add(bed, at, sum(np.sin(np.pi * f * x) + .6 * np.sin(np.pi * f * 1.004 * x) for f in notes) * e * .035)
        add(bed, at, tone(root / 2, .45, 7) * .16)
        x = np.arange(int(.22 * SR)) / SR
        add(bed, at, np.sin(2 * np.pi * (48 * x + 4 * (1 - np.exp(-x * 30)))) * np.exp(-x * 16) * .32)
        x = np.arange(int(.05 * SR)) / SR
        add(bed, at + beat / 2, np.diff(rng.standard_normal(len(x)), prepend=0) * np.exp(-x * 90) * .05)
        for j in range(2):
            add(bed, at + j * beat / 2, tone(notes[(k * 2 + j * 3) % 4] * 2, .5, 9) * .05)
    for a in cfg.get("cuts", []):
        s = noise(.5, 30); add(fx, a - .3, s * np.sin(np.linspace(0, np.pi, len(s))) ** 2 * .5)
    for a in cfg.get("pop", []):
        s = noise(.25, 4); add(fx, a, s * np.exp(-np.arange(len(s)) / SR * 22) * .5)
        for i, f in enumerate((783.99, 1046.5, 1318.5)): add(fx, a + i * .06, tone(f, 1.2, 4) * .13)
    for a in cfg.get("thud", []): add(fx, a, tone(150, .25, 25) * .4)
    for i, a in enumerate(cfg.get("ticks", [])): add(fx, a, tone(1046.5 * 1.122 ** (i * 2), .4, 12) * .16)
    for a in cfg.get("fire", []):
        x = np.arange(int(1.2 * SR)) / SR
        add(fx, a, noise(1.2, 60) * np.exp(-x * 6) * 1.3 + noise(1.2, 2) * np.exp(-x * 4) * (rng.random(len(x)) > .9985) * 2)
    duck = np.zeros(n)
    if voice:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", voice, "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True, check=True).stdout
        src = np.frombuffer(raw, np.int16) / 32768; f = int(.02 * SR)
        for a, z, at in cfg["vo"]:
            s = src[int(a * SR):int(z * SR)].copy(); s[:f] *= np.linspace(0, 1, f); s[-f:] *= np.linspace(1, 0, f); add(v, at, s)
        v /= abs(v).max(); w = int(.15 * SR); c = np.cumsum(np.r_[0, abs(v)]); i = np.arange(n)
        env = (c[np.minimum(n, i + w)] - c[np.maximum(0, i - w)]) / (2 * w); duck = np.clip(env / (env.max() * .2), 0, 1)
    o = bed / abs(bed).max() * .5 * (1 - .68 * duck) + fx * .45 * (1 - .4 * duck) + v * .9
    o = np.tanh(o * np.clip((cfg["dur"] - t) / .7, 0, 1) * 1.05) * .93
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2); f.setsampwidth(2); f.setframerate(SR)
        f.writeframes(np.repeat((o * 32767).astype(np.int16)[:, None], 2, 1).tobytes())


if __name__ == "__main__":
    url, out = pathlib.Path(sys.argv[1]).resolve().as_uri(), pathlib.Path(sys.argv[2]).resolve()
    fr = out / "frames"; fr.mkdir(parents=True, exist_ok=True)
    if "--t" in sys.argv:
        ts = [float(x) for x in sys.argv[sys.argv.index("--t") + 1:]]
        names = [str(fr / f"t{i}.jpg") for i in range(len(ts))]; shoot((url, ts, names))
        sheet = Image.new("RGB", (5 * 432, -(-len(ts) // 5) * 768))
        for i, f in enumerate(names): sheet.paste(Image.open(f).resize((432, 768)), (i % 5 * 432, i // 5 * 768))
        sheet.save(out / "nahled.jpg", quality=90); sys.exit(print("hotovo", out / "nahled.jpg"))
    cfg = shoot((url, [], [])); shoot((url, [cfg.get("cover", 1.5)], [str(out / "cover.jpg")]))
    n = int(FPS * cfg["dur"])
    with Pool(WORKERS) as p:
        p.map(shoot, [(url, [k / FPS for k in range(i, n, WORKERS)], [str(fr / f"{k:04d}.jpg") for k in range(i, n, WORKERS)]) for i in range(WORKERS)])
    audio(cfg, sys.argv[3] if len(sys.argv) > 3 else None, out / "audio.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(fr / "%04d.jpg"), "-i", str(out / "audio.wav"),
                    "-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-pix_fmt", "yuv420p", "-b:v", "4500k", "-maxrate", "5000k",
                    "-bufsize", "9000k", "-g", "60", "-c:a", "aac", "-b:a", "128k", "-ar", str(SR), "-shortest", "-movflags", "+faststart", str(out / "reel.mp4")], check=True)
    print("hotovo", out / "reel.mp4")
