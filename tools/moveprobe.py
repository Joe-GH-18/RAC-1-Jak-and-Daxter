#!/usr/bin/env python3
"""moveprobe.py STEP ...: drives the test input (STATE +0x3c0 held, +0x3c4 presses) and samples the hero while it
runs. STEP: BUTTONS[:READS]@SECONDS (held for that long; buttons as tools/armorpad.py, + to combine, 'none' for
nothing), or shot:NAME (a screenshot via tools/look.py). Prints time, state, animation, Jak's move and its frame,
speed, vz and height above the ground."""
import os, struct, subprocess, sys, time, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live
from armorpad import BITS
S, H = 0x1606320, 0x969CE0
LOCK = threading.Lock()
_peek = live.peek


def locked_peek(*a):
    with LOCK:
        return _peek(*a)


live.peek = locked_peek
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def sample():
    d = live.peek(f"r {H + 0x2084:x} 4", f"r {H + 0xe8:x} 4", f"r {H + 0x194:x} 4", f"r {H + 0x88:x} 4",
                  f"r {H + 0x2d8:x} 4", f"r {S + 0x480:x} 8", f"r {H + 0x2080:x} 4")
    st = struct.unpack(">I", d[H + 0x2084])[0]
    vz = struct.unpack(">f", d[H + 0xe8])[0] * 60
    sp = struct.unpack(">f", d[H + 0x194])[0] * 60
    z = struct.unpack(">f", d[H + 0x88])[0] - struct.unpack(">f", d[H + 0x2d8])[0]
    mv, t = struct.unpack(">ii", d[S + 0x480])
    moby = struct.unpack(">I", d[H + 0x2080])[0]
    anim = live.peek(f"r {moby + 0x53:x} 1").get(moby + 0x53, b"\0")[0]
    return st, anim, mv, t, sp, vz, z


def main():
    t0 = time.time()
    log = []
    stop = [False]

    def run():
        last = None
        while not stop[0]:
            s = sample()
            if s[:3] != last:
                log.append((time.time() - t0, s))
                last = s[:3]
            time.sleep(0.01)
    th = threading.Thread(target=run)
    th.start()
    for step in sys.argv[1:]:
        if step.startswith("shot:"):
            with LOCK:
                    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "look.py"), "--zoom", step[5:]])
            continue
        what, _, secs = step.partition("@")
        what, _, reads = what.partition(":")
        bits = 0
        if what != "none":
            for name in what.split("+"):
                bits |= BITS[name]
        live.peek(f"w {S + 0x3c0:x} {bits:08x}", f"w {S + 0x3c4:x} {int(reads or 0):08x}")
        time.sleep(float(secs or 0.2))
    live.peek(f"w {S + 0x3c0:x} 00000000", f"w {S + 0x3c4:x} 00000000")
    time.sleep(0.5)
    stop[0] = True
    th.join()
    names = {0: "-", 1: "SPIN", 2: "AIRSPIN", 3: "ROLL", 4: "ROLLJUMP", 5: "PUNCH", 6: "UPPERCUT", 7: "DIVE", 8: "DIVE_LAND", 9: "FLIPJUMP", 10: "DUCKJUMP"}
    for t, (st, anim, mv, fr, sp, vz, z) in log:
        print(f"{t:6.2f}s state {st:#04x} anim {anim:3d} move {names.get(mv, mv):9s} f{fr:3d} speed {sp:5.1f} vz {vz:6.1f} height {z:5.2f}")


if __name__ == "__main__":
    main()
