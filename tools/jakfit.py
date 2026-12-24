"""Jak (and Daxter) onto Ratchet's 111-bone skeleton (SPEC 3.2, 3.4; NOTES.md "Fitting").

Jak keeps his own proportions: while he's on, Ratchet's skeleton gets new joint offsets (Jak's joints, in RC1 axes,
scaled so his hips sit at Ratchet's hips), and translations in Ratchet's animations are scaled per bone (TRANS_SCALE)
so they keep their meaning on the new lengths. Jak's mesh is skinned to the bones his joints map to; Daxter, in his
seated pose from the stance animation, rides rigidly on Jak's left shoulder bone. Jak's own animations are written as
RC1 animations (rc1model's format) with a translation for every mapped bone.

Axes: Jak's glTF is x = his left, y up, z forward, meters. RC1 is x forward, y = his left, z up, model units
(bones in 1/1024 of them).
"""
import struct

import numpy as np

import jakdata
import rc1model

# Ratchet's bones (rc1model.Skeleton order) and the Jak joint each one follows. None: keeps Ratchet's offset from
# its parent (face, tail: no mesh on them). A tuple (a, b, t): placed between Jak joints a and b at t.
SPINE = {1: "hips", 2: ("hips", "upper_body", 0.5), 3: "upper_body", 4: ("upper_body", "chest", 1 / 3),
         5: ("upper_body", "chest", 2 / 3), 6: "chest", 7: "neckA", 8: "neckB"}
ARM = {"R": {52: "Rshould", 53: "Rarm", 54: "Rforarm", 55: ("Rforarm", "sk_rhand", 0.2), 56: "sk_rhand",
             57: "rindA", 58: "rindB", 60: "rmidA", 61: "rmidB", 63: "rringA", 64: "rringB", 66: "rpinkA",
             67: "rpinkB", 69: "rthumA", 70: "rthumB", 71: ("Rforarm", "sk_rhand", 0.1)},
       "L": {72: "Lshould", 73: "Larm", 74: "Lforarm", 75: ("Lforarm", "sk_lhand", 0.2), 76: "sk_lhand",
             77: "lindA", 78: "lindB", 80: "lmidA", 81: "lmidB", 83: "lringA", 84: "lringB", 86: "lpinkA",
             87: "lpinkB", 89: "lthumA", 90: "lthumB", 91: ("Lforarm", "sk_lhand", 0.1)}}
LEG = {"R": {92: "Rthigh", 93: "Rknee", 94: "Rankle", 95: ("Rankle", "Rball", 0.5), 96: "Rball", 97: "Rtoes"},
       "L": {98: "Lthigh", 99: "Lknee", 100: "Lankle", 101: ("Lankle", "Lball", 0.5), 102: "Lball", 103: "Ltoes"}}
BONE_JOINT = {**SPINE, **ARM["R"], **ARM["L"], **LEG["R"], **LEG["L"]}

# Jak's joints -> the Ratchet bone their vertices follow.
SKIN = {"align": 1, "prejoint": 1, "main": 1, "hips": 1, "belt": 1, "upper_body": 3, "chest": 6,
        "packStrapTop": 6, "packStrapMid": 6, "collarL": 6, "collarR": 6, "neckA": 7,
        "neckB": 8, "MhairA": 8, "MhairB": 8, "Learbase": 8, "Learmid": 8, "Rearbase": 8, "Rearmid": 8,
        "mouth": 8, "browL": 8, "browR": 8, "eyeL": 8, "eyeR": 8,
        "LshoulderPad": 73, "Lshould": 72, "Larm": 73, "Lforarm": 74, "sk_lhand": 76,
        "Rshould": 52, "Rarm": 53, "Rforarm": 54, "sk_rhand": 56,
        "Lthigh": 98, "shirtLthigh": 98, "pantsLthigh": 98, "Lknee": 99, "pantsLknee": 99, "Lankle": 100,
        "ankleLStrap": 99, "Lball": 102, "LbigToe": 102, "Ltoes": 102, "footLStrap": 100,
        "Rthigh": 92, "shirtRthigh": 92, "pantsRthigh": 92, "Rknee": 93, "pantsRknee": 93, "Rankle": 94,
        "ankleRStrap": 93, "Rball": 96, "RbigToe": 96, "Rtoes": 96, "footRStrap": 94}
for side, bones in (("l", ARM["L"]), ("r", ARM["R"])):
    for b, j in bones.items():
        if isinstance(j, str):
            SKIN.setdefault(j, b)
    for strap in ("TopTop", "TopMid", "BotTop", "BotMid"):
        SKIN[f"hand{side.upper()}Strap{strap}"] = 76 if side == "l" else 56

DAXTER_BONE = 6           # Jak's chest: Daxter sits on his left shoulder, carried by the chest (the clavicle
                          # swung him in front of Jak's face under Ratchet's idle: seen in game 2026-11-10)
DAXTER_JOINT = "chest"
DAXTER_SEAT = "LshoulderPad"      # Jak 1's: Daxter's root is this joint's place (sidekick.gc, logic-target.gc)
# Daxter moved in Jak's animation space (meters: x his left, z forward) from where the stance puts him: beside the
# head instead of over his face (build/dax_offsets.png, 2026-11-10)
DAXTER_OFFSET = (0.0, 0.0, 0.0)   # (was (0.20, -0.08, -0.18) while he was placed 1.4 x too big: see daxter_mesh)
STANCE = ("eichar-stance-loop", "sidekick-stance-loop")

