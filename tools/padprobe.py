#!/usr/bin/env python3
"""padprobe.py STEP ...: drives the pad RPCS3 reads (the controller's evdev node, or tools/vpad.py's) the way a
player does, and logs the hero frame by frame: state, Jak's move and its frame, animation and keyframe, height above
the start, horizontal speed, vertical speed (units a second). Unlike the test input (tools/moveprobe.py: its bits are added after the game's pad
read), presses here go through the game's own pad read, so held / pressed edges behave as on a real pad.

STEP: BUTTONS@SECONDS, buttons joined by + (cross circle square triangle l1 r1 l2 r2 select start, 'stick' = the
left stick full forward, 'none'); each step is held for SECONDS, buttons not named are released."""
import math, os, struct, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ingame, live

S, H, FC = 0x1606320, 0x969CE0, 0xA10710
KEYS = dict(ingame.KEYS)
TRIGGERS = {"l2": 0x02, "r2": 0x05}          # analog on the 8BitDo (and vpad.py)
LOCK = threading.Lock()


def main():
    moby = live.u32(H + 0x2080)
    rows, stop = [], [False]

    def sample():
        while not stop[0]:
            with LOCK:
                d = live.peek(f"r {moby + 0x50:x} 4", f"r {S + 0x480:x} 8", f"r {H + 0x2084:x} 4", f"r {FC:x} 4",
                              f"r {H + 0x80:x} 12", f"r {H + 0xe8:x} 4")
            if FC in d:
                rows.append(d)
            time.sleep(0.003)
    th = threading.Thread(target=sample)
    th.start()
    pad = ingame.pad_node()

    def ev(kind, code, value):
        now = time.time()
        pad.write(struct.pack("llHHi", int(now), int(now % 1 * 1e6), kind, code, value))
    held = set()
    try:
        for step in sys.argv[1:]:
            spec, secs = step.rsplit("@", 1)
            want = set() if spec == "none" else set(spec.split("+"))
            for name in sorted(held | want):
                down = 1 if name in want else 0
                if (name in held) == bool(down):
                    continue
                if name == "stick":
                    ev(3, 0x01, -32767 if down else 0)
                elif name in TRIGGERS:
                    ev(3, TRIGGERS[name], 255 if down else 0)
                else:
                    ev(1, KEYS[name], down)
            ev(0, 0, 0)
            held = want
            time.sleep(float(secs))
        for name in held:
            if name == "stick":
                ev(3, 0x01, 0)
            elif name in TRIGGERS:
                ev(3, TRIGGERS[name], 0)
            else:
                ev(1, KEYS[name], 0)
        ev(0, 0, 0)
    finally:
        pad.close()
    time.sleep(0.2)
    stop[0] = True
    th.join()
    z0, prev, last = None, None, None
    for d in rows:
        fc = struct.unpack(">I", d[FC])[0]
        if fc == last:
            continue
        kf, nx, fr, an = d[moby + 0x50]
        mv, jt = struct.unpack(">ii", d[S + 0x480])
        st = struct.unpack(">I", d[H + 0x2084])[0]
        x, y, z = struct.unpack(">3f", d[H + 0x80])
        z0 = z if z0 is None else z0
        hs = math.hypot(x - prev[1], y - prev[2]) / max(1, fc - prev[0]) * 60 if prev else 0.0
        prev, last = (fc, x, y), fc
        vz = struct.unpack(">f", d[H + 0xe8])[0] * 60
        print(f"{fc} st {st:2x} move {mv:2d} t {jt:4d} anim {an:3d} kf {kf:2d} z {z - z0:6.2f} hspd {hs:5.1f} vz {vz:6.2f}")


if __name__ == "__main__":
    main()
