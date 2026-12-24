#!/usr/bin/env python3
"""animcheck.py [--game FILE] [NAME ...]: Jak's animations in the mod, keyframe by keyframe, against OpenGOAL's own.

The reference (OpenGOAL, jak-project): every animation's frames read from the art group on the player's disc
(tools/jakalign.decode, OpenGOAL's decompress_anim), put together the way Jak 1 does it:
  * the skeleton (process-drawable.gc make-nodes-from-jg, logic-target.gc init-target): cspace 0 the root (Jak's
    control trans), cspace 1 align with no function (never drawn: it only feeds the aligner's root motion), cspace 2
    the prejoint, cspace<-parented-matrix-joint! under the root (its matrix: Jak's 1.4 scale), then the joint geo's
    joints under their parents;
  * a joint (cspace<-parented-transformq-joint!, joint.cpp of jak-project): its rotation times its own scale, divided
    by its parent bone's scale when that scale's w is not 0 (every animated joint: finalize-frame! and the PS2's
    normalize-frame-quaternions both set w = 1; the prejoint's bone, a matrix joint, never gets one), its offset
    through the parent's whole matrix;
  * between two frames Jak 1 adds both frames weighted (translations and scales linear, the quaternions summed with
    the sign of the first and normalised: new-joint-decompressor process-request!).
Jak 1 plays an animation at its art speed (art-joint-anim +20, frames per 1/60 s) times the rate the state asks.

The mod: the RC1 animation bytes the build makes (mods/jak/assets.parts()), decoded (tools/rc1model.decode) and
posed on Jak's fitted skeleton the way the game does (stored conjugated quaternions, translation entries replacing a
bone's offset). Each of Jak's joints is where the mod's mesh puts it: its rest place carried by the Ratchet bone its
vertices follow (Fit.skin); each vertex of Jak's mesh is skinned with its four RC1 weights. Daxter's joints ride
their bones (Fit.dax_part_of, jakfit.DAX_BONES) against his sidekick-* animation on Jak's LshoulderPad (sidekick.gc).

Both sides are compared in Jak 1 meters (RC1 model units / Fit.scale), RC1's axes. Keyframe i of the mod is the
reference at the time the build sampled it (jak_frames: 30 keyframes a second of real time; "mirror" slots: their
own times).

--game FILE compares a recording of the game's own bone matrices (tools/animprobe.py) instead of the offline pose.
Prints one line per animation and writes build/animcheck/<name>.json (per frame, per joint errors)."""
import argparse
import json
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]
import jakalign  # noqa: E402
import jakdata  # noqa: E402
import jakfit  # noqa: E402
import rc1model  # noqa: E402
from mods.jak import assets  # noqa: E402

OUT = os.path.join(ROOT, "build", "animcheck")


# ---- OpenGOAL's side -----------------------------------------------------------------------------------------
class Reference:
    """One character's animations as Jak 1 poses them (meters, the glTF's axes: x his left, y up, z forward)."""

    def __init__(self, gltf, group_name):
        self.g = gltf
        self.group_name = group_name
        self.art = jakalign.group(group_name) if group_name == "eichar" else jakalign.ArtGroup(group_name)
        self.names = gltf.joint_names
        idx = {node: k for k, node in enumerate(gltf.joints)}
        self.parent = [idx.get(gltf.parent.get(node)) for node in gltf.joints]
        self._cache = {}

    def frames(self, anim):
        if anim not in self._cache:
            frames, _nib = jakalign.decode(self.group_name, anim)
            pre = self.art.matrices(anim, 1)
            self._cache[anim] = (frames, pre)
        return self._cache[anim]

    def count(self, anim):
        return len(self.frames(anim)[0])

    def speed(self, anim):
        return self.art.speed(anim)

    def pose(self, anim, f):
        """World matrices (joints, 4, 4) at frame f (a float: two frames blended as Jak 1 does), relative to the
        root; index 0 (align) is left as the identity (not drawn)."""
        frames, pre = self.frames(anim)
        n = len(frames)
        f = min(max(f, 0.0), n - 1)
        k = min(int(f), n - 2) if n > 1 else 0
        u = f - k if n > 1 else 0.0
        a, b = frames[k], frames[min(k + 1, n - 1)]
        tq = []
        for ja, jb in zip(a, b):
            t = (1 - u) * np.array(ja["t"]) + u * np.array(jb["t"])
            s = (1 - u) * np.array(ja["s"]) + u * np.array(jb["s"])
            qa, qb = np.array(ja["q"]), np.array(jb["q"])
            q = (1 - u) * qa + u * (qb if np.dot(qa, qb) >= 0 else -qb)
            tq.append((t, q / np.linalg.norm(q), s))
        pm = (1 - u) * pre[k] + u * pre[min(k + 1, n - 1)]
        prejoint = pm.T.copy()                    # GOAL rows (translation in the last row) -> column form
        njoints = len(self.names)
        world = np.zeros((njoints, 4, 4))
        scale = np.zeros((njoints, 3))
        world[0] = np.eye(4)
        world[1] = prejoint
        scale[1] = 0                              # a matrix joint's bone has no scale (w 0: nothing divided out)
        for j in range(2, njoints):
            t, q, s = tq[j - 2]
            p = self.parent[j]
            r = jakdata.quat_matrix(q) @ np.diag(s)
            if p is not None and p >= 2:
                r = np.diag(1.0 / scale[p]) @ r   # the parent's own scale out again (w = 1 on transformq joints)
            local = np.eye(4)
            local[:3, :3] = r
            local[:3, 3] = t
            world[j] = (world[p] if p is not None else np.eye(4)) @ local
            scale[j] = s
        return world