# Daxter animated (Jak 1 plays a sidekick-* animation in step with each of Jak's: sidekick.gc, *sidekick-remap*): his
# mesh is skinned to six of Ratchet's bones Jak's mesh does not use, 41..46 (two chains under the head, 8: 41 -> 42 ->
# 43, 44 -> 45 -> 46). Ratchet's own animations turn them but never move them (no translation entries) and no joint
# manipulator acts on them; while Jak is on, mods/jak gives them no turn in Ratchet's animations (Daxter then sits in
# his bind pose, the seated stance, carried by Jak's head), and Jak's animations carry Daxter's own motion.
# Part bone: (the Daxter joint it follows, the Daxter joints whose vertices it carries)
DAX_PARTS = {
    41: ("chest", ("align", "prejoint", "main", "upper_body", "upper_bodyB", "chest", "neckA")),
    42: ("head", ("neckB", "head", "earBaseL", "earMidL", "flapBaseL", "flapMidL", "flapBaseR", "flapMidR",
                  "earBaseR", "earMidR", "Leye", "Reye")),
    43: ("tailMid", ("tailBase", "tailMid", "tailEnd")),
    44: ("Lelbow", ("Lshoulder", "Lelbow", "Lhand", "LmiddleA", "LmiddleB", "LindexA", "LindexB", "LthumbA", "LthumbB")),
    45: ("Relbow", ("Rshoulder", "Relbow", "Rhand", "RmiddleA", "RmiddleB", "RindexA", "RindexB", "RthumbA", "RthumbB")),
    46: ("hips", ("hips", "Lthigh", "Lknee", "Lankle", "Lball", "Rthigh", "Rknee", "Rankle", "Rball")),
}
DAX_PART_OF = {j: b for b, (_rep, js) in DAX_PARTS.items() for j in js}

# Jak 1 moves joints the 111-bone skeleton had no bone for (tools/animcheck.py, 2026-11-24: hand straps up to 70 cm
# off, hair, ears, trouser knees, shoulder pad, waist): Ratchet's bones Jak's mesh leaves free carry them. Each one's
# parent is the bone its vertices rode before, so where one of Ratchet's own animations plays on Jak (they never
# carry these joints' data: mods/jak jak_interp puts them back on their rest place) Jak looks as he did; his own
# animations give them Jak 1's motion. Free and safe: Ratchet's third finger segments (Jak's fingers have two; no
# translation or scale in any of the 19 levels' animations), 71 and 91 (leaves between forearm and hand), 95 and 101
# (between ankle and ball: the ball then hangs on the ankle), and the face bones that no joint list of the model runs
# through (its +0x1c list uses 18, 21..24, 49, 50 and the tail 104..110: those stay Ratchet's).
#   bone: (Jak joint, parent bone)
HELPERS = {
    59: ("handRStrapTopTop", 56), 62: ("handRStrapTopMid", 56), 65: ("handRStrapBotTop", 56), 68: ("handRStrapBotMid", 56),
    79: ("handLStrapTopTop", 76), 82: ("handLStrapTopMid", 76), 85: ("handLStrapBotTop", 76), 88: ("handLStrapBotMid", 76),
    91: ("LshoulderPad", 73), 95: ("pantsRknee", 93), 101: ("pantsLknee", 99),
    9: ("main", 1), 10: ("belt", 1), 11: ("MhairA", 8), 12: ("MhairB", 8), 13: ("Learbase", 8), 14: ("Learmid", 8),
    15: ("Rearbase", 8), 16: ("Rearmid", 8), 17: ("mouth", 8), 19: ("browL", 8),
    25: ("collarL", 6), 26: ("collarR", 6), 27: ("packStrapTop", 6), 28: ("packStrapMid", 6),
    # the tail keeps its own chain (the model's joint list 25..28 runs 0, 1, 104, 105, ...): Jak 1's shirt flaps hang
    # on the hips, as these do (they rode the thighs: 57..69 cm off in the jumps)
    104: ("shirtLthigh", 1), 105: ("shirtRthigh", 104),
    # The ankle and foot straps (2026-12-13): Jak 1 turns them up to 112 degrees about their joints (the run, the
    # jumps) with their vertices 10..17 cm out, so riding the leg rigidly put them 13..22 cm off. A bone must come after
    # its parent, so the left ones (children of 99, 100) can only use 103 or the tail's end: Ratchet's toe tips 97 and
    # 103 (no vertices of Jak's, in no joint's chain), and 109 / 110, the last two of the tail. Joint 28's chain in the
    # model's joint list runs 0, 1, 104..110: while Jak is on it is rewritten to 110's ancestors on Jak (JOINT_CHAINS).
    97: ("footRStrap", 94), 103: ("footLStrap", 100), 109: ("ankleRStrap", 93), 110: ("ankleLStrap", 99),
}
REPARENT = {96: 94, 102: 100}       # the balls, their old parents 95 / 101 being helpers now
# Daxter: 23 bones (he had 6 rigid parts, DAX_PARTS, which keep their numbers for mods/jak jak_daxq), all hung on
# Jak's head (8) as before; his joints without one ride their nearest ancestor that has one. Chosen by how far each
# joint moves against its parent in Jak 1 (2026-11-24): upper_bodyB 89 cm, neckB 36, the ankles 25 got bones;
# upper_body 14, the ear tips 8, Jak's right brow 9 gave theirs up.
DAX_BONES = {41: "chest", 42: "head", 43: "tailMid", 44: "Lelbow", 45: "Relbow", 46: "hips",
             29: "main", 30: "upper_bodyB", 31: "earBaseL", 32: "Lankle", 33: "earBaseR", 34: "Rankle", 20: "neckB",
             35: "tailBase", 36: "tailEnd", 37: "Lshoulder", 38: "Lhand", 39: "Rshoulder", 40: "Rhand",
             47: "Lthigh", 48: "Lknee", 51: "Rthigh", 71: "Rknee"}
DAX_PARENT = 8
for _b in (*HELPERS, *DAX_BONES):    # (71, 91, 95, 101 were in-between bones of Ratchet's arms and feet)
    BONE_JOINT.pop(_b, None)
assert not set(HELPERS) & set(DAX_BONES) and not (set(HELPERS) | set(DAX_BONES)) & {18, 21, 22, 23, 24, 49, 50}
assert all(HELPERS[b][1] == b - 1 for b in HELPERS if 104 < b <= 108) and HELPERS.get(104, ("", 1))[1] == 1   # (tail chain)
SIDEKICK_REMAP = {"run-right": "run", "run-left": "run", "walk-right": "walk", "walk-left": "walk"}


