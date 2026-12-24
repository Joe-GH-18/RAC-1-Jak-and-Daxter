#!/usr/bin/env python3
"""look.py [--turn] [--zoom] NAME: a screenshot of the game (build/NAME.png, 640x360), and with --zoom a crop around
the hero at the screen's centre (build/NAME_zoom.png). --turn first turns the hero to face the camera."""
import math, os, struct, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live
from PIL import Image
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
HERO = 0x969CE0
args = [a for a in sys.argv[1:] if not a.startswith("--")]
name = args[0] if args else "look"
if "--turn" in sys.argv:
    y = struct.unpack(">f", live.read(HERO + 0x98, 4))[0] + math.pi
    y = y - 2 * math.pi if y > math.pi else y
    m = live.u32(HERO + 0x2080)
    live.write(HERO + 0x98, struct.pack(">f", y))
    live.write(m + 0x48, struct.pack(">f", y))
    time.sleep(0.03)
win = subprocess.run(["xdotool", "search", "--name", "NPEA00385"], capture_output=True, text=True).stdout.split()[-1]
full = os.path.join(ROOT, "build", name + "_full.png")
subprocess.run(["import", "-window", win, full])
im = Image.open(full)
im.resize((640, 360)).save(os.path.join(ROOT, "build", name + ".png"))
if "--zoom" in sys.argv:
    w, h = im.size
    im.crop((int(w * 0.40), int(h * 0.42), int(w * 0.60), int(h * 0.86))).resize((420, 500), Image.LANCZOS).save(
        os.path.join(ROOT, "build", name + "_zoom.png"))