# ---- the mod's side ------------------------------------------------------------------------------------------
class JakSkeleton:
    """Ratchet's skeleton with Jak's offsets, as rc1model.pose wants it (model units)."""

    def __init__(self, fit):
        self.n = fit.rsk.n
        self.parent = fit.parent
        self.offset = fit.offset


def mod_pose(skel, frame):
    """The game's pose of one decoded RC1 frame: bone world matrices (n, 4, 4) in model units."""
    fr = dict(frame)
    fr["trans"] = {b: v / 1024.0 for b, v in frame["trans"].items()}
    return rc1model.pose(skel, fr, transpose=True)


def joint_places(fit, world, names):
    """Where the mod's mesh puts each of Jak's joints: its rest place on the bone its vertices follow."""
    out = np.zeros((len(names), 3))
    for k, nm in enumerate(names):
        b = fit.skin.get(nm, 1)
        rest = fit.place(fit.jw[nm][:3, 3])
        out[k] = world[b][:3, :3] @ (fit.bind_q[b].T @ (rest - fit.bind[b])) + world[b][:3, 3]
    return out


class Mesh:
    """Jak's mesh both ways: Jak 1's skinning (glTF weights and inverse binds) and the mod's (RC1 weights)."""

    def __init__(self, fit):
        self.fit = fit
        self.m = fit.jak_mesh()
        g = fit.jak
        self.inv = g.inverse_bind
        self.p = self.m["p"]
        self.rc1 = self.m["p_rc1"]

    def reference(self, world):
        """world: Reference.pose (meters, root relative) -> vertices (meters, glTF axes)."""
        p = np.zeros_like(self.p)
        ph = np.c_[self.p, np.ones(len(self.p))]
        for k in range(4):
            w = self.m["w"][:, k:k + 1]
            mats = world[self.m["j"][:, k]] @ self.inv[self.m["j"][:, k]]
            p += w * np.einsum("nij,nj->ni", mats, ph)[:, :3]
        return p

    def mod(self, world):
        out = np.zeros_like(self.rc1)
        for k in range(4):
            b = self.m["bones"][:, k]
            w = self.m["weights"][:, k:k + 1] / 255.0
            m = world[b]
            local = np.einsum("nji,nj->ni", self.fit.bind_q[b], self.rc1 - self.fit.bind[b])   # the inverse bind
            out += w * (np.einsum("nij,nj->ni", m[:, :3, :3], local) + m[:, :3, 3])
        return out


# ---- what the build made -------------------------------------------------------------------------------------
def slots():
    """[(label, encoded bytes, [(glTF animation, time in s of the animation) per keyframe])]."""
    p = assets.parts()
    out = []
    for (key, names, fps, _rate), data in zip(assets.ANIMATIONS, p["anims"]):
        times = []
        for nm in names:
            n = len(assets.fit().jak.sample_trs(nm, fps))
            times += [(nm, i / fps) for i in range(n)]
        out.append((f"slot {assets.SLOT[key]} {key}", data, times))
    for (slot, spec), data in zip(assets.BASE, p["base"]):
        if spec[0] == "natural":
            times = []
            for nm in spec[1]:
                n = len(assets.fit().jak.sample_trs(nm, 30))
                times += [(nm, i / 30) for i in range(n)]
        else:
            times = list(assets.BASE_PLAN[slot])        # (animation, time, the body's shift: taken back below)
        out.append((f"Ratchet's slot {slot}", data, times))
    return out


def daxter_check(fit, dref, jak_world, anim, f_jak, t, mod_world):
    """Daxter's joints: the mod's (each joint's rest place on its part bone) against his sidekick animation, his
    root on Jak's LshoulderPad (Jak's facing, no scale: sidekick.gc). Meters."""
    dname = jakfit.sidekick_name(anim, fit.dax.animations)
    if dname not in dref.art.anims:
        return None
    fd = min(t * dref.speed(dname) * 60, dref.count(dname) - 1)
    dw = dref.pose(dname, fd)
    seat = jak_world[jak_names().index(jakfit.DAXTER_SEAT)][:3, 3]
    errs = []
    for k, nm in enumerate(dref.names[2:], 2):
        part = fit.dax_part_of.get(nm)
        if part is None:
            continue
        ref = fit.place(seat + dw[k][:3, 3])
        rest = fit.place(fit.dax_t(fit.dax_st_pos[nm]))
        bw = mod_world[part]
        got = bw[:3, :3] @ (fit.bind_q[part].T @ (rest - fit.bind[part])) + bw[:3, 3]
        errs.append(np.linalg.norm(got - ref) / fit.scale)
    return np.array(errs)


