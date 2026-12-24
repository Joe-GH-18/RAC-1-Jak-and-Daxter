"""Jak 1's models from the player's own disc image, through the OpenGOAL extractor copied into this folder.

    export()          runs opengoal/bin/extractor on the image (default: the *.iso in this folder, or the path in
                      jak_iso.path / JAK_ISO) and writes one .glb per model with skeleton and animations to
                      build/og/decompiler_out/jak1/levels/<level>/, and every texture page as .png files to
                      build/og/decompiler_out/jak1/textures/<page>/ (about 15 s)
    sbk(name)         a sound bank of the disc (SBK/<name>.SBK, from the same extraction)
    texture(name)     one of those textures ("<page>/<texture>") as an RGBA array (alpha as on the PS2: 128 opaque)
    Gltf(path)        reads such a .glb: mesh, skin, rest pose, animations, textures

Nothing taken from the disc goes into a repository: the export lives in build/ (git-ignored).
"""
import glob
import io
import json
import os
import struct
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OG = os.path.join(HERE, "opengoal")
OUT = os.path.join(HERE, "build", "og")
LEVELS = os.path.join(OUT, "decompiler_out", "jak1", "levels")
TEXTURES = os.path.join(OUT, "decompiler_out", "jak1", "textures")

JAK = "common/eichar-lod0.glb"
DAXTER = "common/sidekick-lod0.glb"
ORB = "common/money-lod0.glb"
CELL = "common/fuel-cell-lod0.glb"


class Missing(Exception):
    pass


def iso_path():
    path = os.environ.get("JAK_ISO")
    if not path:
        try:
            with open(os.path.join(HERE, "jak_iso.path")) as f:
                path = f.readline().strip()
        except OSError:
            path = None
    if not path:
        isos = sorted(glob.glob(os.path.join(HERE, "*.iso")))
        path = isos[0] if isos else None
    if not path or not os.path.exists(path):
        raise Missing("Jak 1's PS2 disc image is not known: put the .iso into this folder, set JAK_ISO or write "
                      "its path into jak_iso.path")
    return path


def export(force=False):
    """The models as .glb files (runs the extractor when they're missing)."""
    # the textures came later (2026-11-15: the eyes, which the .glb files leave out): an older export is redone
    if not force and os.path.exists(os.path.join(LEVELS, JAK)) and os.path.exists(os.path.join(TEXTURES, EYE_CHECK)):
        return LEVELS
    iso = iso_path()
    os.makedirs(OUT, exist_ok=True)
    for name in ("decompiler", "goal_src", "game"):
        link = os.path.join(OUT, name)
        if not os.path.lexists(link):
            os.symlink(os.path.join(OG, "data", name), link)
    log = open(os.path.join(OUT, "extract.log"), "w")
    cmd = [os.path.join(OG, "bin", "extractor"), "--proj-path", OUT, "-g", "jak1", "-e", "-d",
           "--extract-path", os.path.join(OUT, "iso_data", "jak1"),
           "--decomp-config-override", json.dumps({"rip_levels": True, "levels_extract": True,
                                                       "save_texture_pngs": True}), iso]
    result = subprocess.run(cmd, cwd=OUT, stdout=log, stderr=subprocess.STDOUT)
    if result.returncode or not os.path.exists(os.path.join(LEVELS, JAK)):
        raise Missing(f"OpenGOAL's extractor could not read {iso} (see {log.name}). It supports the NTSC, PAL "
                      "and Japanese Jak 1 discs.")
    return LEVELS


def model(name):
    return Gltf(os.path.join(export(), name))


def sbk(name="COMMON"):
    """A sound bank file of the disc (SBK/<name>.SBK, as the extractor copied it out of the image)."""
    export()
    found = glob.glob(os.path.join(OUT, "iso_data", "jak1", "**", "SBK", name + ".SBK"), recursive=True)
    if not found:
        raise Missing(f"SBK/{name}.SBK is not in the extracted disc ({os.path.join(OUT, 'iso_data')}); "
                      "delete build/og and build again")
    with open(found[0], "rb") as f:
        return f.read()


EYE_CHECK = "common/autoeye-pupil.png"


def texture(name):
    from PIL import Image
    export()
    return np.asarray(Image.open(os.path.join(TEXTURES, name + ".png")).convert("RGBA"))


_COMP = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def quat_matrix(q):
    """glTF quaternion (x, y, z, w) -> 3x3."""
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def trs(t, r, s):
    m = np.eye(4)
    m[:3, :3] = quat_matrix(r) @ np.diag(s)
    m[:3, 3] = t
    return m


