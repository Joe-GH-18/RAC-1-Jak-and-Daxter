"""Jak's data for the game, built at build time from the player's own Jak 1 image and RC1 data (tools/jakfit.py).

blob(vaddr) -> (bytes, {name: offset}) laid out for the address it is loaded at:
    ENTRIES   texture entries (0x24 each; +0 the pixels' offset in PIXELS, made relative to the graphics memory at
              install), one per group
    GROUPS    the mesh's groups {entry index, first index, index count, flags} (the entry index becomes the entry's
              address at install), Jak's, Daxter's, then a last group of three vertices of its own (Ratchet's mesh
              has one such: +0x1c counts the vertices of all groups but the last)
    VERTS     0x28 a vertex: position, normal (f32 x 3), uv (f32 x 2), 4 weights, 4 bones (u8)
    INDICES   u16, all groups
    PIXELS    DXT5, 0x80 aligned
    SKEL      Jak's joint tree (111 x 0x10) then bind matrices (111 x 0x40), laid out as Ratchet's model has them
    TSCALE    111 floats: the factor for translations of Ratchet's animations per bone, and 111 its inverse
    ANIMS     Jak's animations (RC1 format, frame pointers absolute), ANIM_TABLE their addresses in slot order
    SWAP_GROUPS, SWAP_VERTS, SWAP_INDICES  the meshes of Jak 1's pickups for RC1's (SWAPS): groups as GROUPS
              (their textures among ENTRIES), indices per source model, one vertex set per class; SWAP_TABLE says
              which belong to a class
"""
import functools
import os
import struct
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (ROOT, os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)
import jakdata  # noqa: E402
import jakfit  # noqa: E402
import ppu  # noqa: E402
import rc1model  # noqa: E402

VERTEX = 0x28
GROUP_FLAGS = 0x05000000            # Ratchet's groups' flags
# One of RC1's own DXT5 entries (Ratchet's texture, wrapping: +8 0x00010101) made one level.
ENTRY = bytearray(bytes.fromhex("00000000 00018829 00010101 80000000 0000aae4 02063e80 00800080 00100000 00ff0000"))

# Jak's animations, in slot order from FIRST_SLOT (Ratchet's table is empty from 134: NOTES).
FIRST_SLOT = 148     # Ratchet's table: 134 of his own, then the level's scene animations (the model's count +0xc
                     # grows at runtime: 135 on Kerwan, the ship exit at 134). Room up to slot 166 on levels 0, 2, 4, 7,
                     # 8, 9, 12, 14, 15, 17, 18 (the mesh header right behind: model +0x2e4), 168 on the others; 150
                     # (2026-11-11) put the last two pointers over level 0's mesh header (the crash on Veldin, NOTES)
LAST_SLOT = 166
ANIMATIONS = [   # (slot key, the glTF animations played one after the other, keyframes per second, rate)
    ("spin", ["eichar-attack-from-stance"], 30, 0.5),                                   # spin kick
    ("eichar-attack-from-jump", ["eichar-attack-from-jump"], 60, 1.0),   # air spin kick
    ("eichar-attack-from-stance-end", ["eichar-attack-from-stance-end"], 30, 0.5),       # the spin kick's end
    ("eichar-duck-roll", ["eichar-duck-roll"], 30, 0.5),                                   # roll
    ("eichar-duck-roll-end", ["eichar-duck-roll-end"], 30, 0.5),
    ("eichar-wheel-flip", ["eichar-wheel-flip"], 30, 0.5),                                 # roll jump
    ("eichar-wheel-flip-land", ["eichar-wheel-flip-land"], 30, 0.5),
    ("punch", ["eichar-attack-punch"], 30, 0.5),                                        # punch
    ("eichar-attack-uppercut", ["eichar-attack-uppercut"], 30, 0.5),                       # uppercut
    ("eichar-flop-down", ["eichar-flop-down"], 30, 0.5),                                   # dive
    ("eichar-flop-down-loop", ["eichar-flop-down-loop"] * 15, 30, 0.5),                 # dive (falling)
    ("eichar-flop-down-land", ["eichar-flop-down-land"], 30, 0.5),
    ("eichar-attack-punch-end", ["eichar-attack-punch-end"], 30, 0.5),                     # the punch's end
    ("eichar-duck-high-jump", ["eichar-duck-high-jump"], 30, 0.5),                         # crouch jump
    ("eichar-jump-loop", ["eichar-jump-loop"] * 6, 30, 0.5),                            # after a flip or high jump
    ("eichar-attack-from-jump-loop", ["eichar-attack-from-jump-loop"], 60, 1.0),     # the air spin kick's spin
    ("eichar-attack-from-jump-end", ["eichar-attack-from-jump-end"], 60, 1.0),
    # target-double-jump samples both channels at the same artist frame (5 on entry).
    ("double", ["eichar-jump"], 60, 1.0),
    ("double-forward", ["eichar-jump-forward"], 60, 1.0),
]
SLOT = {key: FIRST_SLOT + i for i, (key, *_rest) in enumerate(ANIMATIONS)}