def sidekick_name(jak_name, available):
    """Daxter's animation for one of Jak's (Jak 1's *sidekick-remap*; the stance without one)."""
    base = jak_name[len("eichar-"):]
    for side in ("-left", "-right", "-up", "-down"):
        if base.startswith(("stance-loop", "run-to-stance")) and base.endswith(side):
            base = base[:-len(side)]
    base = SIDEKICK_REMAP.get(base, base)
    name = "sidekick-" + base
    return name if name in available else STANCE[1]


def to_rc1(p):
    """Jak's glTF axes -> RC1's (x forward, y left, z up)."""
    p = np.asarray(p, float)
    return np.stack([p[..., 2], p[..., 0], p[..., 1]], -1)


A = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]], float)   # to_rc1 as a matrix: rc1 = A @ jak


# Jak's size against the hips match. Matched at the hips (base) he is 0.34 RC1 world units per Jak 1 meter of his rest
# pose, which is his size in Jak 1's world: every animation of his scales the body by 1.4 in its prejoint joint
# (tools/jakalign.py; the glTF export leaves it out). His moves use 0.57 units a meter (mods/jak/control.py), so
# 0.57 / 0.34 = 1.68 puts body and moves in Jak 1's proportions (the user chose that on 2026-11-15 over smaller moves;
# 1.2 until then, after "jack is scaled too small" on 2026-11-11). build.py --jak-size changes it.
SIZE = 1.68


