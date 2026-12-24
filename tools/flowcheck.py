#!/usr/bin/env python3
"""flowcheck.py [NAME ...]: Jak's chains of moves, played on the pad in a build.py --jak-probe game (tools/boot.py)
and logged frame by frame (tools/animprobe.py log), for SPEC 5.5 against Jak 1's state machine (goal_src
engine/target/target.gc: which state may go to which, from when).

Each chain is a pad script (animprobe's STEPs). Printed per chain: only the frames where something changes (the
buttons held, the hero's state, Jak's move, the animation), with his ground speed (units a second), vertical speed
and height above where the chain began; then the frames between each press and the move it starts. The logs go to
build/flow/NAME.json. No NAME: every chain. The wrench must be in his hand (Circle is the spin kick only then).

  --show NAME   print a saved log again (no game needed)
"""
import json
import os
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "build", "flow")

MOVES = {0: "-", 1: "spin", 2: "airspin", 3: "roll", 4: "rolljump", 5: "punch", 6: "uppercut", 7: "dive",
         8: "dive-land", 9: "flipjump", 10: "duckjump"}
BUTTONS = {0x08: "R1", 0x20: "O", 0x40: "X", 0x80: "[]"}

HERO = 0x969CE0
START = (263.98, 101.9, 54.8)       # each chain starts here (the gate's lawn on the save's level; "back" runs toward
                                    # the camera: a ledge 12 units behind, then the void)
FAR = (263.98, 104.6, 54.8)         # (the chains with a roll jump)
# Jak 1 (target.gc) for each: what should happen, checked by eye against the printout
CHAINS = {
    "roll_tap": ("roll, Cross tapped early in it: the roll jump at the roll's end (target-wheel: wheel-jump-pre-window)",
                 ["none@0.2", "back@0.4", "back+r1@0.1", "back+r1+cross@0.07", "back+r1@1.2", "none@0.4"]),
    "roll_late": ("roll, Cross pressed just after it: the roll jump (wheel-jump-post-window 0.1 s)",
                  ["none@0.2", "back@0.4", "back+r1@0.43", "back+r1+cross@0.07", "back+r1@1.1", "none@0.4"]),
    "spin_still": ("spin kick, stick let go: he stands (*attack-mods*, target speed 0)",
                   ["none@0.4", "circle@0.06", "none@0.8"]),
    "spin_run": ("spin kick while running: he goes on at the run's speed (*attack-mods* top 10 m/s)",
                 ["none@0.2", "back@0.5", "back+circle@0.06", "back@0.6", "none@0.4"]),
    "spin_jump": ("Cross early in the spin kick: the jump at once (target-attack, from its first frame)",
                  ["none@0.3", "circle@0.06", "circle+cross@0.08", "none@1.0"]),
    "punch_upper": ("Cross in the punch after 0.1 s: the uppercut",
                    ["none@0.2", "back@0.4", "back+square@0.15", "back+square+cross@0.07", "back@1.2", "none@0.3"]),
    "punch_upper_early": ("Cross in the punch's first frames, Square held: lost (Jak 1); then no stop",
                          ["none@0.2", "back@0.4", "back+square@0.03", "back+square+cross@0.05", "back+square@0.1",
                           "back@0.8", "none@0.3"]),
    "punch_upper_tap": ("Square tapped, then Cross early: the uppercut (Square let go opens it sooner)",
                        ["none@0.2", "back@0.4", "back+square@0.03", "back@0.02", "back+cross@0.07", "back@1.2",
                         "none@0.3"]),
    "air_chain": ("jump, double jump, air spin kick, landing, roll: each on its press",
                  ["none@0.2", "back@0.3", "back+cross@0.12", "back@0.25", "back+cross@0.08", "back@0.15",
                   "back+circle@0.06", "back@0.9", "back+r1@0.6", "back@0.3", "none@0.3"]),
    "land_spin": ("jump, Circle as he lands: the spin kick on the landing (target-hit-ground)",
                  ["none@0.2", "back@0.3", "back+cross@0.1", "back@0.5", "back+circle@0.3", "back@0.6", "none@0.3"]),
    "dive": ("jump, Square: the dive, its landing, then Cross held in its window: the flop jump",
             ["none@0.2", "cross@0.15", "none@0.2", "square@0.06", "none@0.6", "cross@0.3", "none@0.8"]),
}


def show(name):
    d = json.load(open(os.path.join(OUT, name + ".json")))
    rows = d["rows"]
    print(f"== {name}: {CHAINS[name][0] if name in CHAINS else ''}")
    if not rows:
        return
    z0 = rows[0]["z"]
    prev = None
    presses = []
    for i, x in enumerate(rows):
        held = x["held"] & 0xff
        key = (held, x["state"], x["move"], x["anim"])
        if prev is not None:
            new = held & ~prev[0]
            for bit, label in BUTTONS.items():
                if new & bit:
                    presses.append((label, x["frame"], i))
        if key != prev:
            b = "+".join(label for bit, label in BUTTONS.items() if held & bit) or "."
            print(f"  {x['frame']:6d} {b:8s} state {x['state']:#04x} {MOVES.get(x['move'], x['move']):9s}"
                  f" t {x['t'] if x['move'] else '-':>3} anim {x['anim']:3d}  speed {x['speed'] * 60:6.2f}"
                  f"  vz {x['vz'] * 60:6.2f}  z {x['z'] - z0:+.3f}")
        prev = key
    for label, frame, i in presses:     # the next change of move or state after the press
        for x in rows[i:i + 90]:
            if x["move"] != rows[i - 1]["move"] or x["state"] != rows[i - 1]["state"]:
                print(f"  {label} at {frame}: {MOVES.get(x['move'], x['move'])} / state {x['state']:#04x}"
                      f" after {x['frame'] - frame} frames")
                break
        else:
            print(f"  {label} at {frame}: nothing changed")


def main():
    args = sys.argv[1:]
    if args and args[0] == "--show":
        for name in args[1:]:
            show(name)
        return
    for name in args or list(CHAINS):
        path = os.path.join(OUT, name + ".json")
        sys.path.insert(0, HERE)
        import live
        live.write(HERO + 0x80, struct.pack(">3f", *(FAR if "roll" in name else START)))
        time.sleep(1.0)
        subprocess.run([sys.executable, os.path.join(HERE, "animprobe.py"), "log", "--out", path, *CHAINS[name][1]],
                       check=True, stdout=subprocess.DEVNULL)
        show(name)


if __name__ == "__main__":
    main()