# Jak's animations in Ratchet's own slots while he is on (jak_base swaps the slots' pointers), so the game's states
# play Jak's idle, walk, run, jumps, falls and crouch (Jak 1's, OpenGOAL target.gc). Ratchet's slots (seen in game,
# 2026-11-11): 0 idle, 1/2 its fidgets, 3 walk, 4 run, 7 the jump (rise kf 0-7, fall 8-12 (looped on a long fall),
# landing 13-28), 11/19 falling, 12 a landing, 13 crouch, 22 the double jump; 20 the skid stays his.
# The others by the game's set_state (0xb72b0: state -> slot, read from its code 2026-12-13, seen by me): 0x18 32 the
# ledge grab, 0x19 33 hanging, 0x1a 36 / 0x1b 37 shimmying right / left, 0x22 42 climbing up, 0x37 (and 0x6e) 58
# treading water, 0x33 59 / 0x36 101 swimming; 0x3d 69 the death by damage (with no health left (hero +0x22a8) it lets
# only 0x3d, 0x6a, 0x77, 0x7b..0x82 and a few others through). Ratchet's ladder is not among them (Jak 1 has none).
#   ("natural", [glTF animations], rate a frame): at its own speed (30 keyframes a second = rate 0.5)
#   ("mirror", [(first kf, last kf, glTF animation, from s, to s[, options])][, options]): Ratchet's keyframe count,
#   rates and sound triggers kept (the game's keyframe requests and sounds go by them). Each segment plays Jak's
#   animation on Jak 1's clock (2026-12-13): keyframe k shows Jak's pose at `from` + the time Ratchet's keyframes take
#   to reach k, held at `to` (looped for Jak's -loop animations). Options:
#     "clock": "stretch" (segment): all of from..to spread over the segment, its keyframes' rates changed so it lasts
#       to - from (for the loops: hanging, swimming, where the game waits on no keyframe)
#     "anchor": "hands" / "head" (segment): Jak's body moved so his hands are where Ratchet's are (the ledge), or his
#       neck as high above the root as Ratchet's head in treading water (the water's surface); "track" (True) does it
#       keyframe by keyframe, else by the segment's mean. A segment without an anchor eases the last one out.
# The run: Jak 1's run-cycle-dist 6.25 m at Ratchet's 0.57 units a meter and 5.7 units/s is 0.625 s a cycle: the
# 1 s animation at 0.8 a frame.
STRETCH, HANDS, HEAD = {"clock": "stretch"}, {"anchor": "hands"}, {"anchor": "head"}
BASE = [
    (0, ("natural", ["eichar-stance-loop"], 0.5)),
    (1, ("natural", ["eichar-stance-loop"], 0.5)),
    (2, ("natural", ["eichar-stance-loop"], 0.5)),
    (3, ("natural", ["eichar-walk"], 0.5)),
    (4, ("natural", ["eichar-run"], 0.8)),
    (11, ("natural", ["eichar-jump-loop"], 0.5)),
    (19, ("natural", ["eichar-jump-loop"], 0.5)),
    (13, ("natural", ["eichar-duck-stance"], 0.5)),
    (7, ("mirror", [(0, 7, "eichar-jump", 0.0, 0.62), (8, 12, "eichar-jump-loop", 0.0, 0.40),
                    (13, 28, "eichar-jump-land", 0.0, 1.0)])),
    (22, ("mirror", [(0, 19, "eichar-jump", 0.08, 0.66), (20, 31, "eichar-jump-loop", 0.0, 0.44)])),
    (12, ("mirror", [(0, 14, "eichar-jump-land", 0.0, 1.0)])),
    # the running jump (state 9; RC1's traces: 8, sometimes 9): in the air at 0.25 to keyframe 8, the landing at 0.5
    (8, ("mirror", [(0, 5, "eichar-jump", 0.0, 0.62), (6, 8, "eichar-jump-loop", 0.0, 0.40),
                    (9, 15, "eichar-jump-land", 0.0, 1.0)])),
    (9, ("mirror", [(0, 5, "eichar-jump", 0.0, 0.62), (6, 8, "eichar-jump-loop", 0.0, 0.40),
                    (9, 15, "eichar-jump-land", 0.0, 1.0)])),
    (10, ("mirror", [(0, 0, "eichar-jump-loop", 0.0, 0.0)])),       # falling (state 6), one keyframe
    # coming to a stop (5, 6 after the skid and some landings; 20 the skid itself, which Jak's controller turns
    # back into the walk): Jak 1's run-to-stance
    (5, ("mirror", [(0, 12, "eichar-run-to-stance", 0.0, 0.8)])),
    (6, ("mirror", [(0, 12, "eichar-run-to-stance", 0.0, 0.8)])),
    (20, ("mirror", [(0, 13, "eichar-run-to-stance", 0.0, 0.8)])),
    # hurt (state 0x16, entered on damage in RC1's traces): Jak 1's hit-from-front (target-hit)
    (16, ("mirror", [(0, 17, "eichar-hit-from-front", 0.0, 0.57)])),
    # ledges (Jak 1's target-edge-grab: falling-to-edge-grab, edge-grab-stance0, the swings for RC1's shimmy, the
    # climb as edge-grab-to-jump, then his jump and landing)
    (32, ("mirror", [(0, 6, "eichar-falling-to-edge-grab", 0.0, 1.15, HANDS)])),
    (33, ("mirror", [(0, 9, "eichar-edge-grab-stance0", 0.0, 0.67, {**HANDS, **STRETCH})])),
    (36, ("mirror", [(0, 7, "eichar-edge-grab-swing-right", 0.1, 1.15, {**HANDS, **STRETCH})])),
    (37, ("mirror", [(0, 7, "eichar-edge-grab-swing-left", 0.1, 1.15, {**HANDS, **STRETCH})])),
    (42, ("mirror", [(0, 12, "eichar-edge-grab-to-jump", 0.0, 0.33, {"anchor": "hands", "track": True, "clock": "spread"}),
                     (13, 20, "eichar-jump-loop", 0.0, 0.5), (21, 30, "eichar-jump-land", 0.0, 1.0)])),
    # water (Jak 1's target-swim-stance / -walk; RC1 keeps the root at the surface)
    (58, ("mirror", [(0, 14, "eichar-swim-stance", 0.0, 1.5, {**HEAD, **STRETCH})])),
    (59, ("mirror", [(0, 14, "eichar-swim-walk", 0.0, 1.0, {**HEAD, **STRETCH})])),
    (101, ("mirror", [(0, 14, "eichar-swim-walk", 0.0, 1.0, {**HEAD, **STRETCH})])),
    # the death (state 0x3d, 1.67 s): the end of Jak 1's deatha (target-death), standing, then his collapse
    (69, ("mirror", [(0, 24, "eichar-deatha", 3.08 - 1.67, 3.08)])),
]
SWIM_HEAD_SLOT = 58     # the water's surface: Ratchet's head height above his root while he treads water
# An animation's +0x11 is the sound its moby loops while it plays (the game's 0xefba0 plays the model's sound of that
# index; 0xff none: all of Ratchet's), +0x12 the count of sound triggers behind the frame pointers (none here). The game
# loops every animation; whether a move is over is the moby's +0x70 flags' business (NOTES).
NO_SOUND = 0xFF
# Each animation's frame pointer table has 256 entries (the last keyframe repeated): any keyframe byte the game's code
# sets lands on one of Jak's keyframes, never on a null pointer (NOTES, the crash of 2026-11-11).
FRAME_TABLE = 256
TEX_SIDE_SMALL, TEX_SIDE_BIG = 32, 64

