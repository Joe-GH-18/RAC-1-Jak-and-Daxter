#!/usr/bin/env python3
"""burst.py NAME COUNT INTERVAL [BUTTONS:READS@SECONDS ...]: presses through the test input (as tools/moveprobe.py)
while raw window dumps (xwd, about 13 ms each) are taken every INTERVAL seconds; afterwards a contact sheet of
crops around the hero -> build/NAME.png (time since the first press on each)."""
import os, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live
from armorpad import BITS
from PIL import Image, ImageDraw
S = 0x1606320
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TMP = os.path.join(ROOT, "build", "burst")
os.makedirs(TMP, exist_ok=True)
name, count, interval, steps = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), sys.argv[4:]
win = subprocess.run(["xdotool", "search", "--name", "NPEA00385"], capture_output=True, text=True).stdout.split()[-1]
frames = []


def shoot():
    for k in range(count):
        path = os.path.join(TMP, f"{k:03d}.xwd")
        with open(path, "wb") as f:
            subprocess.run(["xwd", "-id", win, "-silent"], stdout=f)
        frames.append((time.time(), path))
        time.sleep(interval)


t0 = time.time()
th = threading.Thread(target=shoot)
th.start()
for step in steps:
    what, _, secs = step.partition("@")
    what, _, reads = what.partition(":")
    bits = 0
    if what != "none":
        for b in what.split("+"):
            bits |= BITS[b]
    live.peek(f"w {S + 0x3c0:x} {bits:08x}", f"w {S + 0x3c4:x} {int(reads or 0):08x}")
    time.sleep(float(secs or 0.2))
live.peek(f"w {S + 0x3c0:x} 00000000", f"w {S + 0x3c4:x} 00000000")
th.join()
procs = [subprocess.Popen(["convert", p, "-crop", "640x660+640+330", "-resize", "260x268", p[:-4] + ".png"]) for _, p in frames]
for p in procs:
    p.wait()
crops = []
for t, path in frames:
    c = Image.open(path[:-4] + ".png").convert("RGB")
    ImageDraw.Draw(c).text((4, 4), f"{t - t0:.2f}s", fill=(255, 255, 255))
    crops.append(c)
cols = 8
sheet = Image.new("RGB", (260 * cols, 268 * ((len(crops) + cols - 1) // cols)))
for k, c in enumerate(crops):
    sheet.paste(c, ((k % cols) * 260, (k // cols) * 268))
sheet.save(os.path.join(ROOT, "build", name + ".png"))
for _, p in frames:
    os.remove(p)
