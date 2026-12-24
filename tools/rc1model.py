"""Ratchet's model, skeleton and animations in RC1 HD's level files (NOTES.md, "RC1 side").

Reads the player's own RC1 data through rc2data (copied into this folder); nothing here is game data.

Model (class 0 of levelN/engine.ps3): +0 mesh offset, +8 bone count (111), +0xc animation count, +0x14 the bind
matrices (0x40 a bone), +0x18 the joint tree (0x10 a bone: three floats, the bone's offset from its parent, and a
word 0x70000000 | parent * 0x40). The bind matrices have identity rotation; their last row is minus the bone's
place in the model.

Animation (one per entry of the level's player animation table, engine.ps3 +0x18): +0x10 frame count, +0x11 loop
byte, +0x1c the frames' offsets. A frame: f32, u16 flags, u16 size / 16 - 1, u16 offset and u16 count of the
scale list, u16 offset and u16 count of the translation list (offsets from +0x10); at +0x10 one quaternion per bone
(int16 x, y, z, w; 0x7fff = 1), the bone's rotation against its parent; then the lists, 8 bytes an entry: int16 x,
y, z and u16 (bone << 8 | kind), kind 0x80 a scale (4096 = 1), kind 0 a translation (model units) replacing the
bone's offset from its parent.
"""
import os
import struct
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))
sys.path.insert(0, _HERE)
import rc2data  # noqa: E402
from ppu import RC1_ELF  # noqa: E402

ANIMATIONS = 134
_rc1 = None


def rc1():
    global _rc1
    if _rc1 is None:
        _rc1 = rc2data.Rc2(rc2data.find(RC1_ELF, "rc1"), "rc1")
    return _rc1


def level(n=1):
    return rc1().read(f"level{n}/engine.ps3")


def model_bytes(lvl=1, cls=0):
    data, start, size = rc2data._model(rc1(), lvl, cls)
    return data[start:start + size]


class Skeleton:
    def __init__(self, m):
        self.n = m[8]
        inv_off, tree_off = struct.unpack_from(">II", m, 0x14)
        self.offset = np.zeros((self.n, 3))
        self.parent = np.zeros(self.n, int)
        for i in range(self.n):
            x, y, z, w = struct.unpack_from(">fffI", m, tree_off + 0x10 * i)
            self.offset[i] = (x, y, z)
            self.parent[i] = (w & 0xFFFFFF) // 0x40 if i else -1
        inv = np.frombuffer(m[inv_off:inv_off + 0x40 * self.n], ">f4").reshape(self.n, 4, 4).astype(float)
        self.bind = -inv[:, 3, :3]                  # each bone's place in the model
        self.bind[0] = 0


class Mesh:
    """Ratchet's mesh: vertices (position, normal, uv, 4 weights 0..255, 4 bones) and the groups' triangles."""

    def __init__(self, m):
        me = struct.unpack_from(">I", m, 0)[0]
        gc = struct.unpack_from(">I", m, me)[0]
        go = struct.unpack_from(">I", m, me + 8)[0]
        vb, ib = struct.unpack_from(">II", m, me + 0x10)
        self.groups = [struct.unpack_from(">IIII", m, go + 0x10 * i) for i in range(gc)]
        total = max(g[1] + g[2] for g in self.groups)
        nv = (ib - vb) // 0x28
        dt = np.dtype([("p", ">f4", 3), ("n", ">f4", 3), ("uv", ">f4", 2), ("w", "u1", 4), ("b", "u1", 4)])
        self.v = np.frombuffer(m[vb:vb + 0x28 * nv], dtype=dt)
        self.i = np.array(struct.unpack_from(f">{total}H", m, ib))

    def triangles(self):
        """Triangles of all groups (the index list is strips laid out as triangles: NOTES)."""
        out = []
        for g in self.groups:
            idx = self.i[g[1]:g[1] + g[2]]
            for k in range(0, len(idx) - 2, 3):
                a, b, c = idx[k:k + 3]
                if a != b and b != c and a != c:
                    out.append((a, b, c))
        return np.array(out)


def animation_bytes(lvl, index):
    data = level(lvl)
    table = struct.unpack_from(">I", data, 0x18)[0]
    offs = struct.unpack_from(f">{ANIMATIONS}I", data, table)
    start = offs[index]
    if not start:
        return None
    end = min([o for o in offs if o > start] + [len(data)])
    return data[start:end]


def decode_frame(a, off, n):
    t, flags, size, s_off, s_cnt, t_off, t_cnt = struct.unpack_from(">fHHHHHH", a, off)
    q = np.array(struct.unpack_from(f">{4 * n}h", a, off + 0x10), float).reshape(n, 4) / 32767.0
    scale, trans = {}, {}
    for k in range(s_cnt):
        x, y, z, tag = struct.unpack_from(">hhhH", a, off + 0x10 + s_off + 8 * k)
        scale[tag >> 8] = np.array((x, y, z)) / 4096.0
    for k in range(t_cnt):
        x, y, z, tag = struct.unpack_from(">hhhH", a, off + 0x10 + t_off + 8 * k)
        trans[tag >> 8] = np.array((x, y, z), float)
    return {"t": t, "flags": flags, "q": q, "scale": scale, "trans": trans, "size": (size + 1) * 16}


def decode(a, n=111):
    frames = a[0x10]
    offs = struct.unpack_from(f">{frames}I", a, 0x1C)
    return [decode_frame(a, o, n) for o in offs]


def quat_matrix(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def pose(skel, frame, transpose=False, use_trans=True):
    """World matrices (n, 4, 4) of the bones for a decoded frame (column vectors)."""
    n = skel.n
    world = np.zeros((n, 4, 4))
    for i in range(n):
        q = frame["q"][i]
        q = q / (np.linalg.norm(q) or 1)
        r = quat_matrix(q)
        if transpose:
            r = r.T
        local = np.eye(4)
        local[:3, :3] = r
        if i in frame["scale"]:
            local[:3, :3] = local[:3, :3] @ np.diag(frame["scale"][i])
        local[:3, 3] = frame["trans"][i] if (use_trans and i in frame["trans"]) else skel.offset[i]
        world[i] = local if skel.parent[i] < 0 else world[skel.parent[i]] @ local
    return world


def skin(mesh, skel, world, scale=1.0):
    """Mesh positions posed by bone world matrices (bind: identity rotation at skel.bind)."""
    p = mesh.v["p"].astype(float) * scale
    out = np.zeros_like(p)
    w = mesh.v["w"].astype(float)
    w = w / np.maximum(w.sum(1, keepdims=True), 1)
    for k in range(4):
        b = mesh.v["b"][:, k]
        m = world[b]
        local = p - skel.bind[b]
        out += w[:, k:k + 1] * (np.einsum("nij,nj->ni", m[:, :3, :3], local) + m[:, :3, 3])
    return out