# Pickups drawn as Jak 1's while Jak is on (SPEC 2.4): bolts (classes 0xd, 0xe, 0xf, 0x10: value 1, 5, 20, 50;
# created by 0x242738, which scales each moby by its model's +0x24 times BOLT_FACTORS' entry for the class) as
# Precursor orbs, gold bolts (0x46e, scaled by their model's +0x24 alone) as power cells. Their models' mesh headers
# point at the Jak 1 model's mesh (orbs.py). Each is the size Jak 1's is next to Jak (one orb size for all values,
# as in Jak 1): one vertex set per class undoes the class's own scale.
BOLT_FACTORS = 0x242708     # four floats in the game's executable, the bolt classes' order
SWAPS = ((0xD, "orb", BOLT_FACTORS), (0xE, "orb", BOLT_FACTORS + 4), (0xF, "orb", BOLT_FACTORS + 8),
         (0x10, "orb", BOLT_FACTORS + 0xC), (0x46E, "cell", None))   # (class, source, its scale factor's address)
# (the Jak 1 model, a factor on its texture, the pose: (animation, frame) or None for the rest pose). Jak 1 draws
# both with an environment-map shine on top (their materials' specular textures); RC1 has no such pass and lights
# them darker: the orb brick red instead of Jak 1's coral, the cell brown (seen in game, 2026-11-11). Brighter
# instead. The power cell's rest pose has its four orbiting pieces on top of the core: its idle's first frame has
# them around it (the glow is RC1's gold bolt's own).
SOURCES = {"orb": (jakdata.ORB, 1.5, None), "cell": (jakdata.CELL, 1.6, ("fuel-cell-idle", 0))}
SWAP_ENTRY = 0x18           # SWAP_TABLE: class, groups' offset in SWAP_GROUPS, their count, vertex set's offset in
                            # SWAP_VERTS, indices' offset in SWAP_INDICES, vertex count (u32 each)


def _align(n, a=0x80):
    return n + (-n % a)


