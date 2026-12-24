#!/usr/bin/env python3
"""Check tools/animprobe.py logs against OpenGOAL Jak 1 at 60 Hz.

Run with a --jak-probe build and the wrench in hand. For example:
  tools/animprobe.py log --out build/double.json none@0.2 cross@0.16 none@0.2 cross@0.22 none@1
  tools/animprobe.py log --out build/spin.json none@0.2 cross@0.16 none@0.25 circle@0.08 none@1
  tools/aircheck.py build/double.json build/spin.json
  tools/aircheck.py --early build/early.json   # a second X before the allowed window

The probe sees a pad press before the update that acts on it. The next row has that tick's
position and velocity. Compare complete moves, including interruptions by other air moves.
"""
import argparse
import json
import math
import os
import sys
from itertools import groupby

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mods.jak import assets, moves, control

M = control.M
FPS = int(control.FPS)
SLOT = assets.SLOT


def check_jump(rows):
    # The RC1 take-off state can precede the controlled launch by a frame.
    start = next((i for i, r in enumerate(rows)
                  if r["state"] in control.JUMP_STATES and r["vz"] > 0 and not r["move"]), None)
    if start is None:
        return
    art = 0.
    for i in range(start, len(rows)):
        r = rows[i]
        t = i - start
        if r["move"] or r["state"] not in control.JUMP_STATES:
            break
        if t:
            to_apex = int(5 * (r["vz"] * FPS / M + 1))
            left = 20 - art
            art += min(3, left, 5*left/max(1, to_apex)) if t > 1 and left > 0 and to_apex > 0 else 1
        if art >= 39.5:
            break
        where = f"jump tick {t} (frame {r['frame']})"
        assert r["anim"] == SLOT["double-forward"], (where, "interrupted jump", r["anim"])
        if t >= 3:
            assert r["pinned"] == r["anim"], (where, "unpinned")
            assert abs(r["kf"] - art) <= .51, (where, r["kf"], art)
    print(f"  jump  {i-start} ticks checked before transition")


def check_early(rows):
    presses = [i for i in range(1, len(rows)) if rows[i]["state"] in control.JUMP_STATES
               and rows[i]["held"] & moves.BTN_CROSS and not rows[i-1]["held"] & moves.BTN_CROSS]
    assert presses and rows[presses[0]]["vz"] * FPS / M >= 3, "missing early X"
    assert not any(r["state"] == control.STATE_DJUMP for r in rows), "early X became a double jump"
    assert any(r["anim"] == 12 for r in rows[presses[0]:]), "missing landing"
    print("  early second press rejected, landed")


