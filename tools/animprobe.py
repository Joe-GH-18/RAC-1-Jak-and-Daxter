#!/usr/bin/env python3
"""animprobe.py: the game's side of tools/animcheck.py, through the probe of a build.py --jak-probe build
(mods/jak/probe.py) in a game run under tools/trace.py (tools/boot.py starts one).

  animprobe.py poses [--flags N] [--out FILE] [LABEL ...]
      every keyframe of each of Jak's animations (animcheck's slots: Jak's 148.. and his in Ratchet's), posed by the
      game's own code (0xf3fe0 .. 0xf34e8) on the hero's moby. --flags 0 (default 2): 1 joint effects, 2 joint
      manipulators. Writes FILE (default build/animcheck/game_poses.json) for animcheck.py --game, which compares
      them with OpenGOAL's.
  animprobe.py log [--out FILE] STEP ...
      --own-pad uses the mod test input (stick forward and buttons only, no physical pad).
      the hero frame by frame (probe's ring) while the pad does STEPs (as tools/padprobe.py: BUTTONS@SECONDS,
      buttons joined by +, 'stick' the left stick forward, 'back', 'left', 'right' the other ways, 'none'); FILE default build/animcheck/log.json.
"""
import argparse
import json
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]
import live  # noqa: E402
from mods.jak import probe  # noqa: E402

HERO = 0x969CE0
OUT = os.path.join(ROOT, "build", "animcheck")


def probe_address():
    d = json.load(open(os.path.join(ROOT, "build", "addresses.json")))
    addr = d["jak"]["data"].get("jakprobe")
    if not addr:
        sys.exit("this build has no probe (build.py --jak-probe)")
    return int(addr, 16)


def u32(b, at=0):
    return struct.unpack_from(">I", b, at)[0]


def pose(base, a, b, frac, flags, bones):
    """The game's matrices for keyframes a..b at frac: (bones, 16) floats as the game stores them."""
    seq = u32(live.read(base, 4))
    live.peek(f"w {base + 0x10:x} {struct.pack('>IIfI', a, b, frac, flags).hex()}",
              f"w {base:x} {struct.pack('>I', seq + 1).hex()}")
    for _ in range(200):
        if u32(live.read(base + 4, 4)) == seq + 1:
            break
        time.sleep(0.01)
    else:
        sys.exit("the probe does not answer (is the game running a level, with this build?)")
    raw = live.read(base + probe.POSE, 0x40 * bones)
    return list(struct.unpack(f">{16 * bones}f", raw))


def cmd_poses(args):
    import animcheck
    base = probe_address()
    moby = live.u32(HERO + 0x2080)
    model = live.u32(moby + 0x24)
    bones = live.read(model + 8, 1)[0]
    out, notes = {}, {}
    for label, data, times in animcheck.slots():
        if args.only and not any(o in label for o in args.only):
            continue
        slot = int(label.split("slot ")[1].split()[0])
        anim = live.u32(model + 0x48 + 4 * slot)
        head = live.read(anim, 0x20)
        if head[0x10] != data[0x10] or head[:0x10] != data[:0x10]:
            notes[label] = f"slot {slot} holds another animation ({head[0x10]} keyframes, ours {data[0x10]})"
            print(label, "skipped:", notes[label])
            continue
        count = data[0x10]
        table = live.read(anim + 0x1C, 4 * count)
        rec = {}
        for k in range(count):
            fp = u32(table, 4 * k)
            rec[str(k)] = pose(base, fp, fp, 0.0, args.flags, bones)
        out[label] = rec
        print(f"{label}: {count} keyframes", flush=True)
    path = args.out or os.path.join(OUT, "game_poses.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump({"flags": args.flags, "bones": bones, "poses": out, "notes": notes}, open(path, "w"))
    print("wrote", path)


RECORD = struct.Struct(">IIffffffBBBBfIIiiffIfffffffffIf")   # (of 0x80): see mods/jak/probe.py


STICK = {"stick": (0x01, -32767), "back": (0x01, 32767), "left": (0x00, -32767), "right": (0x00, 32767)}


def cmd_log(args):
    import ingame
    base = probe_address()
    live.peek(f"w {base + 0xc:x} 00000000", f"w {base + 8:x} 00000001")
    pad = None if args.own_pad else ingame.pad_node()
    triggers = {"l2": 0x02, "r2": 0x05}

    def ev(kind, code, value):
        now = time.time()
        pad.write(struct.pack("llHHi", int(now), int(now % 1 * 1e6), kind, code, value))

    def put(name, down):
        if name in STICK:                    # the left stick pushed full: stick (forward), back, left, right
            axis, value = STICK[name]
            ev(3, axis, value if down else 0)
        elif name in triggers:
            ev(3, triggers[name], 255 if down else 0)
        else:
            ev(1, ingame.KEYS[name], 1 if down else 0)
    def inject(keys, pressed):
        from armorpad import BITS
        from mods import game, jak
        bits = sum(BITS[key] for key in keys)
        live.peek(f"w {game.STATE + jak.J_TEST_HELD:x} {bits:08x}",
                  f"w {game.STATE + jak.J_TEST_PRESS_N:x} {int(pressed):08x}")

    held = set()
    try:
        for step in args.steps:
            spec, secs = step.rsplit("@", 1)
            want = set() if spec == "none" else set(spec.split("+"))
            if args.own_pad:
                inject(want, bool(want - held))
                held = want
                time.sleep(float(secs))
                continue
            for name in sorted(held - want):     # releases first: two names may share an axis (stick, back)
                put(name, False)
            for name in sorted(want - held):
                put(name, True)
            ev(0, 0, 0)
            held = want
            time.sleep(float(secs))
    finally:
        if args.own_pad:
            inject(set(), False)
        else:
            for name in held:
                put(name, False)
            ev(0, 0, 0)
            pad.close()
    time.sleep(0.3)
    live.peek(f"w {base + 8:x} 00000000")
    n = u32(live.read(base + 0xc, 4))
    first = max(0, n - probe.RING_COUNT)
    raw = live.read(base + probe.RING, probe.RECORD_SIZE * probe.RING_COUNT)
    rows = []
    for i in range(first, n):
        r = RECORD.unpack_from(raw, probe.RECORD_SIZE * (i % probe.RING_COUNT))
        rows.append(dict(zip(("frame", "state", "x", "y", "z", "vx", "vy", "vz", "kf", "next", "blend_from", "anim",
                              "frac", "kf_ptr", "next_ptr", "move", "t", "fwd_x", "fwd_y", "held", "speed", "target",
                              "yaw", "jvx", "jvy", "jvz", "stick", "spin", "forward", "pinned", "height"), r)))
    path = args.out or os.path.join(OUT, "log.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump({"steps": args.steps, "rows": rows}, open(path, "w"))
    print(f"wrote {path}: {len(rows)} frames ({n - first} of {n} logged)")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("poses")
    p.add_argument("--flags", type=int, default=2)
    p.add_argument("--out")
    p.add_argument("only", nargs="*")
    lg = sub.add_parser("log")
    lg.add_argument("--out")
    lg.add_argument("--own-pad", action="store_true")
    lg.add_argument("steps", nargs="+")
    args = ap.parse_args()
    {"poses": cmd_poses, "log": cmd_log}[args.cmd](args)


if __name__ == "__main__":
    main()
