#!/usr/bin/env python3
"""goto.py X Y Z [DIST] [SIDE]: puts the hero DIST units (default 2.5) before the point X Y Z as the camera looks,
SIDE units to its left, so the point is in view ahead of him (two rounds: the camera turns after the first move).
For screenshots of things in a level (tools/look.py)."""
import math, os, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live

HERO, CAMERA_VIEW = 0x969CE0, 0x9513C0 + 0x350
x, y, z = (float(a) for a in sys.argv[1:4])
dist = float(sys.argv[4]) if len(sys.argv) > 4 else 2.5
side = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0
for wait in (1.5, 1.0):
    v = struct.unpack(">3f", live.read(CAMERA_VIEW, 12))
    h = math.hypot(v[0], v[1]) or 1.0
    fx, fy = v[0] / h, v[1] / h
    live.write(HERO + 0x80, struct.pack(">3f", x - dist * fx - side * fy, y - dist * fy + side * fx, z + 0.3))
    time.sleep(wait)
print("hero at", [round(c, 2) for c in struct.unpack(">3f", live.read(HERO + 0x80, 12))])
