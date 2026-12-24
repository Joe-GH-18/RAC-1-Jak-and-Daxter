#!/usr/bin/env python3
"""ctrlprobe.py STEP ...: drives the test input (STATE +0x3c0 held, +0x3c4 presses) like tools/moveprobe.py and logs
the hero frame by frame for Jak's controller (mods/jak/control.py): state, height above the take-off, the vertical
speed the game left and the one Jak's controller wrote, the horizontal speed (from the position), his speed word,
yaw and the controller's velocity. STEP: BUTTONS@SECONDS (buttons as tools/armorpad.py, + to combine, 'none'),
BUTTONS!@SECONDS presses them once (counted as pressed for one pad read) and holds them.
Prints one row per frame seen (the game is read over ptrace, so a frame can be missed)."""
import math, os, struct, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live
from armorpad import BITS

S, H, FC = 0x1606320, 0x969CE0, 0xA10710
LOCK = threading.Lock()


def peek(*a):
    with LOCK:
        return live.peek(*a)


def pad(held, presses=0):
    peek(f"w {S + 0x3c0:x} {held:08x}", f"w {S + 0x3c4:x} {presses:08x}")


def buttons(spec):
    held = 0
    for name in spec.split("+"):
        if name not in ("none", ""):
            held |= BITS[name]
    return held


def main():
    rows, stop = [], [False]

    def sample():
        last = None
        while not stop[0]:
            d = peek(f"r {FC:x} 4", f"r {H + 0x80:x} 16", f"r {H + 0xe0:x} 16", f"r {H + 0x98:x} 4",
                     f"r {H + 0x194:x} 4", f"r {H + 0x2084:x} 4", f"r {H + 0x2dc:x} 4", f"r {S + 0x480:x} 4",
                     f"r {S + 0x7c0:x} 0x30")
            if FC not in d:
                continue
            fc = struct.unpack(">I", d[FC])[0]
            if fc != last:
                rows.append((time.time(), fc, d))
                last = fc
    th = threading.Thread(target=sample)
    th.start()
    for step in sys.argv[1:]:
        spec, secs = step.rsplit("@", 1)
        once = spec.endswith("!")
        b = buttons(spec.rstrip("!"))
        pad(b, 1 if once else 0)
        time.sleep(float(secs))
    pad(0)
    time.sleep(0.3)
    stop[0] = True
    th.join()
    print(" frame st  z+     gvz    vz   hspd  spd   yaw   jvx    jvy  on vjt vjon move ground")
    z0, prev = None, None
    for t, fc, d in rows:
        x, y, z, _ = struct.unpack(">4f", d[H + 0x80])
        vx, vy, vz, _ = struct.unpack(">4f", d[H + 0xe0])
        yaw = struct.unpack(">f", d[H + 0x98])[0]
        spd = struct.unpack(">f", d[H + 0x194])[0] * 60
        st = struct.unpack(">I", d[H + 0x2084])[0]
        gr = struct.unpack(">f", d[H + 0x2dc])[0]
        move = struct.unpack(">i", d[S + 0x480])[0]
        on, cf, jvx, jvy, jvz, vjt, jz0, lo, hi, prevst, gvz, vjon = struct.unpack(">iIfffifffifi", d[S + 0x7c0])
        z0 = z if z0 is None else z0
        hs = 0.0
        if prev and fc > prev[0]:
            hs = math.hypot(x - prev[1], y - prev[2]) / (fc - prev[0]) * 60
        prev = (fc, x, y)
        print(f"{fc:6d} {st:2x} {z - z0:5.2f} {gvz * 60:6.2f} {jvz * 60:6.2f} {hs:5.2f} {spd:5.2f} {yaw:5.2f} "
              f"{jvx * 60:6.2f} {jvy * 60:6.2f} {on:2d} {vjt:3d} {vjon:3d} {move:3d} {gr:5.2f}")


if __name__ == "__main__":
    main()