class Fit:
    def __init__(self, level=1, size=None):
        self.jak = jakdata.model(jakdata.JAK)
        self.dax = jakdata.model(jakdata.DAXTER)
        m = rc1model.model_bytes(level, 0)
        self.rsk = rc1model.Skeleton(m)
        self.rsk.bind /= 1024.0
        self.rsk.offset /= 1024.0
        rest = self.jak.world({})
        self.jw = {name: rest[n] for name, n in zip(self.jak.joint_names, self.jak.joints)}
        # The glTF's rest pose has 'main' scaled by 1.4 (its matrix); the animations have 1.0 there. Animated
        # positions are multiplied by REST_SCALE so poses and the bind skeleton have the same lengths.
        main = self.jak.rest_local(self.jak.joints[self.jak.joint_names.index("main")])
        self.rest_scale = float(np.linalg.norm(main[:3, 0]))
        hips_jak = to_rc1(self.jw["hips"][:3, 3])
        base = self.rsk.bind[1][2] / hips_jak[2]                  # Ratchet units per meter, hips on Ratchet's
        self.size = SIZE if size is None else size
        self.scale = base * self.size
        # Jak's root on the moby's origin, as Jak 1 draws him on his control trans (logic-target.gc: cspace 0 is
        # cspace<-transformq+trans! of control trans; his body hangs off it through the prejoint). Until 2026-11-24 his
        # hips were put over Ratchet's (x, y), which moved his whole body 6.4 cm (Jak 1) back from where Jak 1 has it.
        self.shift = np.zeros(3)
        self.shift[2] = self.rsk.bind[1][2] - base * hips_jak[2]  # his feet where the hips match puts them (0)
        self.parent = self.rsk.parent.copy()                     # Jak's skeleton's parents (HELPERS, DAX_BONES)
        for b, (_joint, par) in HELPERS.items():
            self.parent[b] = par
        for b, par in REPARENT.items():
            self.parent[b] = par
        for b in DAX_BONES:
            self.parent[b] = DAX_PARENT
        assert all(self.parent[b] < b for b in range(1, self.rsk.n))
        self.bind = self._skeleton()
        self._daxter_stance()
        for b, joint in DAX_BONES.items():
            self.bind[b] = self.place(self.dax_t(self.dax_st_pos[joint]))
        names = self.dax.joint_names
        dax_idx = {nd: k for k, nd in enumerate(self.dax.joints)}
        by_joint = {j: b for b, j in DAX_BONES.items()}
        self.dax_part_of = {}
        for k, nd in enumerate(self.dax.joints):                  # each joint: its own bone or its nearest ancestor's
            at = nd
            while at is not None and names[dax_idx[at]] not in by_joint:
                at = self.dax.parent.get(at)
                at = at if at in dax_idx else None
            self.dax_part_of[names[k]] = by_joint[names[dax_idx[at]]] if at is not None else by_joint["main"]
        self.skin = dict(SKIN)                                    # Jak's joint -> the bone its vertices follow
        for b, (joint, _par) in HELPERS.items():
            self.skin[joint] = b
        n = self.rsk.n
        # The new bones are bound in their joint's own rest orientation (the inverse bind's rotation: the game skins
        # with the whole inverse bind matrix, seen 2026-11-24 by turning the head's): Jak 1 stretches joints along their
        # own axes (the hair tip 5.8 x, Daxter's arms 8 x), which RC1's bones (a rotation, then a scale along the bone's
        # axes) then hold exactly. Ratchet's bones keep the identity.
        self.bind_q = np.tile(np.eye(3), (n, 1, 1))
        for b, (joint, _par) in HELPERS.items():
            self.bind_q[b] = A @ _orthonormal(self.jw[joint][:3, :3])
        for b, joint in DAX_BONES.items():
            self.bind_q[b] = A @ self.dax_bind_rot[joint]
        # offsets and the rest turn against the parent's bind frame (what a bone with no data of its own holds)
        self.offset = np.array([self.bind_q[self.parent[b]].T @ (self.bind[b] - self.bind[self.parent[b]]) if b else
                                self.bind[0] * 0 for b in range(n)])
        self.rest_rot = np.array([self.bind_q[self.parent[b]].T @ self.bind_q[b] if b else np.eye(3) for b in range(n)])
        self.trans_scale = np.ones(n)
        for b in range(1, n):
            if b in HELPERS or b in REPARENT:                     # (Ratchet's data never reaches them on Jak)
                continue
            if b in BONE_JOINT:
                old, new = np.linalg.norm(self.rsk.offset[b]), np.linalg.norm(self.offset[b])
                self.trans_scale[b] = new / old if old > 1e-4 else 1.0

    def place(self, p):
        return self.shift + self.scale * to_rc1(p)

    def _target(self, spec, joints):
        if isinstance(spec, tuple):
            a, b, t = spec
            return (1 - t) * joints[a] + t * joints[b]
        return joints[spec]

    def _skeleton(self):
        """Bind positions of Ratchet's bones for Jak (RC1 axes, model units)."""
        joints = {k: self.place(m[:3, 3]) for k, m in self.jw.items()}
        n = self.rsk.n
        bind = np.zeros((n, 3))
        for b in range(1, n):
            if b in BONE_JOINT:
                bind[b] = self._target(BONE_JOINT[b], joints)
            elif b in HELPERS:
                bind[b] = joints[HELPERS[b][0]]
            else:
                bind[b] = bind[self.rsk.parent[b]] + self.rsk.offset[b]
        return bind

    # ---- the mesh -------------------------------------------------------------------------------------------
    def jak_mesh(self):
        m = self.jak.mesh()
        names = self.jak.joint_names
        bones = np.array([self.skin.get(names[j], 1) for j in range(len(names))])
        m["p_rc1"] = self.place(m["p"])
        m["n_rc1"] = to_rc1(m["n"])
        m["bones"], m["weights"] = _weights(bones[m["j"]], m["w"])
        return m

    def _daxter_stance(self):
        """Daxter's seated stance in Jak's stance (Jak 1's world, meters), and dax_t: from there into Jak's bind
        pose, turned about Jak's chest as it turns from the stance to the bind pose."""
        jw = self.jak.world1(self.jak.sample_trs(STANCE[0])[0])
        dw = self.dax.world1(self.dax.sample_trs(STANCE[1])[0])
        seat = jw[self.jak.joints[self.jak.joint_names.index(DAXTER_SEAT)]][:3, 3] * self.rest_scale
        sh = self.jak.joints[self.jak.joint_names.index(DAXTER_JOINT)]
        rot = _orthonormal(self.jw[DAXTER_JOINT][:3, :3]) @ _orthonormal(jw[sh][:3, :3]).T
        chest_st, chest_rest = jw[sh][:3, 3] * self.rest_scale, self.jw[DAXTER_JOINT][:3, 3]
        self.dax_rot = rot
        self.dax_t = lambda x: rot @ (np.asarray(x) - chest_st) + chest_rest
        names = self.dax.joint_names
        self.dax_st_pos = {k: seat + dw[n][:3, 3] for k, n in zip(names, self.dax.joints)}
        self.dax_bind_rot = {k: rot @ _orthonormal(dw[n][:3, :3]) for k, n in zip(names, self.dax.joints)}

    def daxter_mesh(self):
        """Daxter in his seated pose on Jak's shoulder, moved into Jak's bind pose, skinned to DAX_PARTS' bones."""
        jw = self.jak.world1(self.jak.sample_trs(STANCE[0])[0])
        dw = self.dax.world1(self.dax.sample_trs(STANCE[1])[0])
        # Jak 1 (sidekick.gc, cspace<-cspace+quaternion!; logic-target.gc: control unknown-cspace10 parent is
        # LshoulderPad): Daxter's root is the place of Jak's LshoulderPad joint with Jak's facing and no scale;
        # Daxter's own prejoint is 1.0, Jak's 1.4 (tools/jakalign.py: every animation of Jak's has it, the glTF export
        # leaves it out). So in Jak 1's world Jak is his export x 1.4 (his rest pose's size) and Daxter his export x 1.
        main = jw[self.jak.joints[self.jak.joint_names.index(DAXTER_SEAT)]]
        m = self.dax.mesh()
        # Daxter skinned in his stance pose (model space of Jak: sidekick.gc copies Jak's root).
        p = np.zeros_like(m["p"])
        for k in range(4):
            jn = np.array(self.dax.joints)[m["j"][:, k]]
            mats = np.array([dw[i] for i in jn]) @ self.dax.inverse_bind[m["j"][:, k]]
            p += m["w"][:, k:k + 1] * (np.einsum("nij,nj->ni", mats[:, :3, :3], m["p"]) + mats[:, :3, 3])
        nrm = np.zeros_like(m["n"])
        for k in range(4):
            jn = np.array(self.dax.joints)[m["j"][:, k]]
            mats = np.array([dw[i] for i in jn]) @ self.dax.inverse_bind[m["j"][:, k]]
            nrm += m["w"][:, k:k + 1] * np.einsum("nij,nj->ni", mats[:, :3, :3], m["n"])
        p = p + main[:3, 3] * self.rest_scale + np.array(DAXTER_OFFSET)
        # From the chest joint's stance place back to its bind place (Jak's world: his export x rest_scale).
        sh = self.jak.joints[self.jak.joint_names.index(DAXTER_JOINT)]
        r_st = _orthonormal(jw[sh][:3, :3])
        r_rest = _orthonormal(self.jw[DAXTER_JOINT][:3, :3])
        rot = r_rest @ r_st.T
        p = (rot @ (p - jw[sh][:3, 3] * self.rest_scale).T).T + self.jw[DAXTER_JOINT][:3, 3]
        nrm = (rot @ nrm.T).T
        m["p_rc1"] = self.place(p)
        m["n_rc1"] = to_rc1(nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9))
        parts = np.array([self.dax_part_of[n] for n in self.dax.joint_names])
        m["bones"], m["weights"] = _weights(parts[m["j"]], m["w"])
        return m

    # ---- animations -----------------------------------------------------------------------------------------
    def jak_frames(self, name, fps=30.0):
        """Jak's animation as RC1 frames: list of (quaternions (111, 4) x y z w in RC1's stored convention,
        translations {bone: xyz in model units}, scales {bone: xyz}).

        Each mapped bone's world matrix is its Jak joint's as Jak 1 draws it (tools/animcheck.py checks it): the
        joint's world rotation (taken from its rest orientation, which RC1's identity binds stand for), its place, and
        its own scale. Jak 1 (joint.cpp cspace<-parented-transformq-joint!) puts a joint's scale on its own axes only
        and divides its parent's back out; RC1 multiplies a bone's scale into everything below it. So a bone's RC1
        scale is its joint's own over its parent bone's, and its translation is taken back through the parent's
        scale. Jak 1's joints scale in their own rest axes, RC1's bones in the model's: exact for uniform scales (the
        fists), the nearest fit (each axis's stretch measured along the model's axes) for the others."""
        out = []
        names = self.jak.joint_names
        bind_rot = {k: _orthonormal(self.jw[k][:3, :3]) for k in names}   # rest orientations (the 1.4 left out)
        dname = sidekick_name(name, self.dax.animations)
        dframes = self.dax.sample_trs(dname, fps)
        seat_n = self.jak.joints[names.index(DAXTER_SEAT)]
        dnames = self.dax.joint_names
        n = self.rsk.n
        for fi, local in enumerate(self.jak.sample_trs(name, fps)):
            w = self.jak.world1(local)
            jw = {}
            for k, nd in zip(names, self.jak.joints):
                mm = w[nd].copy()
                mm[:3, 3] *= self.rest_scale
                jw[k] = mm
            # Jak's body on his root as Jak 1 draws it: 'main' moves about its rest place in many animations (0.68 m
            # ahead in the wheel flip). Root motion is the align joint's, which the export leaves out and the game's
            # moves take from the disc (assets.root_motion); until 2026-11-24 main's way from its rest place was
            # taken off here as if it were root motion, which put the whole body up to 0.68 m from Jak 1's.
            joints = {k: self.place(m[:3, 3]) for k, m in jw.items()}
            rot, own = {}, {}
            for k in names:
                lin = jw[k][:3, :3]                                   # world rotation x the joint's own scale
                s = np.linalg.norm(lin, axis=0)
                d = _orthonormal(lin) @ bind_rot[k].T                 # change from the rest orientation, Jak axes
                rot[k] = A @ d @ A.T
                q = A @ bind_rot[k]                                   # the joint's rest axes in RC1's
                own[k] = q @ np.diag(s) @ q.T                         # its own stretch, along those axes
            want_rot = np.zeros((n, 3, 3))
            want_scale = np.tile(np.eye(3), (n, 1, 1))              # (a stretch: symmetric, in RC1's axes)
            world_pos = np.zeros((n, 3))
            mapped = np.zeros(n, bool)
            for b in range(n):
                spec = BONE_JOINT.get(b)
                if spec is None and b in HELPERS:
                    spec = HELPERS[b][0]
                if spec is None:
                    continue
                owner = spec if isinstance(spec, str) else spec[0]
                want_rot[b] = rot[owner]
                if isinstance(spec, str):
                    want_scale[b] = own[owner]
                world_pos[b] = self._target(spec, joints)
                mapped[b] = True
            # Daxter: his root on Jak's LshoulderPad with Jak's facing, his own animation (same frame, the last held)
            dw = self.dax.world1(dframes[min(fi, len(dframes) - 1)])
            seat = w[seat_n][:3, 3] * self.rest_scale
            for b, joint in DAX_BONES.items():
                nd = self.dax.joints[dnames.index(joint)]
                world_pos[b] = self.place(seat + dw[nd][:3, 3])
                dl = dw[nd][:3, :3]
                d = _orthonormal(dl) @ self.dax_bind_rot[joint].T
                want_rot[b] = A @ d @ A.T
                q = A @ self.dax_bind_rot[joint]                  # his own scale too (his arms stretch 8 x)
                want_scale[b] = q @ np.diag(np.linalg.norm(dl, axis=0)) @ q.T
                mapped[b] = True
            # RC1's composition, bone by bone: what the game will make of each local transform
            lin = np.zeros((n, 3, 3))
            pos = np.zeros((n, 3))
            quats = np.zeros((n, 4))
            trans, scales = {}, {}
            for b in range(n):
                par = self.parent[b]
                plin = lin[par] if b else np.eye(3)
                ppos = pos[par] if b else np.zeros(3)
                if not mapped[b]:                                     # no entry: its offset, its rest turn
                    quats[b] = _stored_quat(self.rest_rot[b])
                    lin[b] = plin @ self.rest_rot[b]
                    pos[b] = ppos + plin @ self.offset[b] if b else 0
                    continue
                inv = np.linalg.inv(plin)
                local = inv @ want_rot[b] @ want_scale[b] @ self.bind_q[b]
                r, s = _rot_scale_fit(local)
                quats[b] = _stored_quat(r)
                if np.abs(s - 1).max() > 1e-4:
                    scales[b] = s
                else:
                    s = np.ones(3)
                lin[b] = plin @ r @ np.diag(s)
                trans[b] = inv @ (world_pos[b] - ppos)
                pos[b] = world_pos[b]
            out.append((quats, trans, scales))
        return out