class Gltf:
    def __init__(self, path):
        self.path = path
        b = open(path, "rb").read()
        n = struct.unpack_from("<I", b, 12)[0]
        self.j = json.loads(b[20:20 + n])
        rest = 20 + n
        blen = struct.unpack_from("<I", b, rest)[0]
        self.bin = b[rest + 8:rest + 8 + blen]
        j = self.j
        self.nodes = j["nodes"]
        self.parent = {}
        for i, nd in enumerate(self.nodes):
            for c in nd.get("children", []):
                self.parent[c] = i
        skin = j["skins"][0]
        self.joints = skin["joints"]                    # node indices
        self.joint_names = [self.nodes[i].get("name", "?") for i in self.joints]
        self.inverse_bind = self.accessor(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
        self.animations = {a["name"]: a for a in j.get("animations", [])}

    def accessor(self, k):
        a = self.j["accessors"][k]
        v = self.j["bufferViews"][a["bufferView"]]
        dt = np.dtype(_COMP[a["componentType"]])
        nc = _NCOMP[a["type"]]
        start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = v.get("byteStride", 0)
        count = a["count"]
        if stride and stride != dt.itemsize * nc:
            rows = [np.frombuffer(self.bin, dt, nc, start + stride * i) for i in range(count)]
            out = np.array(rows)
        else:
            out = np.frombuffer(self.bin, dt, count * nc, start).reshape(count, nc)
        if a.get("normalized"):
            out = out.astype(float) / np.iinfo(dt).max
        return out if nc > 1 else out[:, 0]

    def rest_local(self, node):
        nd = self.nodes[node]
        if "matrix" in nd:
            return np.array(nd["matrix"]).reshape(4, 4).T
        return trs(nd.get("translation", (0, 0, 0)), nd.get("rotation", (0, 0, 0, 1)), nd.get("scale", (1, 1, 1)))

    def world(self, local):
        """local: dict node -> 4x4. World matrices for every node (rest where not given)."""
        out = {}

        def get(i):
            if i in out:
                return out[i]
            m = local.get(i)
            if m is None:
                m = self.rest_local(i)
            p = self.parent.get(i)
            out[i] = m if p is None else get(p) @ m
            return out[i]
        for i in range(len(self.nodes)):
            get(i)
        return out

    def mesh(self):
        """All primitives merged: positions, normals, uvs, joints (skin joint index), weights, faces, per-face
        primitive, materials. Only the vertices the faces use are kept."""
        P, N, UV, J, W, F, FP = [], [], [], [], [], [], []
        base = 0
        prims = self.j["meshes"][0]["primitives"]
        for pi, p in enumerate(prims):
            at = p["attributes"]
            idx = self.accessor(p["indices"]).astype(int)
            used = np.unique(idx)
            remap = np.full(int(used.max()) + 1, -1)
            remap[used] = np.arange(len(used)) + base
            P.append(self.accessor(at["POSITION"])[used])
            N.append(self.accessor(at["NORMAL"])[used])
            UV.append(self.accessor(at["TEXCOORD_0"])[used])
            J.append(self.accessor(at["JOINTS_0"])[used].astype(int))
            W.append(np.asarray(self.accessor(at["WEIGHTS_0"])[used], float))
            mode = p.get("mode", 4)
            if mode == 4:
                tri = remap[idx].reshape(-1, 3)
            elif mode == 5:
                tri = [(remap[idx[k]], remap[idx[k + 1]], remap[idx[k + 2]]) if k % 2 == 0 else
                       (remap[idx[k + 1]], remap[idx[k]], remap[idx[k + 2]]) for k in range(len(idx) - 2)]
                tri = np.array(tri)
            else:
                raise ValueError(f"primitive mode {mode}")
            tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
            F.append(tri)
            FP.append(np.full(len(tri), pi))
            base += len(used)
        return {"p": np.concatenate(P), "n": np.concatenate(N), "uv": np.concatenate(UV), "j": np.concatenate(J),
                "w": np.concatenate(W), "f": np.concatenate(F), "prim": np.concatenate(FP),
                "material": [p.get("material") for p in prims]}

    def texture(self, material):
        """The base colour image of a material (RGBA numpy array), or None."""
        from PIL import Image
        if material is None:
            return None
        mat = self.j["materials"][material]
        tex = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
        if not tex:
            return None
        img = self.j["images"][self.j["textures"][tex["index"]]["source"]]
        if "uri" in img:
            import base64
            data = base64.b64decode(img["uri"].split(",", 1)[1])
        else:
            v = self.j["bufferViews"][img["bufferView"]]
            data = self.bin[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]
        return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))

    def texture_name(self, material):
        if material is None:
            return None
        tex = self.j["materials"][material].get("pbrMetallicRoughness", {}).get("baseColorTexture")
        if not tex:
            return None
        return self.j["images"][self.j["textures"][tex["index"]]["source"]].get("name")

    def sample(self, name, fps=60.0):
        """An animation as frames: list of {node: local 4x4}, sampled at fps (linear / slerp)."""
        a = self.animations[name]
        channels = []
        end = 0.0
        for ch in a["channels"]:
            s = a["samplers"][ch["sampler"]]
            t = self.accessor(s["input"]).astype(float)
            v = np.asarray(self.accessor(s["output"]), float)
            channels.append((ch["target"]["node"], ch["target"]["path"], t, v, s.get("interpolation", "LINEAR")))
            end = max(end, t[-1])
        count = max(1, int(round(end * fps)) + 1)
        frames = []
        for k in range(count):
            time = k / fps
            parts = {}
            for node, path, t, v, interp in channels:
                parts.setdefault(node, {})[path] = _interp(t, v, time, path, interp)
            local = {}
            for node, ps in parts.items():
                nd = self.nodes[node]
                local[node] = trs(ps.get("translation", nd.get("translation", (0, 0, 0))),
                                  ps.get("rotation", nd.get("rotation", (0, 0, 0, 1))),
                                  ps.get("scale", nd.get("scale", (1, 1, 1))))
            frames.append(local)
        return frames

    def sample_trs(self, name, fps=60.0):
        """sample() as {node: (translation, rotation quaternion, scale)} (for world1)."""
        a = self.animations[name]
        channels, end = [], 0.0
        for ch in a["channels"]:
            sm = a["samplers"][ch["sampler"]]
            t = self.accessor(sm["input"]).astype(float)
            v = np.asarray(self.accessor(sm["output"]), float)
            channels.append((ch["target"]["node"], ch["target"]["path"], t, v, sm.get("interpolation", "LINEAR")))
            end = max(end, t[-1])
        frames = []
        for k in range(max(1, int(round(end * fps)) + 1)):
            parts = {}
            for node, path, t, v, interp in channels:
                parts.setdefault(node, {})[path] = _interp(t, v, k / fps, path, interp)
            frames.append({node: (ps.get("translation", self.nodes[node].get("translation", (0, 0, 0))),
                                  ps.get("rotation", self.nodes[node].get("rotation", (0, 0, 0, 1))),
                                  ps.get("scale", self.nodes[node].get("scale", (1, 1, 1))))
                           for node, ps in parts.items()})
        return frames

    def world1(self, trs):
        """World matrices the way Jak 1 builds them (joint.gc cspace<-parented-transformq-joint!): a joint's own
        scale is on its rotation, its parent's scale is taken out again (scales do not pile up down a chain), and its
        offset is turned and scaled by the parent's. glTF multiplies the scales down the chain instead, which flings
        a stretched Daxter's hands tens of meters away (his arms stretch up to 8 x in the punch)."""
        out, scale = {}, {}

        def get(i):
            if i in out:
                return out[i]
            if i in trs:
                t, q, sc = trs[i]
                r = quat_matrix(q)
            else:
                m = self.rest_local(i)
                sc = np.linalg.norm(m[:3, :3], axis=0)
                r = m[:3, :3] / np.where(sc > 1e-9, sc, 1)
                t = m[:3, 3]
            sc = np.asarray(sc, float)
            p = self.parent.get(i)
            local = np.eye(4)
            ps = scale[p] if p is not None and p in scale else np.ones(3)
            if p is not None:
                get(p)
                ps = scale[p]
            local[:3, :3] = np.diag(1.0 / ps) @ r @ np.diag(sc)
            local[:3, 3] = t
            scale[i] = sc
            out[i] = local if p is None else out[p] @ local
            return out[i]
        for i in range(len(self.nodes)):
            get(i)
        return out

    def duration(self, name):
        a = self.animations[name]
        return max(float(self.accessor(a["samplers"][c["sampler"]]["input"])[-1]) for c in a["channels"])


def _interp(t, v, time, path, interp):
    if time <= t[0]:
        return v[0]
    if time >= t[-1]:
        return v[-1]
    k = int(np.searchsorted(t, time) - 1)
    u = (time - t[k]) / (t[k + 1] - t[k])
    if interp == "STEP":
        return v[k]
    a, b = v[k], v[k + 1]
    if path == "rotation":
        if np.dot(a, b) < 0:
            b = -b
        q = a * (1 - u) + b * u
        return q / np.linalg.norm(q)
    return a * (1 - u) + b * u


if __name__ == "__main__":
    try:
        print(export(force="--force" in sys.argv))
    except Missing as e:
        sys.exit(str(e))
