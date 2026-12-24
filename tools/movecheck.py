#!/usr/bin/env python3
"""movecheck.py LOG ...: a move as the game played it (tools/animprobe.py log) against Jak 1.

Per frame while one of Jak's animations plays (slots 148..): the keyframe the game shows (keyframe + fraction), how
far it went since the last frame (Jak 1 plays every move at its art speed: the surface tables' align-speed is 1.0 in
all of them, target.gc; each slot has its own sample rate, 30 or 60 Hz),
the art frame of Jak 1's animation that keyframe is, Jak's speed along the ground and up (RC1 units a second), and
for moves that Jak 1 drives by root motion (target.gc compute-alignment!/align!: the roll, the punch, the wheel
flip) the speed the align joint gives at that art frame (tools/jakalign.py, 0.571 units a meter, the bank's
wheel-flip-dist / art-dist). Summary per animation: frames shown, mean keyframes a frame, and the speed error."""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]
import jakalign  # noqa: E402
from mods.jak import assets  # noqa: E402

M = assets.M
ROOT_MOTION = {"eichar-duck-roll": 1.0, "eichar-attack-punch": 1.0, "eichar-wheel-flip": 17.3 / 12.5}


def slot_names():
    out = {}
    for key, names, _fps, _rate in assets.ANIMATIONS:
        out[assets.SLOT[key]] = names[0]
    return out


def ref_speed(anim, f):
    """Jak 1's ground speed (units a second) from the align joint at art frame f (60 ticks a second at its speed)."""
    g = jakalign.group()
    t = np.array([m[3, :3] for m in g.matrices(anim, 0)])
    sp = g.speed(anim)
    n = len(t)

    def at(x):
        x = min(max(x, 0.0), n - 1)
        k = min(int(x), n - 2)
        return t[k] + (t[k + 1] - t[k]) * (x - k)
    d = at(f + sp) - at(f)
    return math.hypot(d[0], d[2]) * 60 * M * ROOT_MOTION[anim]


def main():
    names = slot_names()
    rates = {assets.SLOT[key]: (fps, rate) for key, _, fps, rate in assets.ANIMATIONS}

    def position(r):
        if r.get("pinned") or not math.isfinite(r["frac"]):
            return r["kf"]  # fraction blends two poses at the same time
        if r["blend_from"] == 255 and r["anim"] in rates:
            return r["next"]
        return r["kf"] + r["frac"]

    for path in sys.argv[1:]:
        rows = json.load(open(path))["rows"]
        print(f"== {os.path.basename(path)}")
        prev, stats = None, {}
        for r in rows:
            anim = r["anim"]
            pos = position(r)
            hs = math.hypot(r["vx"], r["vy"]) * 60
            line = f"{r['frame']:6d} st {r['state']:#04x} move {r['move']:2d} t {r['t']:4d} anim {anim:3d} kf {pos:6.2f}"
            if prev is not None and prev["anim"] == anim and anim in names:
                ppos = position(prev)
                step = pos - ppos
                gap = r["frame"] - prev["frame"]
                line += f" step {step / max(gap, 1):5.2f}"
                nm = names[anim]
                fps, rate = rates[anim]
                art = pos / fps * jakalign.group().speed(nm) * 60
                line += f" art {art:5.1f}"
                s = stats.setdefault(nm, {"frames": 0, "steps": [], "err": [], "rate": rate})
                s["frames"] += gap
                if step >= 0:
                    s["steps"].append(step / max(gap, 1))
                if nm in ROOT_MOTION:
                    want = ref_speed(nm, art)
                    line += f" speed {hs:5.2f} jak1 {want:5.2f}"
                    s["err"].append(hs - want)
                else:
                    line += f" speed {hs:5.2f}"
            else:
                line += f" speed {hs:5.2f}"
            line += f" vz {r['vz'] * 60:6.2f} z {r['z']:7.3f}"
            print(line)
            prev = r
        for nm, s in stats.items():
            st = np.array(s["steps"]) if s["steps"] else np.zeros(1)
            e = np.array(s["err"])
            print(f"  {nm}: {s['frames']} frames, keyframes a frame mean {st.mean():.3f} (min {st.min():.2f} max "
                  f"{st.max():.2f}, nominal {s['rate']:.3f})" + (f", speed vs Jak 1: mean {e.mean():+.2f} max |{np.abs(e).max():.2f}|"
                                                     f" units/s" if len(e) else ""))


if __name__ == "__main__":
    main()


def displacement(path, slot, anim, first_speed=None):
    """Distance along the ground since the animation went on, per frame, against Jak 1's: the align joint's travel to
    the art frame shown (x the bank's scaling), plus Jak 1's entry tick when first_speed is given (m/s: target-wheel's
    wheel-speed-min; 0 for a punch from standing, whose first tick keeps his speed), before the align takes over.
    RC1 units."""
    rows = [r for r in json.load(open(path))["rows"]]
    idx = [k for k, r in enumerate(rows) if r["anim"] == slot]
    if not idx:
        return []
    g = jakalign.group()
    t = np.array([m[3, :3] for m in g.matrices(anim, 0)])
    sp = g.speed(anim)
    n = len(t)

    def at(x):
        x = min(max(x, 0.0), n - 1)
        k = min(int(x), n - 2)
        return t[k] + (t[k + 1] - t[k]) * (x - k)
    r0 = rows[idx[0] - 1]
    f0 = rows[idx[0]]["frame"]
    out, dist, prev = [], 0.0, (r0["x"], r0["y"])
    for k in idx:
        r = rows[k]
        dist += math.hypot(r["x"] - prev[0], r["y"] - prev[1])
        prev = (r["x"], r["y"])
        ticks = r["frame"] - f0 + 1
        art = (ticks - (0 if first_speed is None else 1)) * sp
        d = at(art) - at(0)
        want = math.hypot(d[0], d[2]) * M * ROOT_MOTION[anim] + (first_speed * M / 60 if first_speed else 0)
        out.append((ticks, dist, want))
    return out
