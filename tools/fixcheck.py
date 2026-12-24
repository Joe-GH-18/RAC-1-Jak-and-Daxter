#!/usr/bin/env python3
"""fixcheck.py [SECONDS]: in-game checks of the fixes of 2026-12-13 (NOTES), on a build.py --jak-probe build with the
game in a level (tools/boot.py): Jak on, joint 28's chain in the joint list (Jak's: 0 1 98 99 99 99 99 99 110), the
blink (both timers counting, the first eye group's texture entry stepping through its blink textures over SECONDS),
and the right arm's lengths posed by the game with and without the joint effects (a weapon in hand: the forearm
54-56 the same both ways, 1.91 units on Jak)."""
import sys, os, struct, time, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "tools"), ROOT]
import live, animprobe
from mods.jak import assets
HERO, STATE = 0x969CE0, 0x1606320
J_APPLIED, J_BASE, J_BLINK = 0x401, 0x408, 0x870
st = live.read(STATE + 0x400, 0x10)
print("J_ON", st[0], "J_APPLIED", st[1], "J_BASE_ON", st[6])
moby = live.u32(HERO + 0x2080); model = live.u32(moby + 0x24)
print("state", hex(live.u32(HERO + 0x2084)), "anim slot", live.read(moby + 0x53, 1)[0], "hand moby", hex(live.u32(HERO + 0x1090)))
# 1. the joint list's chain of joint 28
jl = live.u32(model + 0x1c)
if jl < model: jl += model
n = live.u32(jl)
e = live.u32(jl + 4 + 4 * 28)
if e < model: e += model
h = live.read(e, 4 + 12)
print("joints", n, "joint 28 chain", list(h[4:4 + struct.unpack('>H', h[:2])[0]]))
# 2. the blink
B = live.u32(STATE + J_BASE)
rows = assets.eye_rows()[0]
g0 = struct.unpack_from(">H", rows, 0)[0]
mesh = live.u32(STATE + 0x414)
groups = live.u32(mesh + 8)
tex = list(struct.unpack_from(">6H", rows, 4))
print("B", hex(B), "mesh", hex(mesh), "groups", hex(groups), "eye group", g0, "textures", tex)
seen, t_end, timers = {}, time.time() + float(sys.argv[1] if len(sys.argv) > 1 else 8), []
while time.time() < t_end:
    r = live.peek(f"r {STATE + J_BLINK:x} 8", f"r {groups + 0x10 * g0:x} 4")
    jb = struct.unpack(">ii", r[STATE + J_BLINK]); ent = struct.unpack(">I", r[groups + 0x10 * g0])[0]
    step = (ent - B) // 0x24
    seen[step] = seen.get(step, 0) + 1
    timers.append(jb)
print("blink timers (first, last)", timers[0], timers[-1], "texture entries seen", {tex.index(k) if k in tex else k: v for k, v in seen.items()})
# 3. the forearm with the weapon overlay (joint effects on) and without
base = animprobe.probe_address()
a, b = live.u32(moby + 0x68), live.u32(moby + 0x6c)
frac = struct.unpack(">f", live.read(moby + 0x54, 4))[0]
bones = live.read(model + 8, 1)[0]
import numpy as np
for flags in (0, 1, 3):
    m = np.array(animprobe.pose(base, a, b, frac, flags, bones)).reshape(-1, 4, 4)
    p = m[:, 3, :3]
    print(f"flags {flags}: upper arm 53-54 {np.linalg.norm(p[54]-p[53]):.3f}  forearm 54-56 {np.linalg.norm(p[56]-p[54]):.3f}  "
          f"hand 56-57 {np.linalg.norm(p[57]-p[56]):.3f}  effects list {hex(live.u32(moby + 0x60))}")
