"""Jak 1's root motion: the 'align' (and 'prejoint') joint of each animation, read from the art group itself.

OpenGOAL's glTF export leaves the first two joints of every animation out (fr3_to_gltf.cpp decompress_anim skips
their matrices), but Jak 1's roll, punch, wheel flip and other moves take their speed from the align joint's motion
(target.gc: compute-alignment!, align!). This reads the extractor's raw art group object
(build/og/decompiler_out/jak1/raw_obj/<name>-ag.go, made from the player's own disc) directly:

  * the object file is OpenGOAL's "v4" format: a 16-byte header (u32 0xffffffff, link length, 4, data length), then
    the data segment, little-endian, pointers stored as offsets into it;
  * the art-group (art-h.gc) at the segment's start: +8 name, +12 length, +32 the elements (pointers to basics, which
    point 4 bytes past their type word);
  * an art-joint-anim: +8 name, +20 speed, +44 frames (joint-anim-compressed-control: num-frames, fixed-qwc,
    frame-qwc, fixed pointer, then one pointer per frame);
  * the fixed block: control bits (14 words), num-joints, matrix-bits, offset-64/32/16, reserved, data at +80. Matrix i
    (0 align, 1 prejoint) is the same in every frame when matrix-bits bit i is clear (64 bytes at the fixed d64
    stream's start), else each frame's d64 stream starts with it. 16 little-endian floats, row-major as GOAL's matrix
    (the last row the translation, in Jak 1's units: 4096 a meter).

align(name) -> list of 4x4 matrices (meters), one per frame. Format credit: OpenGOAL (jak-project).
"""
import functools
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import jakdata  # noqa: E402

RAW = os.path.join(jakdata.OUT, "decompiler_out", "jak1", "raw_obj")
METER = 4096.0


class ArtGroup:
    def __init__(self, name):
        jakdata.export()
        b = open(os.path.join(RAW, name + "-ag.go"), "rb").read()
        tag, link_len, version, size = struct.unpack_from("<4I", b, 0)
        assert tag == 0xFFFFFFFF and version == 4, (name, hex(tag), version)
        self.seg = b[16:16 + size]
        count = self.u32(12)
        self.anims = {}
        for k in range(count):
            p = self.u32(32 + 4 * k)
            if not p or p >= len(self.seg):
                continue
            try:
                nm = self.string(self.u32(p + 4))
            except Exception:
                continue
            frames = self.u32(p + 40)
            if 0 < frames < len(self.seg) and nm.startswith(name.split("-")[0]):
                self.anims[nm] = p

    def u32(self, at):
        return struct.unpack_from("<I", self.seg, at)[0]

    def string(self, p):
        n = self.u32(p)            # a GOAL string: allocated length at +0 of the pointer, then the characters
        raw = self.seg[p + 4:p + 4 + min(n, 128)]
        return raw.split(b"\0")[0].decode("ascii")

    def speed(self, name):
        return struct.unpack_from("<f", self.seg, self.anims[name] + 16)[0]

    def matrices(self, name, which=0):
        """The matrix `which` (0 align, 1 prejoint) of each frame, 4x4 with the translation in the last row,
        in meters."""
        p = self.anims[name]
        ctrl = self.u32(p + 40)
        num, fixed_qwc, frame_qwc, fixed = struct.unpack_from("<4I", self.seg, ctrl)
        matrix_bits = self.u32(fixed + 60)
        off64 = self.u32(fixed + 64)
        out = []
        animated = [(matrix_bits >> i) & 1 for i in range(2)]
        for f in range(num):
            if not animated[which]:      # (the fixed block holds only the matrices that are not animated)
                at = fixed + 80 + off64 + 64 * (which - sum(animated[:which]))
            else:
                frame = self.u32(ctrl + 16 + 4 * f)
                at = frame + 16 + self.u32(frame) + 64 * sum(animated[:which])
            m = np.array(struct.unpack_from("<16f", self.seg, at)).reshape(4, 4)
            m[3, :3] /= METER
            out.append(m)
        return out