def joint_list(m):
    """The model's joint list (+0x1c, seen by me 2026-12-13): {u32 count, entry offsets}, an entry {u16 n, u16 k,
    n bytes: the chain of bones from the root to the joint's bone (the last), k bytes: the bones under it, 0xff}.
    The joint matrices routine (0xf9d18) only flags the chain's bones to be posed, then poses the flagged ones through
    the joint tree's own parents and hands out the last one's matrix: a chain that misses an ancestor of its bone
    reads a matrix no one posed. -> [(entry offset in m, chain bytes)]"""
    at = struct.unpack_from(">I", m, 0x1C)[0]
    out = []
    for k in range(struct.unpack_from(">I", m, at)[0]):
        e = struct.unpack_from(">I", m, at + 4 + 4 * k)[0]
        n = struct.unpack_from(">H", m, e)[0]
        out.append((e, bytes(m[e + 4:e + 4 + n])))
    return out


def joint_chains(parent):
    """The joint list's chains that Jak's parents break, each with its replacement (same length: the last bone's
    ancestors on Jak, root first, the one before the bone repeated; the bone stays last). Checked the same in all of
    RC1's levels. -> [(joint, Ratchet's bytes, Jak's bytes)]"""
    lists = [joint_list(rc1model.model_bytes(lvl, 0)) for lvl in range(19)]
    assert all([c for _e, c in jl] == [c for _e, c in lists[0]] for jl in lists), "the joint lists differ by level"
    out = []
    for j, (_e, chain) in enumerate(lists[0]):
        anc, b = [], chain[-1]
        while b > 0:
            anc.append(b)
            b = int(parent[b])
        anc = [0] + anc[::-1]
        if set(anc) <= set(chain):
            continue
        assert len(anc) <= len(chain), (j, list(chain), anc)
        jak = anc[:-1] + [anc[-2]] * (len(chain) - len(anc)) + [anc[-1]]
        out.append((j, chain, bytes(jak)))
    return out