def dxt5(rgb):
    """(h, w, 3) uint8, sides multiples of 4 -> DXT5 blocks (opaque), RSX order (rows of 4x4 blocks)."""
    h, w, _ = rgb.shape
    out = bytearray()
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            px = rgb[by:by + 4, bx:bx + 4].reshape(16, 3).astype(int)
            out += bytes((255, 255)) + bytes(6)
            hi, lo = px.max(0), px.min(0)

            def pack(c):
                return (c[0] * 31 // 255) << 11 | (c[1] * 63 // 255) << 5 | (c[2] * 31 // 255)
            c0, c1 = pack(hi), pack(lo)
            if c0 == c1:
                out += struct.pack("<HHI", c0, c1, 0)
                continue
            if c0 < c1:
                c0, c1 = c1, c0
                hi, lo = lo, hi

            def unpack(c):
                return np.array([((c >> 11) & 31) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31])
            e0, e1 = unpack(c0), unpack(c1)
            ends = np.array([e0, e1, (2 * e0 + e1) // 3, (e0 + 2 * e1) // 3])
            idx = np.argmin(((px[:, None, :] - ends[None]) ** 2).sum(-1), 1)
            bits = 0
            for i, k in enumerate(idx):
                bits |= int(k) << (2 * i)
            out += struct.pack("<HHI", c0, c1, bits)
    return bytes(out)


def _texture(img):
    from PIL import Image
    h, w = img.shape[:2]
    side = TEX_SIDE_BIG if max(h, w) > 32 else TEX_SIDE_SMALL
    im = Image.fromarray(img[..., :3]).resize((side, side), Image.BILINEAR)
    return side, dxt5(np.asarray(im))


SIZE = None                        # Jak's size (jakfit.SIZE unless build.py --jak-size says otherwise)

# Jak 1's root motion (tools/jakalign.py: the 'align' joint the glTF export leaves out). Jak 1's roll, punch, wheel flip
# and uppercut take their speeds from it each frame (target.gc: compute-alignment!, align!, set-forward-vel of
# align delta trans z), the wheel flip scaled to the bank's distance and height (wheel-flip-dist 17.3 / art-dist 12.5,
# wheel-flip-height 3.52 / art-height 3.2969), the uppercut's rise x 0.95. A frame of Jak 1 (60 a second) advances
# the animation by its speed (art-joint-anim +20) times the rate the state asks; the align joint's place between
# keyframes is linear. Moves use Jak's units, 0.57 RC1 units a meter (control.py M).
M = 0.57


def _align_path(name):
    import jakalign
    g = jakalign.group()
    t = np.array([m[3, :3] for m in g.matrices(name, 0)])      # x his left, y up, z forward (meters)
    return t, g.speed(name)


def _align_deltas(name, start=0.0, end=None, rate=1.0):
    """The align joint's change a frame of Jak 1, from keyframe `start` to `end` played at `rate` x its speed:
    an array (frames, 3) in meters (x left, y up, z forward)."""
    t, speed = _align_path(name)
    end = len(t) - 1 if end is None else end
    step = speed * rate

    def at(f):
        f = min(max(f, 0.0), len(t) - 1)
        k = min(int(f), len(t) - 2)
        return t[k] + (t[k + 1] - t[k]) * (f - k)
    out, f = [], start
    while f < end - 1e-6:
        g = min(f + step, end)
        out.append(at(g) - at(f))
        f = g
    return np.array(out)


def boot_scale():
    """The gadget boots (RC1's feet slot: class 0xc3 Grindboots, 0xad Magneboots) are made for Ratchet's feet: on
    Jak they are scaled by his foot's length (ankle to toes) against Ratchet's."""
    f = fit()
    # (Jak's toes by their joint: bones 97 and 103 carry his foot straps since 2026-12-13)
    ratios = [np.linalg.norm(f.place(f.jw[toes][:3, 3]) - f.bind[a]) / np.linalg.norm(f.rsk.bind[b] - f.rsk.bind[a])
              for a, b, toes in ((94, 97, "Rtoes"), (100, 103, "Ltoes"))]
    return float(np.mean(ratios))


@functools.lru_cache(None)
def root_motion():
    """Per frame curves (RC1 units a frame) for moves.py, from the player's disc."""
    roll = _align_deltas("eichar-duck-roll")[:, 2]
    punch = _align_deltas("eichar-attack-punch")[:, 2]
    flip = _align_deltas("eichar-wheel-flip")
    up = _align_deltas("eichar-attack-uppercut", (7.0 - 1.0) / 2.0454545, (43.0 - 1.0) / 2.0454545, 0.9)
    # the air spin kick's turn: target-attack-air plays attack-from-jump at rate 1 with align! adjust-quat, so Jak's
    # body turns by the align joint's own turn tick by tick (about 2.8 turns in its 0.23 s; the body joints hardly
    # turn in the data): radians a tick, from tick 0 (its first, no turn yet)
    t, speed = _align_path("eichar-attack-from-jump")
    g = __import__("jakalign").group()
    yaw = np.unwrap([np.arctan2(m[2, 0], m[0, 0]) for m in g.matrices("eichar-attack-from-jump", 0)])
    ticks = int(np.ceil((len(yaw) - 1) / speed))
    at = np.interp(np.minimum(np.arange(ticks + 1) * speed, len(yaw) - 1), np.arange(len(yaw)), yaw)
    airspin_yaw = [0.0] + list(np.diff(at))
    # the flop's landing (target-hit-ground-anim: flop-down-land at rate 1, align! adjust-y-vel, y x 1): the align joint
    # lifts him off his hands about 3.5 m and back down, the spring; target-post then adds a tick of gravity (60 m/s^2,
    # 1/60 m a frame) to that speed before moving, so he rises 3.2 m and is down a few frames before its end. Units a
    # frame for hero +0xe8 from the first frame it rises (0 before: on the ground)
    land = _align_deltas("eichar-flop-down-land")[:, 1]
    lift = next(k for k, d in enumerate(land) if d > 1e-3)
    flop_land = [0.0 if k < lift else (d - 1.0 / 60) * M for k, d in enumerate(land)]
    return {
        "AIRSPIN_YAW": airspin_yaw,
        # the roll: wheel-speed-min (11.5 m/s) on its first frame (the aligner is off then), then the align joint
        "ROLL_CURVE": [11.5 * M / 60] + [d * M for d in roll],
        "PUNCH_CURVE": [d * M for d in punch],
        "FLIP_XZ": [d * M * 17.3 / 12.5 for d in flip[:, 2]],
        "FLIP_VZ": [d * M * 3.52 / 3.2969 for d in flip[:, 1]],
        "UPPERCUT_VZ": [d * M * 0.95 for d in up[:, 1]],
        "FLOP_LAND_VZ": flop_land,
    }


@functools.lru_cache(None)
def fit():
    return jakfit.Fit(size=SIZE)


@functools.lru_cache(None)
def parts():
    """Everything but the addresses: (vertices, groups, indices, textures, skeleton, tscale, anims)."""
    f = fit()
    jm, dm = f.jak_mesh(), f.daxter_mesh()
    verts, groups, indices, textures = bytearray(), [], [], []
    eyes = []                       # (group, owner 0 Jak / 1 Daxter, texture of each blink step: open, BLINKS...)

    def add_mesh(m, baked, base, owner):
        nonlocal verts
        for k in range(len(m["p_rc1"])):
            p, n, uv = m["p_rc1"][k], m["n_rc1"][k], m["uv"][k]
            verts += struct.pack(">8f", *p, *n, *uv) + bytes(int(x) for x in m["weights"][k]) + \
                bytes(int(x) for x in m["bones"][k])
        for faces, img, name, lids in baked:
            tri = m["f"][faces] + base
            first = len(indices)
            indices.extend(int(x) for x in tri.flatten())
            side, pix = _texture(img)
            if lids:
                eyes.append((len(groups), owner, [len(textures)] + list(range(len(textures) + 1, len(textures) + 1 + len(lids)))))
            groups.append([len(textures), first, len(tri) * 3])
            textures.append((side, pix, name))
            for j, lid in enumerate(lids or ()):     # (shown a frame or two each: at half the side, a quarter the memory)
                half = lid.reshape(lid.shape[0] // 2, 2, lid.shape[1] // 2, 2, -1).astype(float).mean((1, 3))
                textures.append(_texture(half.astype(np.uint8)) + (f"{name}@blink{j}",))
    add_mesh(jm, jakfit.bake(f.jak, jm, blinks=True), 0, 0)
    add_mesh(dm, jakfit.bake(f.dax, dm, blinks=True), len(jm["p_rc1"]), 1)
    main_verts = len(verts) // VERTEX
    # the last group: one triangle of its own three vertices (Ratchet's mesh keeps its last group's vertices
    # behind the others and counts the rest at +0x1c; this keeps that shape)
    hips = f.bind[1]
    for d in ((0, 0, 0), (0.001, 0, 0), (0, 0.001, 0)):
        verts += struct.pack(">8f", *(hips + d), 0, 0, 1, 0, 0) + bytes((255, 0, 0, 0)) + bytes((1, 1, 1, 1))
    groups.append([groups[0][0], len(indices), 3])
    indices.extend((main_verts, main_verts + 1, main_verts + 2))
    total_verts = len(verts) // VERTEX
    assert total_verts < 0x8000

    # skeleton: Ratchet's tables as the level loader leaves them in memory (NOTES: mesh units, the file's / 1024;
    # bind matrices identity with minus the bone's place in the last row and 1 at [3][3]), with Jak's offsets and
    # places. jak_apply copies bones 1.. only (bone 0 stays the level's).
    m = rc1model.model_bytes(1, 0)
    n = m[8]
    inv_off, tree_off = struct.unpack_from(">II", m, 0x14)
    tree = bytearray(m[tree_off:tree_off + 0x10 * n])
    inv = bytearray(0x40 * n)
    for b in range(n):
        struct.pack_into(">3f", tree, 0x10 * b, *(f.offset[b] if b else np.array(struct.unpack_from(">3f", tree, 0)) / 1024.0))
        if b:                       # Jak's parents (jakfit.HELPERS, DAX_BONES: 0x70000000 | parent * 0x40, as Ratchet's)
            word = struct.unpack_from(">I", tree, 0x10 * b + 0xC)[0]
            assert word >> 24 == 0x70, hex(word)
            struct.pack_into(">I", tree, 0x10 * b + 0xC, (word & 0xFF000000) | (int(f.parent[b]) * 0x40))
        mat = np.eye(4)
        if b:                       # rows as the game reads them (v . M): rotation Q (jakfit Fit.bind_q), then -bind . Q
            mat[:3, :3] = f.bind_q[b]
            mat[3, :3] = -(f.bind[b] @ f.bind_q[b])
        struct.pack_into(">16f", inv, 0x40 * b, *mat.flatten())
    skeleton = bytes(tree + inv)
    tscale = struct.pack(f">{n}f", *f.trans_scale) + struct.pack(f">{n}f", *(1.0 / f.trans_scale))

    anims = []
    for _key, names, fps, rate in ANIMATIONS:
        frames = [frame for name in names for frame in f.jak_frames(name, fps)]
        anims.append(jakfit.encode_animation(frames, rate, NO_SOUND, table=FRAME_TABLE))
    def count(key):
        return anims[SLOT[key] - FIRST_SLOT][0x10]
    assert count("double") == count("double-forward") > 5
    assert count("eichar-attack-from-jump") == len(root_motion()["AIRSPIN_YAW"])
    assert count("eichar-attack-from-jump-loop") > 1
    swap = swap_meshes(f, textures)
    base = [base_animation(f, slot, spec) for slot, spec in BASE]
    return {"verts": bytes(verts), "groups": groups, "indices": indices, "textures": textures, "swap": swap, "base": base,
            "eyes": eyes,
            "skeleton": skeleton, "tscale": tscale, "anims": anims, "main_verts": main_verts,
            "total_verts": total_verts, "orig_tree": bytes(m[tree_off:tree_off + 0x10 * n]),
            "orig_inv": bytes(m[inv_off:inv_off + 0x40 * n])}


def ratchet_slot(slot):
    """Ratchet's animation of a slot from the first level that has it (level 1 first; the keyframe counts, rates and
    sound triggers are the same in every level that has the slot)."""
    for lvl in [1] + [x for x in range(19) if x != 1]:
        a = rc1model.animation_bytes(lvl, slot)
        if a:
            return lvl, a
    raise KeyError(slot)


def _keyframe_rates(ratchet):
    """Each keyframe's rate (keyframes a game frame): the header's +0x18, or each frame's own where that is 0."""
    count, head = ratchet[0x10], struct.unpack_from(">f", ratchet, 0x18)[0]
    own = [struct.unpack_from(">f", ratchet, struct.unpack_from(">I", ratchet, 0x1C + 4 * k)[0])[0] for k in range(count)]
    return own, [head or r for r in own]


@functools.lru_cache(None)
def _ratchet_points(slot):
    """Ratchet's own hands (mean of both) and head (bone 8) above his root, a row per keyframe (model units)."""
    f = fit()
    lvl, a = ratchet_slot(slot)
    rs = type("S", (), {"n": f.rsk.n, "parent": f.rsk.parent, "offset": f.rsk.offset})
    out = []
    for fr in rc1model.decode(a):
        fr = dict(fr)
        fr["trans"] = {b: t / 1024.0 for b, t in fr["trans"].items()}
        w = rc1model.pose(rs, fr, transpose=True)
        out.append(((w[56][:3, 3] + w[76][:3, 3]) / 2, w[8][:3, 3]))
    return out


@functools.lru_cache(None)
def _jak_points(name):
    """Jak's hands (mean) and neck (neckB) per 60th of a second of a Jak 1 animation, in the same units."""
    f = fit()
    nm = f.jak.joint_names
    out = []
    for loc in f.jak.sample_trs(name, 60):
        w = f.jak.world1(loc)
        g = lambda j: f.place(w[f.jak.joints[nm.index(j)]][:3, 3] * f.rest_scale)
        out.append(((g("sk_rhand") + g("sk_lhand")) / 2, g("neckB")))
    return out


BASE_PLAN = {}    # slot -> per keyframe (Jak 1 animation, its time in s, the body's shift): what base_animation made


def base_animation(f, slot, spec):
    """One of BASE's: Jak's animation for Ratchet's slot (RC1 animation bytes, offsets relative)."""
    kind = spec[0]
    if kind == "natural":
        _k, names, rate = spec
        frames = [frame for name in names for frame in f.jak_frames(name, 30)]
        return jakfit.encode_animation(frames, rate, NO_SOUND, table=FRAME_TABLE)
    segments = spec[1]
    _lvl, ratchet = ratchet_slot(slot)
    count = ratchet[0x10]
    head_rate = struct.unpack_from(">f", ratchet, 0x18)[0]
    own_rates, rates = _keyframe_rates(ratchet)
    triggers = [struct.unpack_from(">hh", ratchet, 0x1C + 4 * count + 4 * j) for j in range(ratchet[0x12])]
    rpoints = _ratchet_points(slot)
    swim_head = float(np.mean([h[2] for _hands, h in _ratchet_points(SWIM_HEAD_SLOT)]))
    frames, shifts, plan = [None] * count, [None] * count, [None] * count
    stretched = False
    last_shift = np.zeros(3)
    for seg in segments:
        first, last, name, t0, t1 = seg[:5]
        opts = seg[5] if len(seg) > 5 else {}
        sampled = f.jak_frames(name, 60)
        end = min(t1, (len(sampled) - 1) / 60)
        # the segment's own time: when Ratchet's keyframes reach each of its keyframes
        at = np.concatenate([[0.0], np.cumsum([1 / (60 * r) for r in rates[first:last]])])
        clock = opts.get("clock", "own")
        if clock == "stretch" and last > first:
            # Jak's from..to over the keyframes, the rates so the segment lasts that long
            n = last - first + 1                           # (n keyframes, the last one leading back to the first)
            scale = at[-1] / (n - 1) * n / max(1e-6, end - t0)
            for k in range(first, last + 1):
                rates[k] *= scale
                own_rates[k] = rates[k]
            stretched = True
            times = t0 + (end - t0) * np.arange(last - first + 1) / (last - first + 1)
        elif clock == "spread" and last > first:
            times = t0 + (end - t0) * at / at[-1]
        else:
            times = t0 + at
            if name.endswith("-loop") and end > t0:
                times = t0 + np.mod(times - t0, end - t0)
            times = np.minimum(times, end)
        jp = _jak_points(name)
        seg_shift = []
        for i, k in enumerate(range(first, last + 1)):
            fi = min(len(sampled) - 1, int(round(times[i] * 60)))
            frames[k] = sampled[fi]
            plan[k] = (name, fi / 60)
            anchor = opts.get("anchor")
            if anchor == "hands":
                d = rpoints[k][0] - jp[min(fi, len(jp) - 1)][0]
                d[1] = 0.0
            elif anchor == "head":
                d = np.array([0.0, 0.0, swim_head - jp[min(fi, len(jp) - 1)][1][2]])
            else:
                d = None
            seg_shift.append(d)
        if seg_shift and seg_shift[0] is not None:
            if not opts.get("track"):
                mean = np.mean(seg_shift, axis=0)
                seg_shift = [mean] * len(seg_shift)
            last_shift = seg_shift[-1]
        else:                                                   # no anchor: the last one eased out
            n = len(seg_shift)
            seg_shift = [last_shift * (1 - (i + 1) / n) for i in range(n)]
            last_shift = np.zeros(3)
        for i, k in enumerate(range(first, last + 1)):
            shifts[k] = seg_shift[i]
    assert all(fr is not None for fr in frames), slot
    BASE_PLAN[slot] = [(nm, t, np.asarray(d, float)) for (nm, t), d in zip(plan, shifts)]
    out = []
    for (quats, trans, scales), d in zip(frames, shifts):
        if np.any(d):                                           # bone 0 sits at the root unturned: move the hips
            trans = dict(trans)
            trans[1] = trans[1] + d
        out.append((quats, trans, scales))
    if stretched and head_rate:
        assert len(set(np.round(rates, 6))) == 1, (slot, "a stretched slot with a header rate needs one rate")
        head_rate = rates[0]
    return jakfit.encode_animation(out, head_rate, NO_SOUND,
                                   header_floats=struct.unpack_from(">4f", ratchet, 0), table=FRAME_TABLE,
                                   frame_rates=own_rates, triggers=triggers)


def swap_meshes(f, textures):
    """The pickups' groups (texture entries appended to textures), indices and vertex sets, and SWAP_TABLE's rows."""
    # Jak's scale: f.scale mesh units per meter on Ratchet's model, whose +0x24 makes them world units
    world_per_m = f.scale * struct.unpack_from(">f", rc1model.model_bytes(1, 0), 0x24)[0]
    elf = ppu.Elf()
    groups, indices, sets, rows, made = [], [], bytearray(), [], {}
    for cls, source, factor in SWAPS:
        if source not in made:
            path, bright, pose = SOURCES[source]
            g = jakdata.model(path)
            m = g.mesh()
            if pose:
                m["p"], m["n"] = jakfit.posed(g, m, g.sample(pose[0])[pose[1]])
            p = jakfit.to_rc1(m["p"])
            # centred, as RC1's pickups are (a posed one on its median vertex: the core, not the pieces about it)
            p = p - (np.median(p, 0) if pose else (p.min(0) + p.max(0)) / 2)
            first_group, first_index = len(groups), len(indices)
            for faces, img, name in jakfit.bake(g, m):
                img = img.copy()
                img[..., :3] = np.clip(img[..., :3].astype(float) * bright, 0, 255).astype(np.uint8)
                side, pix = _texture(img)
                groups.append([len(textures), len(indices) - first_index, len(faces) * 3])
                indices.extend(int(x) for x in m["f"][faces].flatten())
                textures.append((side, pix, f"{source}:{name}"))
            made[source] = (p, jakfit.to_rc1(m["n"]), m["uv"], first_group, len(groups) - first_group, first_index)
        p, n, uv, first_group, group_count, first_index = made[source]
        model_scale = struct.unpack_from(">f", rc1model.model_bytes(1, cls), 0x24)[0]
        units = world_per_m / (model_scale * (elf.f32(factor) if factor else 1.0))   # its mesh units per meter
        rows.append((cls, 0x10 * first_group, group_count, len(sets), 2 * first_index, len(p)))
        for i in range(len(p)):
            sets += struct.pack(">8f", *(p[i] * units), *n[i], *uv[i]) + bytes((255, 0, 0, 0)) + bytes(4)
    return {"verts": bytes(sets), "groups": groups, "indices": indices, "rows": rows}


def eye_rows():
    """EYE_ROWS for jak_blink: {u16 group, u8 owner (0 Jak, 1 Daxter), u8 steps, u16 texture per step (open, then
    jakfit.BLINKS)}, and BLINK_STEPS: the step for each count of jakfit.BLINK_TABLE (0 = open)."""
    rows = b"".join(struct.pack(f">HBB{1 + len(jakfit.BLINKS)}H", g, owner, len(tex), *tex) for g, owner, tex in parts()["eyes"])
    steps = bytes(0 if v == 0 else 1 + jakfit.BLINKS.index(v) for v in jakfit.BLINK_TABLE)
    return rows or bytes(16), steps + bytes(-len(steps) % 4)


def blob(vaddr):
    p = parts()
    out = bytearray()
    at = {}

    def put(name, data, align=0x80):
        nonlocal out
        out += bytes(-len(out) % align)
        at[name] = len(out)
        out += data

    pixels = bytearray()
    entries = bytearray()
    for side, pix, _name in p["textures"]:
        pixels += bytes(-len(pixels) % 0x80)
        e = bytearray(ENTRY)
        struct.pack_into(">I", e, 0, len(pixels))
        struct.pack_into(">HH", e, 0x18, side, side)
        entries += e
        pixels += pix
    groups = b"".join(struct.pack(">IIII", g[0], g[1], g[2], GROUP_FLAGS) for g in p["groups"])
    put("ENTRIES", bytes(entries))
    put("GROUPS", groups)
    put("VERTS", p["verts"])
    put("INDICES", struct.pack(f">{len(p['indices'])}H", *p["indices"]))
    put("PIXELS", bytes(pixels))
    put("SKEL", p["skeleton"])
    put("TSCALE", p["tscale"])
    table = []
    anim_data = bytearray()
    base = None
    seen = {}                       # identical animations (the idle in slots 0..2) are put in once
    for a in p["anims"] + p["base"]:
        if a in seen:
            table.append(seen[a])
            continue
        out += bytes(-len(out) % 0x10)
        start = len(out)
        if base is None:
            base = start
        a_orig = a
        a = bytearray(a)
        for i in jakfit.frame_pointers(a):
            o = struct.unpack_from(">I", a, 0x1C + 4 * i)[0]
            struct.pack_into(">I", a, 0x1C + 4 * i, vaddr + start + o)
        out += a
        table.append(vaddr + start)
        seen[bytes(a_orig)] = vaddr + start
    at["ANIMS"] = base
    base_addrs = table[len(p["anims"]):]
    table = table[:len(p["anims"])]
    put("ANIM_TABLE", struct.pack(f">{len(table)}I", *table), 0x10)
    put("BASE_TABLE", b"".join(struct.pack(">II", slot, addr) for (slot, _), addr in zip(BASE, base_addrs)), 0x10)
    swap = p["swap"]
    swap_groups = b"".join(struct.pack(">IIII", g[0], g[1], g[2], GROUP_FLAGS) for g in swap["groups"])
    put("SWAP_GROUPS", swap_groups)
    put("SWAP_VERTS", swap["verts"])
    put("SWAP_INDICES", struct.pack(f">{len(swap['indices'])}H", *swap["indices"]))
    put("SWAP_TABLE", b"".join(struct.pack(">6I", *row) for row in swap["rows"]), 0x10)
    sizes = dict(ENTRIES_SIZE=len(entries), GROUPS_SIZE=len(groups), VERTS_SIZE=len(p["verts"]),
                 INDICES_SIZE=2 * len(p["indices"]), PIXELS_SIZE=len(pixels), GROUP_COUNT=len(p["groups"]),
                 TEXTURE_COUNT=len(p["textures"]), VCOUNT=p["total_verts"], VMAIN=p["main_verts"],
                 ANIM_COUNT=len(table), SWAP_GROUPS_SIZE=len(swap_groups), SWAP_GROUP_COUNT=len(swap["groups"]),
                 SWAP_VERTS_SIZE=len(swap["verts"]), SWAP_INDICES_SIZE=2 * len(swap["indices"]),
                 SWAP_COUNT=len(swap["rows"]), BASE_COUNT=len(BASE), EYE_COUNT=len(p["eyes"]))
    return bytes(out), at, sizes