@functools.lru_cache(None)
def group(name="eichar"):
    return ArtGroup(name)


def align(anim, group_name="eichar"):
    return group(group_name).matrices(anim, 0)


if __name__ == "__main__":
    g = group(sys.argv[1] if len(sys.argv) > 1 else "eichar")
    names = sys.argv[2:] or sorted(g.anims)
    for nm in names:
        ms = g.matrices(nm, 0)
        t = np.array([m[3, :3] for m in ms])
        fps = g.speed(nm) * 60
        d = np.linalg.norm(np.diff(t[:, [0, 2]], axis=0), axis=1) * fps if len(t) > 1 else np.zeros(1)
        print(f"{nm:40s} {len(ms):3d} fr {fps:4.0f}/s  end x{t[-1,0]:6.2f} y{t[-1,1]:6.2f} z{t[-1,2]:6.2f} m  "
              f"xz speed max {d.max():5.2f} m/s")


def decode(group_name, anim):
    """All joints of an animation, as OpenGOAL's fr3_to_gltf.cpp decompress_anim reads them: per frame a list for
    joints 2.. of (translation (meters), quaternion x y z w, scale), plus the control nibble of each joint."""
    g = group(group_name) if group_name == "eichar" else ArtGroup(group_name)
    p = g.anims[anim]
    ctrl = g.u32(p + 40)
    num, fixed_qwc, frame_qwc, fixed = struct.unpack_from("<4I", g.seg, ctrl)
    bits = struct.unpack_from("<14I", g.seg, fixed)
    nj, mbits = struct.unpack_from("<2I", g.seg, fixed + 56)
    o64, o32, o16 = struct.unpack_from("<3I", g.seg, fixed + 64)
    mat = [((mbits >> i) & 1) == 0 for i in range(2)]        # True: in the fixed data

    class Stream:
        def __init__(self, at):
            self.at = at

        def f32(self):
            v = struct.unpack_from("<f", g.seg, self.at)[0]
            self.at += 4
            return v

        def s16(self):
            v = struct.unpack_from("<h", g.seg, self.at)[0]
            self.at += 2
            return v
    nib = [(bits[t // 8] >> (4 * (t % 8))) & 0xF for t in range(nj)]

    def read(c, flag, d64, d32, d16, out):
        if bool(c & 1) == flag:
            if c & 8:
                t = (d64.f32() / 4096, d64.f32() / 4096, d32.f32() / 4096)
            else:
                t = (d32.s16() * 4 / 4096, d32.s16() * 4 / 4096, d16.s16() * 4 / 4096)
            out["t"] = t
        if bool(c & 2) == flag:
            out["q"] = tuple(d64.s16() / 32768 for _ in range(4))
        if bool(c & 4) == flag:
            out["s"] = (d32.s16() / 4096, d32.s16() / 4096, d16.s16() / 4096)
    base = fixed + 80
    d64, d32, d16 = Stream(base + o64 + 64 * sum(mat)), Stream(base + o32), Stream(base + o16)
    fixed_vals = [dict() for _ in range(nj)]
    for t in range(nj):
        read(nib[t], False, d64, d32, d16, fixed_vals[t])
    frames = []
    for f in range(num):
        fr = g.u32(ctrl + 16 + 4 * f)
        f64, f32_, f16 = struct.unpack_from("<3I", g.seg, fr)
        d64, d32, d16 = Stream(fr + 16 + f64 + 64 * (2 - sum(mat))), Stream(fr + 16 + f32_), Stream(fr + 16 + f16)
        vals = []
        for t in range(nj):
            v = dict(fixed_vals[t])
            read(nib[t], True, d64, d32, d16, v)
            vals.append(v)
        frames.append(vals)
    return frames, nib