def _rot_scale_fit(m, steps=40):
    """The rotation r and the scales s (along r's axes, as RC1's bones scale) with r @ diag(s) nearest m (least
    squares): exact when m is one (uniform or axis-aligned scales); for a stretch along another axis (Jak 1's hair
    tip, 5.8 x along its own axis) the best RC1 can hold. Alternates the best r for s (orthogonal Procrustes) and the
    best s for r."""
    r = _orthonormal(m)
    s = np.diag(r.T @ m)
    if np.abs(m - r @ np.diag(s)).max() < 1e-6:
        return r, s
    for _ in range(steps):
        u, _sv, vt = np.linalg.svd(m @ np.diag(s))
        d = np.eye(3)
        d[2, 2] = np.sign(np.linalg.det(u @ vt))
        r = u @ d @ vt
        s = np.diag(r.T @ m)
    return r, s


def _orthonormal(m):
    u, _, vt = np.linalg.svd(m)
    r = u @ vt
    if np.linalg.det(r) < 0:
        u[:, -1] *= -1
        r = u @ vt
    return r


def _quat_from_matrix(r):
    t = np.trace(r)
    if t > 0:
        s = np.sqrt(t + 1) * 2
        w, x, y, z = 0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = np.sqrt(1 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
        w, x, y, z = (r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s
    elif r[1, 1] > r[2, 2]:
        s = np.sqrt(1 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
        w, x, y, z = (r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s
    else:
        s = np.sqrt(1 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
        w, x, y, z = (r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s
    q = np.array([x, y, z, w])
    return q / np.linalg.norm(q)


def _stored_quat(local_r):
    """RC1 stores the conjugate: rc1model.pose uses quat_matrix(q).T (seen on Ratchet's animations)."""
    q = _quat_from_matrix(local_r)
    q[:3] = -q[:3]
    if q[3] < 0:
        q = -q
    return q


def _weights(bones, weights):
    """Per vertex: 4 (bone, weight) with duplicate bones merged, weights 0..255 adding up to 255."""
    n = len(bones)
    ob = np.zeros((n, 4), int)
    ow = np.zeros((n, 4), int)
    for i in range(n):
        acc = {}
        for b, w in zip(bones[i], weights[i]):
            if w > 0:
                acc[int(b)] = acc.get(int(b), 0) + float(w)
        items = sorted(acc.items(), key=lambda kv: -kv[1])[:4] or [(1, 1.0)]
        total = sum(w for _, w in items)
        ws = [int(round(255 * w / total)) for _, w in items]
        ws[0] += 255 - sum(ws)
        for k, (b, _) in enumerate(items):
            ob[i, k], ow[i, k] = b, ws[k]
        for k in range(len(items), 4):
            ob[i, k] = items[0][0]
    return ob, ow


# ---- RC1 animation bytes ------------------------------------------------------------------------------------
def encode_animation(frames, rate, sound=0xFF, header_floats=(0.0, 0.0, 4096.0, 6000.0), n=111, table=0,
                     frame_rates=None, triggers=()):
    """frames: [(quats (n,4) stored convention, {bone: xyz model units})] -> RC1 animation bytes with frame
    offsets relative to the animation's start (made absolute when installed: rc2data.level_animation's way).
    Each frame's +4 is its start time in 1/8 game frames (0, 8/rate, ...: seen on Ratchet's, NOTES); the game's
    playback finds keyframes by it (with all zero it stood on the first).
    rate: the header's (+0x18; 0 = each keyframe's own), frame_rates: each keyframe's (default rate).
    triggers: [(sound, keyframe x 16)] (+0x12 their count), behind the frame pointers as Ratchet's have them.
    table: the frame pointer table is made at least this long, the last keyframe repeated behind the real ones
    and the triggers (+0x10 still counts the real ones): the game reads keyframes it was asked for unchecked."""
    frame_rates = list(frame_rates) if frame_rates is not None else [rate] * len(frames)
    body = []
    stamp = 0                                         # frame +4: when the keyframe starts, in 1/8 game frames
    for frame, r in zip(frames, frame_rates):
        quats, trans = frame[0], frame[1]
        scales = frame[2] if len(frame) > 2 else {}
        q = np.clip(np.round(quats * 32767), -32767, 32767).astype(int)
        rot = struct.pack(f">{4 * n}h", *q.flatten())
        # Ratchet's layout: the scale list (kind 0x80, 4096 = 1) right behind the quaternions, then the translations
        scale_entries = b"".join(struct.pack(">hhhH", *[int(np.clip(round(v * 4096), -32768, 32767)) for v in s],
                                             b << 8 | 0x80) for b, s in sorted(scales.items()))
        entries = b"".join(struct.pack(">hhhH", *[int(np.clip(round(v * 1024), -32768, 32767)) for v in t], b << 8)
                           for b, t in sorted(trans.items()))
        data = rot + scale_entries + entries + bytes(8)
        size = 0x10 + len(data)
        size += -size % 16
        head = struct.pack(">fHHHHHH", r, min(stamp, 0xFFFF), size // 16 - 1, len(rot), len(scales),
                           len(rot) + len(scale_entries), len(trans))
        stamp += int(round(8 / r)) if r else 0     # (a one-keyframe animation has rate 0)
        body.append((head + data).ljust(size, b"\0"))
    count = len(body)
    header = struct.pack(">4f", *header_floats) + bytes([count, sound, len(triggers), 0]) + struct.pack(">If", 0, rate)
    table_at = len(header)
    pad = max(0, table - count - len(triggers))
    entries = count + len(triggers) + pad
    first = table_at + 4 * entries
    first += -first % 16
    offsets, at = [], first
    for f in body:
        offsets.append(at)
        at += len(f)
    words = offsets + [((s & 0xFFFF) << 16) | (k & 0xFFFF) for s, k in triggers] + [offsets[-1]] * pad
    out = bytearray(header + struct.pack(f">{entries}I", *words))
    out = out.ljust(first, b"\0")
    for f in body:
        out += f
    return bytes(out)


def frame_pointers(anim):
    """Which words of an animation's table are frame pointers (relocated at install): not its triggers."""
    count, trig = anim[0x10], anim[0x12]
    first = struct.unpack_from(">I", anim, 0x1C)[0]
    entries = (first - 0x1C) // 4
    return [i for i in range(entries) if i < count or i >= count + trig]


def posed(gltf, mesh, frame):
    """A rigid copy of the mesh in one frame of an animation (gltf.sample's {node: local}; {} the rest pose):
    positions and normals skinned with their weights, in the glTF's axes."""
    world = gltf.world(frame)
    inv = np.array(gltf.accessor(gltf.j["skins"][0]["inverseBindMatrices"])).reshape(-1, 4, 4).transpose(0, 2, 1)
    mats = np.array([world[j] @ inv[k] for k, j in enumerate(gltf.joints)])
    ph = np.c_[mesh["p"], np.ones(len(mesh["p"]))]
    p, n = np.zeros_like(mesh["p"]), np.zeros_like(mesh["n"])
    for k in range(mesh["j"].shape[1]):
        w = mesh["w"][:, k:k + 1]
        mk = mats[mesh["j"][:, k]]
        p += w * np.einsum("nij,nj->ni", mk, ph)[:, :3]
        n += w * np.einsum("nij,nj->ni", mk[:, :3, :3], mesh["n"])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    return p, n


# ---- eyes ---------------------------------------------------------------------------------------------------
# Jak 1 paints the eyes at runtime (engine/gfx/foreground/eye.gc, render-eyes): the merc meshes' eye materials
# (programmer_eye_left/right) are a 4x4 grey stand-in in the export, the slot render-eyes draws a 32x32 eye into each
# frame. Each eye: the iris texture's corner texel as the white, the iris texture as a square of side 32 x iris-scale,
# the pupil texture over it (alpha blended) at 32 x pupil-scale, both centred at (16 + 32 x, 16 + 32 y), then the
# upper lid texture opaque from 32 x (lid - 1) to 32 x (lid - 1 + lid-scale) (lid < 0 is open: 1 + lid when not
# blinking). The textures are the merc-eye-ctrl's three shaders (merc-h.gc: iris, pupil, lid), read from the art
# groups (raw_obj/eichar-ag.go, sidekick-ag.go; tpage-62, 463, 1532; seen by me 2026-11-15).
# The values per eye are each animation's eye-anim-data (merc-eye-anim-frame: x, y, lid as int8 / 128, the scales
# as bytes / 64). Jak's: (-15, 6, -115, 57, 28, 64) on the left eye and x +15 on the right in 93 of his 95
# animations' frames (the stance's too). Daxter's: (-25, 26, -128, 24, 0, 64) left, x +25 right, in 78 of his 80
# animations (sidekick-ag.asm: art-joint-anim's first word, offset 4, is eye-anim-data; the #f after the name and
# length is `extra`, not the eye data, as first read on 2026-11-15): a small iris low in a white eye, no pupil.
EYE_IRIS, EYE_PUPIL = "eichar/bam-iris-16x16", "common/autoeye-pupil"
EYES = {   # glb file -> (lid texture, {material prefix: (x, y, lid, iris, pupil, lid scale)})
    "eichar-lod0.glb": ("common/autoeye-lid",
                        {"programmer_eye_left": (-15 / 128, 6 / 128, -115 / 128, 57 / 64, 28 / 64, 1.0),
                         "programmer_eye_right": (15 / 128, 6 / 128, -115 / 128, 57 / 64, 28 / 64, 1.0)}),
    "sidekick-lod0.glb": ("sidekick-lod0/sk-eye-lid",
                          {"programmer_eye_left": (-25 / 128, 26 / 128, -1.0, 24 / 64, 0.0, 1.0),
                           "programmer_eye_right": (25 / 128, 26 / 128, -1.0, 24 / 64, 0.0, 1.0)}),
}
EYE_SIDE = 64          # the baked eye's side (Jak 1's 32 at 2x: sharper up close)
# The shine (2026-12-13): both characters' eye materials are "-envmap" ones, bam-eyelight (common 46) at full strength
# (the export's envmap-strength texture: 255): a sphere map, black but for a white glint just right of and below its
# centre and a dim one up left, added over the eye, lid and all. RC1 has no environment pass: it is baked in as Jak 1
# shows it to a camera in front of the eye, the eye's normals spreading over EYE_SHINE_SPREAD of the map's radius.
EYE_SHINE, EYE_SHINE_SPREAD = "common/bam-eyelight", 0.6
# The blink (eye.gc, update-eyes): a random 60..240 frames, then 10 frames of the blink table (counting down:
# 0, 0.1, 0.333, 1, 1, 1, 1, 0.9, 0.667, 0), the lid at open + (1 - open) x blink. BLINKS are the table's values
# but 0, each baked as a texture of its own (mods/jak swaps the eye groups' texture entries, jak_blink).
BLINK_TABLE = (0.0, 0.667, 0.9, 1.0, 1.0, 1.0, 1.0, 0.333, 0.1, 0.0)
BLINKS = (0.1, 0.333, 0.667, 0.9, 1.0)


def _sample(tex, u, v):
    """Bilinear, clamped (render-eyes sets clamp): tex (h, w, c) float, u v in 0..1 (texel edges) -> (..., c)."""
    h, w = tex.shape[:2]
    x, y = np.clip(u * w - 0.5, 0, w - 1), np.clip(v * h - 0.5, 0, h - 1)
    x0, y0 = np.minimum(x.astype(int), w - 2), np.minimum(y.astype(int), h - 2)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    return (tex[y0, x0] * (1 - fx) * (1 - fy) + tex[y0, x0 + 1] * fx * (1 - fy) +
            tex[y0 + 1, x0] * (1 - fx) * fy + tex[y0 + 1, x0 + 1] * fx * fy)


def eye_texture(params, lid_name, side=EYE_SIDE, ss=4, blink=0.0, shine=True):
    """One eye as render-eyes paints it (blink: how far the blink has the lid down, 0..1), with the envmap's shine
    over it -> (side, side, 4) uint8 (alpha 128, as the export's textures)."""
    x, y, lid, iris_s, pupil_s, lid_s = params
    if lid < 0:
        lid = 1 + lid                                           # open
        lid += (1 - lid) * blink
    iris, pupil, lidt = (jakdata.texture(n).astype(float) for n in (EYE_IRIS, EYE_PUPIL, lid_name))
    n = side * ss
    py, px = (np.mgrid[0:n, 0:n] + 0.5) * (32.0 / n)          # pixel centres in Jak 1's 32 x 32 eye
    out = np.empty((n, n, 3))
    out[:] = iris[0, 0, :3]
    cx, cy = 16 + 32 * x, 16 + 32 * y
    for tex, scale, blend in ((iris, iris_s, False), (pupil, pupil_s, True)):
        if scale <= 0:
            continue                                            # an empty sprite: the GS draws nothing
        half = 16 * scale
        u, v = (px - (cx - half)) / (2 * half), (py - (cy - half)) / (2 * half)
        inside = ((u >= 0) & (u < 1) & (v >= 0) & (v < 1))[..., None]
        c = _sample(tex, u, v)
        a = np.clip(c[..., 3:4] / 128.0, 0, 1) if blend else 1.0
        out = np.where(inside, c[..., :3] * a + out * (1 - a), out)
    top, height = 32 * (lid - 1), 32 * lid_s
    v = (py - top) / height
    inside = ((v >= 0) & (v < 1))[..., None]
    out = np.where(inside, _sample(lidt, px / 32.0, v)[..., :3], out)
    if shine:
        env = jakdata.texture(EYE_SHINE).astype(float)
        k = EYE_SHINE_SPREAD / 2
        out = out + _sample(env, 0.5 + k * (px / 16.0 - 1), 0.5 + k * (py / 16.0 - 1))[..., :3]
    out = out.reshape(side, ss, side, ss, 3).mean((1, 3))
    return np.concatenate([np.clip(out, 0, 255), np.full((side, side, 1), 128.0)], -1).astype(np.uint8)


def _eye(gltf, material, blink=0.0):
    import os
    lid, eyes = EYES.get(os.path.basename(gltf.path), (None, {}))
    name = gltf.j["materials"][material].get("name") or ""
    for prefix, params in eyes.items():
        if name.startswith(prefix):
            return eye_texture(params, lid, blink=blink)
    return None


# ---- colours ------------------------------------------------------------------------------------------------
def bake(gltf, mesh, clusters=6, blinks=False):
    """Jak 1's colours are vertex colours times greyscale detail textures; RC1's vertices have no colour. Each
    primitive's faces are grouped by colour (k-means on the face's mean vertex colour, at most `clusters`), and
    each group gets its own texture: texture x colour x 2 (the materials' baseColorFactor). -> list of
    (face indices into mesh['f'], RGBA uint8 texture, name); with blinks a fourth item: the eyes' textures at
    BLINKS (the same colour), None for the other groups."""
    colours = _vertex_colours(gltf)
    out = []
    for pi, mat in enumerate(mesh["material"]):
        faces = np.where(mesh["prim"] == pi)[0]
        if not len(faces):
            continue
        tex = _eye(gltf, mat) if mat is not None else None
        lids = [_eye(gltf, mat, b) for b in BLINKS] if (blinks and tex is not None) else None
        if tex is None:
            tex = gltf.texture(mat)
        if tex is None:
            tex = np.full((8, 8, 4), 255, np.uint8)
        name = gltf.texture_name(mat) or f"prim{pi}"
        fc = colours[mesh["f"][faces]].mean(1)[:, :3]
        labels, centres = _kmeans(fc, clusters)
        for c, centre in enumerate(centres):
            sel = faces[labels == c]
            if not len(sel):
                continue
            def tint(t):
                rgb = np.clip(t[..., :3].astype(float) * centre * 2.0, 0, 255)
                return np.concatenate([rgb, t[..., 3:4].astype(float)], -1).astype(np.uint8)
            if blinks:
                out.append((sel, tint(tex), f"{name}#{c}", [tint(t) for t in lids] if lids else None))
            else:
                out.append((sel, tint(tex), f"{name}#{c}"))
    return out


def _vertex_colours(gltf):
    """COLOR_0 per merged mesh vertex, in Gltf.mesh's order."""
    cols = []
    for p in gltf.j["meshes"][0]["primitives"]:
        idx = gltf.accessor(p["indices"]).astype(int)
        used = np.unique(idx)
        cols.append(np.asarray(gltf.accessor(p["attributes"]["COLOR_0"]), float)[used])
    return np.concatenate(cols)


def _kmeans(x, k, iters=20):
    uniq = np.unique(np.round(x, 3), axis=0)
    if len(uniq) <= k:
        centres = uniq
    else:
        rng = np.random.default_rng(1)
        centres = uniq[rng.choice(len(uniq), k, replace=False)]
        for _ in range(iters):
            lab = np.argmin(((x[:, None] - centres[None]) ** 2).sum(-1), 1)
            centres = np.array([x[lab == c].mean(0) if (lab == c).any() else centres[c] for c in range(k)])
    lab = np.argmin(((x[:, None] - centres[None]) ** 2).sum(-1), 1)
    return lab, centres