def check(rows, early=False):
    assert rows and all(b["frame"] == a["frame"] + 1 for a, b in zip(rows, rows[1:])), "incomplete trace"
    for r in rows:
        if r["pinned"]:
            assert r["blend_from"] == r["pinned"] == r["anim"], ("late seek", r["frame"], r["anim"])
    check_jump(rows)
    if early:
        return check_early(rows)
    seen = []
    for kind, group in groupby(range(len(rows)), key=lambda i: (
            "spin" if rows[i]["move"] == moves.MOVE_AIRSPIN else
            "double" if rows[i]["state"] == control.STATE_DJUMP and not rows[i]["move"] else None)):
        idx = list(group)
        if not kind or not idx[0]:
            continue
        prev = rows[idx[0] - 1]
        if kind == "double" and prev["state"] not in control.JUMP_STATES:
            continue  # RC1 can stay in state 0xe during the fall after a spin
        seen.append(kind)
        start = prev["z"]
        v = prev["vz"] * FPS / M
        z = 0.0
        held = True
        end = None
        angles = []
        if kind == "spin":
            v = 33775.48 / 4096 if v <= 0 else .25 + math.sqrt(60 * (.5 + v*v / 120))
        for t, i in enumerate(idx):
            r = rows[i]
            where = f"{kind} tick {t} (frame {r['frame']})"
            if kind == "double":
                # target-double-jump uses init-var-jump's raw minimum on entry, then
                # mod-var-jump's collide-adjusted range if X hasn't been released.
                held &= bool(rows[i-1]["held"] & moves.BTN_CROSS)
                if t == 0:
                    v = math.sqrt(120) + .5
                elif held and t <= 6:
                    v = math.sqrt(120 * max(0, .4 + 1.4*t/6 - z)) + .5
                v -= 1
                slot = SLOT["double"] if t < 35 else SLOT["eichar-jump-loop"]
                k = t + 5 if t < 35 else None
            else:
                # +0x2dc is sampled before this update. Earlier probes only work on flat ground.
                height = rows[i-1].get("height", start + M*z - rows[0]["z"])
                if t >= 14 and end is None and (t >= 102 or (v < 0 and height < -v*M*.5)):
                    end = t
                v -= min(1, .5 + max(0, t-29)/60)
                if t < 14:
                    slot, k = SLOT["eichar-attack-from-jump"], t
                elif end is None:
                    slot, k = SLOT["eichar-attack-from-jump-loop"], (t-14) % 10
                else:
                    slot, k = SLOT["eichar-attack-from-jump-end"], t-end
                angles.append(r["spin"])
            v = max(-40, v)
            z += v/FPS
            assert r["anim"] == slot, (where, "slot", r["anim"], slot)
            if k is not None:
                if t >= (3 if kind == "double" else 5):
                    assert r["pinned"] == slot, (where, "unpinned", slot)
                if r["pinned"]:
                    assert (r["kf"], r["next"]) == (k, k), (where, "keyframe", r["kf"], r["next"], k)
                elif r["blend_from"] == 255:
                    assert r["next"] == k, (where, "fade target", r["next"], k)
            if kind == "double":
                target = min(1, max(0, (r["speed"] * FPS / M - 2.5) / 5))
                old = rows[i-1]["forward"]
                assert abs(r["forward"] - min(old+1/FPS, max(old-1/FPS, target))) < .001, (where, "forward")
                if r["pinned"]:
                    # At full forward weight both pointers name the forward sample.
                    w = r["forward"]
                    assert abs(r["frac"] - (0 if w >= 1 else w)) < .001, (where, "blend")
                    if w >= 1:
                        assert r["kf_ptr"] == r["next_ptr"], (where, "running pose")
            actual = r["vz"] * FPS / M
            assert abs(actual-v) < .08, (where, "vertical speed", actual, v)
            if i != idx[-1]:
                assert abs((r["z"]-start)/M-z) < .03, (where, "rise", (r["z"]-start)/M, z)
        # No return to the take-off poses during the handoff to standing/walking.
        after = rows[idx[-1]+1:idx[-1]+4]
        if len(after) == 3 and all(r["state"] in (0, 2) and not r["move"] for r in after):
            assert all(r["anim"] not in (7, 8, 9, 22) for r in after), ("jump replay", kind)
            assert any(r["anim"] in (0, 3, 4, 12) for r in after), ("stuck in air pose", kind)
        if angles:
            # Opening yaw from the align joint, followed by six revolutions a second.
            yaw = assets.root_motion()["AIRSPIN_YAW"]
            for t in range(1, len(angles)):
                delta = (angles[t] - angles[t-1]) % math.tau
                if t < 14:
                    want = yaw[t]
                elif end is None or t-end < 6:
                    want = math.tau/10
                else:
                    want = .2 * abs(math.remainder(angles[t-1], math.tau))
                assert abs(delta-want) < .001, ("spin turn", t, delta, want)
        print(f"  {kind}  {len(idx)} ticks, peak rise {max((rows[i]['z']-start)/M for i in idx):.3f} m")
    assert seen, "no double jump or air spin recorded"
    assert rows[-1]["state"] in (0, 2) and rows[-1]["move"] == 0, "trace ended before landing"
    return seen


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--early", action="store_true", help="expect the early second press to be rejected")
    parser.add_argument("logs", nargs="+")
    args = parser.parse_args()
    for path in args.logs:
        print(path)
        with open(path) as f:
            check(json.load(f)["rows"], args.early)