_JN = None


def jak_names():
    global _JN
    if _JN is None:
        _JN = assets.fit().jak.joint_names
    return _JN


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("only", nargs="*", help="labels or glTF names to check (default: all)")
    ap.add_argument("--game", help="a recording of the game's bone matrices (tools/animprobe.py)")
    args = ap.parse_args()
    fit = assets.fit()
    ref = Reference(fit.jak, "eichar")
    dref = Reference(fit.dax, "sidekick")
    skel = JakSkeleton(fit)
    mesh = Mesh(fit)
    names = jak_names()
    game = json.load(open(args.game))["poses"] if args.game else None
    # Jak's joints with a bone of their own (jakfit.BONE_JOINT) and the vertices that hang on those alone; the others
    # (straps, hair, ears, shoulder pad, trouser helpers) ride the nearest bone rigidly (jakfit.SKIN)
    own = np.array([nm in {v for v in jakfit.BONE_JOINT.values() if isinstance(v, str)} for nm in names])
    helper = np.array([nm in {j for j, _p in jakfit.HELPERS.values()} for nm in names])
    own |= helper                                    # (they have bones of their own now: jakfit.HELPERS)
    vown = np.all(own[mesh.m["j"]] | (mesh.m["w"] <= 0), axis=1)
    os.makedirs(OUT, exist_ok=True)
    summary = []
    print(f"{'animation':38s} {'kf':>3s} | own joints cm: max | mesh cm: mean  max | mesh on own joints cm: max | "
          f"helpers cm: max | daxter cm: max" + (" | game-offline cm: max" if game is not None else ""))
    for label, data, times in slots():
        if args.only and not any(o in label or any(o == x[0] for x in filter(None, times)) for o in args.only):
            continue
        frames = rc1model.decode(data)
        if game is not None:
            rec = game.get(label)
            if not rec:
                continue
        rows = []
        for i, fr in enumerate(frames):
            if times[i] is None:
                continue
            anim, t = times[i][:2]
            shift = times[i][2] if len(times[i]) > 2 else np.zeros(3)
            f = t * ref.speed(anim) * 60                     # the art frame Jak 1 shows at that time (rate 1)
            world_ref = ref.pose(anim, f)
            gap = None
            if game is not None:
                if str(i) not in rec:
                    continue
                world_mod = np.array(rec[str(i)]).reshape(-1, 4, 4).transpose(0, 2, 1)   # the game's: row vectors
                offline = mod_pose(skel, fr)
                gap = float(np.abs(world_mod[:, :3, 3] - offline[:, :3, 3]).max() / fit.scale)
            else:
                world_mod = mod_pose(skel, fr)
            world_mod = world_mod.copy()
            world_mod[:, :3, 3] -= shift                     # (Jak's body moved onto Ratchet's ledge or water)
            got = joint_places(fit, world_mod, names)
            want = np.array([fit.place(world_ref[k][:3, 3]) for k in range(len(names))])
            je = np.linalg.norm(got - want, axis=1) / fit.scale
            je[:2] = 0                                       # align (not drawn in Jak 1), prejoint (no vertices)
            ve = np.linalg.norm(mesh.mod(world_mod) - fit.place(mesh.reference(world_ref)), axis=1) / fit.scale
            de = daxter_check(fit, dref, world_ref, anim, f, t, world_mod)
            rows.append({"kf": i, "anim": anim, "t": t, "art_frame": f, "joints": je.tolist(), "game_gap": gap,
                         "mesh_mean": float(ve.mean()), "mesh_max": float(ve.max()),
                         "mesh_own_max": float(ve[vown].max()),
                         "mesh_worst_vertex": int(ve.argmax()),
                         "daxter": de.tolist() if de is not None else None})
        if not rows:
            continue
        J = np.array([r["joints"] for r in rows])
        mm = np.array([r["mesh_mean"] for r in rows])
        mx = np.array([r["mesh_max"] for r in rows])
        mo = max(r["mesh_own_max"] for r in rows)
        dx = max((max(r["daxter"]) for r in rows if r["daxter"]), default=float("nan"))
        gp = max((r["game_gap"] for r in rows if r["game_gap"] is not None), default=None)
        print(f"{label:38s} {len(rows):3d} | {100 * J[:, own].max():18.2f} | {100 * mm.mean():10.2f} {100 * mx.max():5.1f}"
              f" | {100 * mo:26.2f} | {100 * J[:, ~own].max():15.1f} | {100 * dx:14.1f}" +
              (f" | {100 * gp:20.3f}" if gp is not None else ""))
        json.dump({"label": label, "joint_names": names, "rows": rows},
                  open(os.path.join(OUT, label.replace(" ", "_").replace("'", "") + ("_game" if game else "") + ".json"), "w"))
        summary.append({"label": label, "own_joints": float(J[:, own].max()), "mesh_mean": float(mm.mean()),
                        "mesh_max": float(mx.max()), "mesh_own_max": float(mo), "helpers": float(J[:, ~own].max()),
                        "daxter": dx, "game_gap": gp})
    json.dump(summary, open(os.path.join(OUT, "summary_game.json" if game else "summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
