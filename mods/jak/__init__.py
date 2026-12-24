"""Jak & Daxter: Jak, with Daxter on his shoulder, in place of Ratchet in Ratchet & Clank 1 HD (SPEC.md).

Jak's mesh, textures, skeleton and animations come from the player's own Jak 1 disc image (jakdata.py, the OpenGOAL
extractor copied into this folder) and are fitted onto Ratchet's 111-bone skeleton at build time
(tools/jakfit.py, mods/jak/assets.py). In the game (this module):

  * At each level load, right after the loader fixes up Ratchet's model (LOADER_FIXUP_HOOK), jak_level keeps the
    level's mesh header and puts Jak's animations into the empty slots of Ratchet's animation table
    (assets.FIRST_SLOT on). The first time, jak_install takes memory from the top of the main heap and the graphics
    heap and puts Jak's vertices, indices, groups, texture entries and pixels there (the armor mod's way), and keeps
    a copy of Ratchet's skeleton tables.
  * jak_apply switches: Ratchet's mesh header points at Jak's buffers and groups, the skeleton tables (model +0x18
    joint tree, +0x14 bind matrices) get Jak's offsets and places, and every translation in Ratchet's animations
    (frames' translation lists) is scaled per bone (assets TSCALE) so they keep their meaning on Jak's lengths.
    Off puts Ratchet's header and tables back and scales the translations back.
  * The choice: L1 + R1 held and Select pressed (Select is kept from the game then, so the map doesn't open);
    it is kept in the save (JAK_SAVE: a byte of the Hoverboard's unused ammunition int) and read at each level.
  * Test input as the RC1 repo's armor mod has it (STATE +0x3c0 held, +0x3c4 presses; tools/armorpad.py).
"""
import functools
import struct

from ..game import *  # noqa: F401,F403
from . import assets
from .moves import *  # noqa: F401,F403
from . import moves
from .orbs import *  # noqa: F401,F403
from . import orbs
from .eco import *  # noqa: F401,F403
from . import eco
from . import control
from . import probe
from . import sounds
from .sounds import BANK_LOAD_FROM_MEM  # noqa: F401 (a call of sounds.SOUND_CODE)
from .probe import INTERPOLATE, JOINT_EFFECTS, MANIPULATORS, MATRICES  # noqa: F401 (the probe's calls)

NAME = "jak"
TITLE = "Jak & Daxter"
ABOUT = ("Jak, with Daxter on his shoulder, in place of Ratchet: his look, his proportions and his moves "
         "(needs your Jak and Daxter: The Precursor Legacy PS2 disc image).")

LOADER_FIXUP_HOOK = 0xDF6C4        # bl MODEL_FIXUP in the level's model loader 0xdf408 (r3 model, r6 class)
MODEL_FIXUP = 0xDBC38              # (r3 model, r4 = 0, r5, r6 class)
COPY = 0x50027C                    # (r3 dst, r4 src, r5 size)
MAIN_HEAP, GRAPHICS_HEAP = 0x90D7C8, 0x90D7EC   # bump allocators: +8 and +0xc the end
GCM_PTR = 0x8FA564                 # -> +0x4a8 the graphics I/O base, +0x4ac the graphics memory base
PAD_READ = 0x11E2D4
PAD_READ_SITES = (0x12284, 0x1313C, 0xE14A0, 0xE14BC, 0xE14F8, 0xE1528)

RATCHET_VERTS, RATCHET_GROUPS = 4465, 5
BONES = 111
TREE_SIZE, INV_SIZE = 0x10 * BONES, 0x40 * BONES
TREE_REST, INV_REST = TREE_SIZE - 0x10, INV_SIZE - 0x40
FIRST_SLOT = assets.FIRST_SLOT

# State block (mods/game.py STATE): the armor mod's test input words, then the Jak mod's own.
J_TEST_HELD, J_TEST_PRESS_N = 0x3C0, 0x3C4
J_ON, J_APPLIED, J_SCALED, J_COMBO, J_RSKEL, J_INIT = 0x400, 0x401, 0x402, 0x403, 0x404, 0x405
J_BASE_ON = 0x406                  # Jak's animations are in Ratchet's slots (assets.BASE)
J_DAXQ_N = 0x8D0                   # (the state block ends at +0x8e0: mods/game.py STATE_END)
J_BASE_SAVED = 0x800               # those slots' own pointers meanwhile (a word each)
assert J_BASE_SAVED + 4 * len(assets.BASE) <= J_DAXQ_N
J_BLINK = 0x870                    # frames to the next blink, Jak's and Daxter's (a word each; jak_blink)
assert J_BASE_SAVED + 4 * len(assets.BASE) <= J_BLINK and J_BLINK + 8 <= moves.J_JUMP_T
assert moves.J_JUMP_FRAME + 4 <= moves.J_AIR_POSE and moves.J_AIR_POSE + 16 <= moves.J_SPIN_VZ
J_BASE, J_GFX, J_MODEL, J_MESH = 0x408, 0x40C, 0x410, 0x414
J_RMESH = 0x420                    # Ratchet's mesh header of this level (0x20 bytes)
J_HIDDEN, HIDDEN_MAX = 0x440, 8    # the mobys hidden on Jak: {moby, class u16, draw distance u16}
# Ratchet's gear hidden on Jak: the attached slots (hero +0x1090, 0x50 each, two mobys at +0/+4): 0 the hand (only
# the wrench, class 0x47: weapons stay), 1 the feet (the gadget boots: shown, sized to Jak's feet), 2 the head (O2 Mask, helmet), 3 the back
# (backpack Clank and the pack), shown while a pack move runs (PACK_STATES; SPEC 2.2).
SLOTS = 0x1090
WRENCH_CLASS = 0x47
PACK_STATES = (0x08, 0x0A, 0x0D, 0x0F, 0x10)   # glide, Heli high jump, crouch jumps, Thruster long jump (NOTES)
DRAW_DISTANCE, HIDE_BIT = 0x32, 0x1
JAK_SAVE = 0x96C0AC + 0x7B         # last byte of the Hoverboard's ammunition int (item 0x1e; never used)
COMBO_HOLD, COMBO_KEY = 0x0C, 0x100   # L1 + R1 held, Select pressed
COMBO_HOLD2 = 0x03                 # or L2 + R2 held (the user tried those, 2026-11-15)
# Daxter's bones (tools/jakfit.py DAX_PARTS, 41..46): while Jak is on, Ratchet's own animations give them no turn
# (Daxter sits in his seated bind pose); their turns are kept meanwhile in B_DAXQ: {frame, 6 quaternions} 0x40 each
# (the most frames a level's animations have is 2558, level 0)
DAX_FIRST, DAX_COUNT = min(assets.jakfit.DAX_PARTS), len(assets.jakfit.DAX_PARTS)
assert sorted(assets.jakfit.DAX_PARTS) == list(range(DAX_FIRST, DAX_FIRST + DAX_COUNT)) and DAX_COUNT == 6
DAXQ_MAX, DAXQ_ENTRY = 3072, 0x40


def options(ap):
    ap.add_argument("--jak-on", action="store_true", help="for testing: Jak on at the first level load of a boot")
    ap.add_argument("--jak-probe", action="store_true",
                    help="for testing: the animation probe (mods/jak/probe.py, tools/animprobe.py); never for a release")
    ap.add_argument("--jak-size", type=float, default=None,
                    help="Jak's size against the hips match (default: tools/jakfit.py SIZE, 1.2)")


def _configure(args):
    if getattr(args, "jak_size", None) is not None and assets.SIZE != args.jak_size:
        assert not assets.fit.cache_info().currsize, "--jak-size after the fit was made"
        assets.SIZE = args.jak_size


def _align(n, a):
    return n + (-n % a)


@functools.lru_cache(None)
def _layout(vaddr):
    data, at, sizes = assets.blob(vaddr)
    b = {}
    b["B_GROUPS"] = _align(sizes["ENTRIES_SIZE"], 0x100)
    b["B_VB"] = _align(b["B_GROUPS"] + sizes["GROUPS_SIZE"], 0x100)
    b["B_IB"] = _align(b["B_VB"] + sizes["VERTS_SIZE"], 0x100)
    b["B_RSKEL"] = _align(b["B_IB"] + sizes["INDICES_SIZE"], 0x100)
    b["B_SWAP_GROUPS"] = _align(b["B_RSKEL"] + TREE_SIZE + INV_SIZE, 0x100)
    b["B_SWAP_VB"] = _align(b["B_SWAP_GROUPS"] + sizes["SWAP_GROUPS_SIZE"], 0x100)
    b["B_SWAP_IB"] = _align(b["B_SWAP_VB"] + sizes["SWAP_VERTS_SIZE"], 0x100)
    b["B_DAXQ"] = _align(b["B_SWAP_IB"] + sizes["SWAP_INDICES_SIZE"], 0x100)
    end = b["B_DAXQ"] + DAXQ_MAX * DAXQ_ENTRY
    fields = {}
    for name, off in at.items():
        fields.update(pair(name, vaddr + off))
    fields.update(pair("SKEL_INV", vaddr + at["SKEL"] + TREE_SIZE))
    fields.update(pair("TSCALE_INV", vaddr + at["TSCALE"] + 4 * BONES))
    for name, value in {**b, **sizes}.items():
        fields[name] = value
        fields[name + "_HI"], fields[name + "_LO"] = value >> 16, value & 0xFFFF
    fields["MAIN_RESERVE_HI"] = _align(end, 0x10000) >> 16
    fields["GFX_RESERVE_HI"] = _align(sizes["PIXELS_SIZE"], 0x10000) >> 16
    fields["ANIM_SLOTS"] = 0x48 + 4 * FIRST_SLOT
    fields["ANIM_BYTES"] = 4 * sizes["ANIM_COUNT"]
    assert FIRST_SLOT + sizes["ANIM_COUNT"] - 1 <= assets.LAST_SLOT and sizes["VCOUNT"] < 0x8000 and sizes["GROUP_COUNT"] < 0x8000
    return data, fields


def data(args):
    _configure(args)
    out = [("rw2", "jak", lambda vaddr: _layout(vaddr)[0]),
           ("rw2", "jaksnd", lambda vaddr: sounds.blob(assets.jakdata.sbk()))]   # Jak's sounds (sounds.py)
    if getattr(args, "jak_probe", False):
        out.append(("rw2", "jakprobe", lambda vaddr: probe.block()))
    return out


def hooks(args):
    _configure(args)
    return [*(Hook(site, f"jak_jg_{k}", JOINT_MATRICES) for k, (site, _lr) in enumerate(JOINT_SITES)),
            *(Hook(site, "jak_step", HERO_STEP) for site in HERO_STEP_SITES),
            *(Hook(site, "jak_eco_crate", CRATE_CONTENTS) for site in CRATE_SITES),
            Hook(METER_HOOK, "jak_meter", METER_HOOK_WORD),
            Hook(LOADER_FIXUP_HOOK, "jak_fixup", MODEL_FIXUP),
            *(Hook(site, "jak_spin_rows", moves.SPIN_ROWS) for site in moves.SPIN_ROWS_SITES),
            Hook(UPDATE_HOOK, "jak_update", HERO_UPDATE),
            Hook(sounds.ANIM_SOUND_SITE, "jak_anim_sound", PLAY_MODEL_SOUND),
            *(Hook(site, "jak_frame", HERO_MAIN, chain=True) for site in FRAME_HOOKS),
            *(Hook(site, "jak_pad", PAD_READ) for site in PAD_READ_SITES),
            *(Hook(site, "jak_overlay_kf", OVERLAY_KEYFRAME) for site in OVERLAY_SITES),
            *(Hook(site, "jak_manip", MANIPULATORS) for site in MANIP_SITES),
            *(Hook(site, "jak_interp", INTERPOLATE) for site in INTERP_SITES),
            *(Hook(site, "jak_effects", JOINT_EFFECTS) for site in EFFECT_SITES)]


def pool(args):
    _configure(args)
    kept = bytes(MANIP_KEPT) + b"\xff"
    return dict(ONE=1.0, BOOT_SCALE=assets.boot_scale(), DEFAULT_ON=bytes([1 if args.jak_on else 0, 0, 0, 0]),
                MANIP_BONES=kept + bytes(-len(kept) % 4), JOINT_CHAINS=_joint_chains(),
                EFFECT_BONES=bytes(EFFECT_KEPT) + b"\xff" + bytes(-(len(EFFECT_KEPT) + 1) % 4),
                REST_TURNS=_rest_turns(), EYE_ROWS=assets.eye_rows()[0], BLINK_STEPS=assets.eye_rows()[1],
                **moves.moves_pool(assets.root_motion()), **eco.ECO_POOL, **control.CONTROL_POOL,
                **sounds.pool())


def fields(args, addr):
    out = dict(_layout(addr["jak"])[1])
    out.update(sounds.fields(addr["jaksnd"]))
    if "jakprobe" in addr:
        out.update(pair("PROBE", addr["jakprobe"]))
    return out


def _durations():
    jak = assets.fit().jak
    return {name: jak.duration(name) for name in ("eichar-duck-high-jump",)}


def parts(args):
    pack = "\n".join(f"    cmpwi 5, {state:#x}\n    beq jfr_pack" for state in PACK_STATES)
    stubs = "".join(f"\njak_jg_{k}:\n    li 11, {k}\n    ld 12, {lr:#x}(1)\n    b jak_joint_guard\n"
                    for k, (_site, lr) in enumerate(JOINT_SITES))
    probing = getattr(args, "jak_probe", False)
    frame = FRAME_CODE.replace("    #PACK_STATES", pack).replace("    #PROBE\n", "    bl jak_probe\n" if probing else "")
    return [PAD_CODE, LEVEL_CODE.replace("    #INSTALL_ORB", orbs.INSTALL_ORB_CODE), APPLY_CODE, orbs.ORB_CODE, frame, moves.moves_code(assets.SLOT, assets.root_motion(), _durations()),
            stubs + JOINT_GUARD_CODE, STEP_CODE, OVERLAY_CODE, MANIP_CODE, INTERP_CODE, eco.ECO_CODE, control.control_code(), sounds.SOUND_CODE,
            *([probe.code(moves.J_MOVE, moves.J_T, moves.J_RAW_HELD, control.J_VX, control.J_VY, control.J_VZ)] if probing else [])]


# A weapon in hand puts an overlay on the hero's arms (0xf0b38, called from the equipment update 0x8ec40 and four
# other places): its record (+0x14 the hero's model, +0x18 the weapon's 20-bone arm model, +0x20/+0x21 keyframes,
# +0x22/+0x23 animations) copies the hero moby's animation (Ratchet's slots 0..22) and keyframes, and 0xf0994 reads
# that keyframe of the same-numbered animation of the arm model. Its animations have Ratchet's keyframe counts; Jak's
# in Ratchet's slots (assets.BASE "natural") have their own: idle with the Bomb Glove in hand asked for keyframe 10
# of its 10 and read a null frame pointer (access violation reading 0xa at 0xf0a08, 2026-11-24, seen by me).
# jak_overlay_kf takes the keyframe into the arm animation's own count (scaled by the hero's animation's, so the arm
# keeps his cycle) at both calls of 0xf0994; with Ratchet on the counts agree and nothing changes.
OVERLAY_KEYFRAME = 0xF0994
OVERLAY_SITES = (0xF0CDC, 0xF0D38)
OVERLAY_CODE = """
jak_overlay_kf:                     # (r3 overlay record, r4 animation, r5 keyframe, r6 out) -> 0xf0994
    lwz 7, 0x18(3)                  # the arm model
    cmpwi 7, 0
    beq jok_go
    lbz 11, 0xc(7)                  # (an animation it has)
    cmplw 4, 11
    bge jok_go
    slwi 8, 4, 2
    add 7, 7, 8
    lwz 7, 0x48(7)
    cmpwi 7, 0
    beq jok_go
    lbz 9, 0x10(7)                  # its keyframes
    cmpwi 9, 0
    beq jok_go
    lwz 7, 0x14(3)                  # the hero's animation in the same slot
    cmpwi 7, 0
    beq jok_clamp
    lbz 11, 0xc(7)
    cmplw 4, 11
    bge jok_clamp
    add 7, 7, 8
    lwz 7, 0x48(7)
    cmpwi 7, 0
    beq jok_clamp
    lbz 10, 0x10(7)
    cmpwi 10, 0
    beq jok_clamp
    cmpw 10, 9
    beq jok_clamp
    mullw 5, 5, 9                   # keyframe x its count / the hero's
    divwu 5, 5, 10
jok_clamp:
    cmplw 5, 9
    blt jok_go
    addi 5, 9, -1
jok_go:
    b {OVERLAY_KEYFRAME}
"""


# Ratchet's joint manipulators (the hero moby's +0x64 list, put on the local pose by 0xf3618 wherever a moby is
# posed: 8 calls) turn his spine (bone 2, ~12 degrees), his neck (7, ~23 degrees and a 0.92 scale), a face bone (18)
# and his tail (104..110) about all the time: his idle looking about. Jak 1 has nothing of the kind (its only one is a
# look-at on the neck near targets). On Jak they bent his body away from Jak 1's poses and swung Daxter, whose bones
# (41..46) hang under the neck, over Jak's head (tools/animcheck.py with the probe's game poses: up to 3.6 m in the
# punch; seen on screen since 2026-11-15, build/boots_zoom.png). jak_manip keeps those bones' local pose as the
# animation made it: saved before 0xf3618, put back after. Nothing in the list is written or unlinked (NOTES: a
# manipulator's fields rewritten live froze the game once); other manipulators the game links (other bones) still act.
MANIP_SITES = (0xF58B0, 0xF593C, 0xF59CC, 0xF75F8, 0xF9CE4, 0xF9E90, 0xFA138, 0xFAA34)
MANIP_KEPT = (2, 7, 18, *range(41, 47), *range(104, 111))
MANIP_CODE = """
jak_manip:                          # (r3 manipulator list, r4 local pose) -> 0xf3618
    lis 5, {STATE_HA}
    addi 5, 5, {STATE_LO}
    lbz 6, {J_APPLIED}(5)
    cmpwi 6, 0
    beq jmn_plain
    lis 7, {HERO_HA}
    addi 7, 7, {HERO_LO}
    lbz 6, {HERO_KIND}(7)
    cmpwi 6, 0
    bne jmn_plain
    lwz 6, 0x2080(7)
    cmpwi 6, 0
    beq jmn_plain
    lwz 6, 0x64(6)
    cmpw 6, 3
    bne jmn_plain
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x480(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 29, 0x60(1)
    ori 31, 4, 0
    ori 29, 3, 0
    lis 30, {POOL_HA}
    addi 30, 30, {POOL_LO}
    addi 30, 30, {P_MANIP_BONES}
    li 9, 0
    addi 10, 1, 0x80
jmn_save:
    lbzx 11, 30, 9
    cmpwi 11, 0xff
    beq jmn_call
    slwi 11, 11, 6
    add 11, 11, 31
    ld 12, 0x0(11)
    std 12, 0x0(10)
    ld 12, 0x8(11)
    std 12, 0x8(10)
    ld 12, 0x10(11)
    std 12, 0x10(10)
    ld 12, 0x18(11)
    std 12, 0x18(10)
    ld 12, 0x20(11)
    std 12, 0x20(10)
    ld 12, 0x28(11)
    std 12, 0x28(10)
    ld 12, 0x30(11)
    std 12, 0x30(10)
    ld 12, 0x38(11)
    std 12, 0x38(10)
    addi 10, 10, 0x40
    addi 9, 9, 1
    b jmn_save
jmn_call:
    ori 3, 29, 0
    ori 4, 31, 0
    bl {MANIPULATORS}
    li 9, 0
    addi 10, 1, 0x80
jmn_back:
    lbzx 11, 30, 9
    cmpwi 11, 0xff
    beq jmn_out
    slwi 11, 11, 6
    add 11, 11, 31
    ld 12, 0x0(10)
    std 12, 0x0(11)
    ld 12, 0x8(10)
    std 12, 0x8(11)
    ld 12, 0x10(10)
    std 12, 0x10(11)
    ld 12, 0x18(10)
    std 12, 0x18(11)
    ld 12, 0x20(10)
    std 12, 0x20(11)
    ld 12, 0x28(10)
    std 12, 0x28(11)
    ld 12, 0x30(10)
    std 12, 0x30(11)
    ld 12, 0x38(10)
    std 12, 0x38(11)
    addi 10, 10, 0x40
    addi 9, 9, 1
    b jmn_back
jmn_out:
    ld 29, 0x60(1)
    ld 30, 0x78(1)
    ld 31, 0x70(1)
    addi 1, 1, 0x480
    ld 0, 0x10(1)
    mtlr 0
    blr
jmn_plain:
    b {MANIPULATORS}
"""
assert len(MANIP_KEPT) * 0x40 <= 0x400


# Jak's skeleton has bones of its own for joints Ratchet's had none for (tools/jakfit.py HELPERS: straps, hair, ears,
# shoulder pad, trousers, waist; DAX_BONES: Daxter's 23), on bones Ratchet's animations use for his face, fingertips,
# tail and in-between bones. Jak's animations carry their motion; any other animation the game plays on him
# (Ratchet's own slots: ladders, ledges, swimming, weapons) carries Ratchet's face and tail there. jak_interp (the 8
# calls of the keyframe interpolation 0xf3fe0) puts those bones back on their rest place (their rest turn and offset,
# scale 1: rigid on the bone they hang on, as before they had bones) when the pose's keyframe is not one of Jak's;
# jak_effects (the 8 calls of the joint effects 0xf3b30) keeps the weapon's arm pose off the new bones of the arms.
# The joint effects (moby +0x60 list, next +0x1c; +2 entry count, +8 weight w, +0x10 the entries, 0x30 each: turn,
# scale +0x10, offset +0x20, bone +0x2c) blend each entry into the bone: offset = w E + (1 - w) P (0xf3e88, seen by me
# 2026-12-13). A weapon's arm overlay fills its entries from the arm model's animations, at Ratchet's lengths: Jak's
# right forearm and hand were Ratchet's (1.51 units for 1.91) while a weapon was in hand. jak_effects adds
# w (s - 1) E afterwards, s the bone's TSCALE (Jak's offset length over Ratchet's, as Ratchet's own animations are
# scaled): w s E + (1 - w) P.
INTERP_SITES = (0xF5868, 0xF590C, 0xF599C, 0xF9CB4, 0xF9E60, 0xFA108, 0xFA9EC, 0xFBE2C)
EFFECT_SITES = (0xF588C, 0xF5924, 0xF59B4, 0xF75E4, 0xF9CCC, 0xF9E78, 0xFA120, 0xFAA0C)
EFFECT_KEPT = tuple(b for b in sorted({*assets.jakfit.HELPERS, *assets.jakfit.DAX_BONES}) if 52 <= b <= 91)
assert len(EFFECT_KEPT) * 0x40 <= 0x400
INTERP_CODE = """
jak_interp:                         # (r3 bones, r4, r5 joint tree, f1 fraction, r6 keyframe A, r7 keyframe B) -> 0xf3fe0
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x90(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 29, 0x80(1)
    ori 31, 5, 0
    ori 30, 7, 0
    bl {INTERPOLATE}
    ori 29, 3, 0                    # the local pose
    lis 5, {STATE_HA}
    addi 5, 5, {STATE_LO}
    lbz 6, {J_APPLIED}(5)
    cmpwi 6, 0
    beq jin_out
    lis 7, {HERO_HA}
    addi 7, 7, {HERO_LO}
    lbz 6, {HERO_KIND}(7)
    cmpwi 6, 0
    bne jin_out
    lwz 6, 0x2080(7)
    cmpwi 6, 0
    beq jin_out
    lwz 6, 0x24(6)
    cmpwi 6, 0
    beq jin_out
    lwz 6, 0x18(6)
    cmpw 6, 31                      # the hero's skeleton (Jak's while he is on)
    bne jin_out
    lis 6, {ANIMS_HA}
    addi 6, 6, {ANIMS_LO}
    cmplw 30, 6
    blt jin_rest
    lis 6, {ANIM_TABLE_HA}
    addi 6, 6, {ANIM_TABLE_LO}
    cmplw 30, 6
    blt jin_out                     # one of Jak's keyframes: his joints' own motion
jin_rest:
    lis 8, {POOL_HA}
    addi 8, 8, {POOL_LO}
    addi 8, 8, {P_REST_TURNS}
jin_next:
    lwz 9, 0(8)
    cmpwi 9, -1
    beq jin_out
    slwi 10, 9, 6
    add 10, 10, 29                  # the bone's local pose (0x40: turn, scale, offset)
    slwi 11, 9, 4
    add 11, 11, 31                  # its tree entry (its offset)
    lwz 12, 4(8)
    stw 12, 0(10)
    lwz 12, 8(8)
    stw 12, 4(10)
    lwz 12, 0xc(8)
    stw 12, 8(10)
    lwz 12, 0x10(8)
    stw 12, 0xc(10)
    lwz 12, 0(11)                   # (the local pose: turn x y z w, scale at +0x10, offset at +0x20, the parent
    stw 12, 0x20(10)                #  word at +0x2c: read back with the probe, 2026-11-24)
    lwz 12, 4(11)
    stw 12, 0x24(10)
    lwz 12, 8(11)
    stw 12, 0x28(10)
    lis 12, 0x3f80
    stw 12, 0x10(10)
    stw 12, 0x14(10)
    stw 12, 0x18(10)
    addi 8, 8, 0x14
    b jin_next
jin_out:
    ori 3, 29, 0
    ld 29, 0x80(1)
    ld 30, 0x78(1)
    ld 31, 0x70(1)
    addi 1, 1, 0x90
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_effects:                        # (r3 joint effects list, r4 local pose) -> 0xf3b30
    lis 5, {STATE_HA}
    addi 5, 5, {STATE_LO}
    lbz 6, {J_APPLIED}(5)
    cmpwi 6, 0
    beq jef_plain
    lis 7, {HERO_HA}
    addi 7, 7, {HERO_LO}
    lbz 6, {HERO_KIND}(7)
    cmpwi 6, 0
    bne jef_plain
    lwz 6, 0x2080(7)
    cmpwi 6, 0
    beq jef_plain
    lwz 6, 0x60(6)
    cmpw 6, 3
    bne jef_plain
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x480(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 29, 0x60(1)
    ori 31, 4, 0
    ori 29, 3, 0
    lis 30, {POOL_HA}
    addi 30, 30, {POOL_LO}
    addi 30, 30, {P_EFFECT_BONES}
    li 9, 0
    addi 10, 1, 0x80
jef_save:
    lbzx 11, 30, 9
    cmpwi 11, 0xff
    beq jef_call
    slwi 11, 11, 6
    add 11, 11, 31
    ld 12, 0x0(11)
    std 12, 0x0(10)
    ld 12, 0x8(11)
    std 12, 0x8(10)
    ld 12, 0x10(11)
    std 12, 0x10(10)
    ld 12, 0x18(11)
    std 12, 0x18(10)
    ld 12, 0x20(11)
    std 12, 0x20(10)
    ld 12, 0x28(11)
    std 12, 0x28(10)
    ld 12, 0x30(11)
    std 12, 0x30(10)
    ld 12, 0x38(11)
    std 12, 0x38(10)
    addi 10, 10, 0x40
    addi 9, 9, 1
    b jef_save
jef_call:
    ori 3, 29, 0
    ori 4, 31, 0
    bl {JOINT_EFFECTS}
    ori 3, 29, 0                    # each effect's offsets onto Jak's lengths (the comment above INTERP_SITES)
    lis 6, {TSCALE_HA}
    addi 6, 6, {TSCALE_LO}
    lis 7, {POOL_HA}
    addi 7, 7, {POOL_LO}
    lfs 2, {P_ONE}(7)
jef_list:
    cmpwi 3, 0
    beq jef_kept
    lfs 1, 8(3)                     # its weight w
    lhz 4, 2(3)                     # its entries (0x30 each: turn, scale +0x10, offset +0x20, bone +0x2c)
    lwz 5, 0x10(3)
jef_entry:
    cmpwi 4, 0
    beq jef_list_next
    lwz 8, 0x2c(5)
    cmplwi 8, {BONES}
    bge jef_entry_next
    slwi 9, 8, 2
    lfsx 3, 6, 9
    fsubs 3, 3, 2
    fmuls 3, 3, 1                   # w (s - 1)
    slwi 9, 8, 6
    add 9, 9, 31
    lfs 4, 0x20(5)
    lfs 5, 0x20(9)
    fmadds 5, 3, 4, 5
    stfs 5, 0x20(9)
    lfs 4, 0x24(5)
    lfs 5, 0x24(9)
    fmadds 5, 3, 4, 5
    stfs 5, 0x24(9)
    lfs 4, 0x28(5)
    lfs 5, 0x28(9)
    fmadds 5, 3, 4, 5
    stfs 5, 0x28(9)
jef_entry_next:
    addi 5, 5, 0x30
    addi 4, 4, -1
    b jef_entry
jef_list_next:
    lwz 3, 0x1c(3)
    b jef_list
jef_kept:
    li 9, 0
    addi 10, 1, 0x80
jef_back:
    lbzx 11, 30, 9
    cmpwi 11, 0xff
    beq jef_out
    slwi 11, 11, 6
    add 11, 11, 31
    ld 12, 0x0(10)
    std 12, 0x0(11)
    ld 12, 0x8(10)
    std 12, 0x8(11)
    ld 12, 0x10(10)
    std 12, 0x10(11)
    ld 12, 0x18(10)
    std 12, 0x18(11)
    ld 12, 0x20(10)
    std 12, 0x20(11)
    ld 12, 0x28(10)
    std 12, 0x28(11)
    ld 12, 0x30(10)
    std 12, 0x30(11)
    ld 12, 0x38(10)
    std 12, 0x38(11)
    addi 10, 10, 0x40
    addi 9, 9, 1
    b jef_back
jef_out:
    ld 29, 0x60(1)
    ld 30, 0x78(1)
    ld 31, 0x70(1)
    addi 1, 1, 0x480
    ld 0, 0x10(1)
    mtlr 0
    blr
jef_plain:
    b {JOINT_EFFECTS}
"""


def _joint_chains():
    """JOINT_CHAINS (jak_chains): {u8 joint, u8 n, Jak's chain, Ratchet's chain} per joint of the model's joint list
    whose chain misses an ancestor of its bone on Jak's skeleton (the ankle straps on the tail's end: jakfit.HELPERS),
    then 0xff."""
    out = b""
    for j, ratchet, jak in assets.jakfit.joint_chains(assets.fit().parent):
        out += bytes((j, len(jak))) + jak + ratchet
    out += b"\xff"
    return out + bytes(-len(out) % 4)


def _rest_turns():
    """REST_TURNS: per new bone {u32 bone, its rest turn as the game's local pose holds it (x y z w)}, then -1."""
    f = assets.fit()
    out = b""
    for b in sorted({*assets.jakfit.HELPERS, *assets.jakfit.DAX_BONES}):
        out += struct.pack(">I4f", b, *assets.jakfit._stored_quat(f.rest_rot[b]))
    return out + struct.pack(">i", -1)


# The hero's keyframe step (HERO_STEP, run each frame before HERO_MAIN) follows two requests the game's states leave
# in the hero (in the transition function, after HERO_MAIN): +0xab4 with +0xab8 non-zero "go to keyframe +0xab4",
# and +0xab0 (not -1) .. +0xab4 a loop range. Neither is checked against the animation's length: the jump asks for
# keyframes of Ratchet's 29-keyframe jump, and on one of Jak's shorter animations that made the next keyframe a null
# pointer (the crash at 0xf9d70, 2026-11-11). On Jak's animations a request past the end is clamped to the last
# keyframe before the step; requests inside it stay (the swing state waits on them: taking them all back kept the
# spin kick in state 0x13 for good). assets.FRAME_TABLE pads the keyframe tables as well.
HERO_STEP = 0x8BC30
HERO_STEP_SITES = (0x8C3F8, 0x9559C)   # its two calls, right before the two bl HERO_MAIN (FRAME_HOOKS)

STEP_CODE = """
jak_step:
    mflr 0                          # Jak's slots back first: the game cleared them once mid-level between jak_frame's
    std 0, 0x10(1)                  # put-back and this step, which then read the null slot (access violation reading
    stdu 1, -0x70(1)                # 0x10, slot 160, on 2026-11-15)
    lis 6, {STATE_HA}
    addi 6, 6, {STATE_LO}
    lbz 4, {J_APPLIED}(6)
    cmpwi 4, 0
    beq js_put_done
    lis 4, {HERO_HA}
    addi 4, 4, {HERO_LO}
    lbz 4, {HERO_KIND}(4)
    cmpwi 4, 0
    bne js_put_done
    lwz 3, {J_MODEL}(6)
    cmpwi 3, 0
    beq js_put_done
    bl jak_room
    cmpwi 3, 0
    beq js_put_done
    lis 6, {STATE_HA}
    addi 6, 6, {STATE_LO}
    lwz 3, {J_MODEL}(6)
    lwz 4, {ANIM_SLOTS}(3)
    lis 5, {ANIM_TABLE_HA}
    lwz 5, {ANIM_TABLE_LO}(5)
    cmpw 4, 5
    beq js_put_done
    addi 3, 3, {ANIM_SLOTS}
    lis 4, {ANIM_TABLE_HA}
    addi 4, 4, {ANIM_TABLE_LO}
    li 5, {ANIM_BYTES}
    bl {COPY}
js_put_done:
    addi 1, 1, 0x70
    ld 0, 0x10(1)
    mtlr 0
    lis 3, {HERO_HA}
    addi 3, 3, {HERO_LO}
    lwz 4, 0x2080(3)
    cmpwi 4, 0
    beq js_go
    lbz 5, 0x53(4)                  # (every animation: Jak's in Ratchet's slots have their own lengths)
    cmpwi 5, {FIRST_SLOT}           # one of Jak's moves: played at its own rate. The step adds +0xa90 x +0xa94 a
    blt js_count                    # frame (the keyframe's rate times a factor the states set: the walk scales it
    lis 6, {POOL_HA}                # with his speed, the running jump slows it), so Jak 1's timing needs 1
    addi 6, 6, {POOL_LO}
    lwz 6, {P_ONE}(6)
    lis 7, {STATE_HA}
    addi 7, 7, {STATE_LO}
    lwz 7, {J_PINNED}(7)
    cmpw 5, 7                       # jak_air_pose already set the exact pair and blend for this tick.
    bne js_rate
    li 6, 0
js_rate:
    stw 6, 0xa90(3)
js_count:
    lwz 4, 0x24(4)                  # its keyframe count - 1
    slwi 5, 5, 2
    add 4, 4, 5
    lwz 4, 0x48(4)
    cmpwi 4, 0
    beq js_go
    lbz 4, 0x10(4)
    addi 4, 4, -1
    lwz 5, 0xab4(3)
    cmpw 5, 4
    ble js_start
    stw 4, 0xab4(3)
js_start:
    lwz 5, 0xab0(3)
    cmpwi 5, -1
    beq js_go
    cmpw 5, 4
    ble js_go
    stw 4, 0xab0(3)
js_go:
    b {HERO_STEP}
"""


# The game's joint matrices routine (r3 moby, r4 count, r5 joint list, r6 out 0x40 each) reads the model's joint list
# (model +0x1c) without a check: a moby whose model has none crashed the game there (access violation reading 0x8,
# 2026-11-11). Its five calls go through jak_joint_guard: such a call is skipped (the matrices zero: the joint is
# at the moby's place) and noted in J_JOINT_LOG for tools/peek.py: +0 count, +4 the moby, +8 its class, +0xc the
# joint, +0x10 the caller's caller, +0x14 the call site's number in JOINT_SITES, +0x18 the model, +0x1c its
# +0x50..+0x53 (keyframe, next, from, animation), +0x20/+0x24 its +0x68/+0x6c (the keyframes).
JOINT_MATRICES = 0xF9D18
JOINT_SITES = ((0xF1070, 0xF0), (0xF1148, 0xE0), (0xF13B8, 0xF0), (0x1C7FFC, 0x480), (0x1F0BBC, 0x230))  # (site, LR slot)
J_JOINT_LOG = 0x4B0

JOINT_GUARD_CODE = """
jak_joint_guard:                    # r11 the site's number, r12 the caller's return address
    lwz 7, 0x24(3)
    cmpwi 7, 0
    beq jjg_skip
    lwz 8, 0x1c(7)
    cmpwi 8, 0
    beq jjg_skip
    lbz 8, 8(7)                     # a skeleton: the keyframes (moby +0x68 from, +0x6c to) are read
    cmpwi 8, 0
    beq jjg_go
    lwz 8, 0x68(3)
    cmpwi 8, 0
    beq jjg_skip
    lwz 8, 0x6c(3)
    cmpwi 8, 0
    beq jjg_skip
jjg_go:
    b {JOINT_MATRICES}
jjg_skip:
    lis 8, {STATE_HA}
    addi 8, 8, {STATE_LO} + {J_JOINT_LOG}
    lwz 9, 0(8)
    addi 9, 9, 1
    stw 9, 0(8)
    stw 3, 4(8)
    lhz 9, 0xa6(3)
    stw 9, 8(8)
    lwz 9, 0(5)
    stw 9, 0xc(8)
    stw 12, 0x10(8)
    stw 11, 0x14(8)
    stw 7, 0x18(8)
    lwz 9, 0x50(3)                  # its keyframe, next, from and animation bytes
    stw 9, 0x1c(8)
    lwz 9, 0x68(3)
    stw 9, 0x20(8)
    lwz 9, 0x6c(3)
    stw 9, 0x24(8)
    cmpwi 4, 0
    blelr
    slwi 9, 4, 4                    # count x 0x40 bytes of zeros
    mtctr 9
    li 9, 0
    addi 6, 6, -4
jjg_zero:
    stwu 9, 4(6)
    bdnz jjg_zero
    blr
"""


PAD_CODE = """
jak_pad:                            # replaces bl PAD_READ: the test input and the switch behind the read
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x70(1)
    bl {PAD_READ}
    lis 3, {STATE_HA}
    addi 3, 3, {STATE_LO}
    lis 5, {PAD_HA}
    addi 5, 5, {PAD_LO}
    lwz 4, {J_TEST_HELD}(3)
    cmpwi 4, 0
    beq jp_combo
    andis. 6, 4, 1                  # 0x10000: the left stick pushed forward (PAD +0xc, y)
    beq jp_buttons
    lis 6, {POOL_HA}
    addi 6, 6, {POOL_LO}
    lfs 0, {P_ONE}(6)
    fneg 0, 0
    stfs 0, 0xc(5)
jp_buttons:
    clrlwi 4, 4, 16
    lwz 6, 0xa0(5)                  # PAD's three sets (held, pressed, ...)
    or 6, 6, 4
    stw 6, 0xa0(5)
    lwz 6, 0xb0(5)
    or 6, 6, 4
    stw 6, 0xb0(5)
    lwz 6, 0xc0(5)
    or 6, 6, 4
    stw 6, 0xc0(5)
    lwz 7, {J_TEST_PRESS_N}(3)
    cmpwi 7, 0
    ble jp_combo
    addi 7, 7, -1
    stw 7, {J_TEST_PRESS_N}(3)
    lwz 6, 0xa4(5)
    or 6, 6, 4
    stw 6, 0xa4(5)
    lwz 6, 0xb4(5)
    or 6, 6, 4
    stw 6, 0xb4(5)
    lwz 6, 0xc4(5)
    or 6, 6, 4
    stw 6, 0xc4(5)
    lhz 6, 0x8e(5)                  # and the newest entry of the press history (+0xe0, 30 words; +0x8e the next)
    cmplwi 6, 30
    bge jp_combo
    addi 6, 6, 29
    cmplwi 6, 30
    blt jp_slot
    addi 6, 6, -30
jp_slot:
    slwi 6, 6, 2
    add 6, 5, 6
    lwz 7, 0xe0(6)
    or 7, 7, 4
    stw 7, 0xe0(6)
jp_combo:                           # L1 + R1 (or L2 + R2) held and Select: the switch
    lwz 6, 0xa0(5)
    andi. 7, 6, {COMBO_HOLD}
    cmpwi 7, {COMBO_HOLD}
    beq jp_combo_key
    andi. 7, 6, {COMBO_HOLD2}
    cmpwi 7, {COMBO_HOLD2}
    bne jp_no_combo
jp_combo_key:
    andi. 7, 6, {COMBO_KEY}
    beq jp_no_combo
    li 9, {COMBO_KEY}               # Select is kept from the game (the map)
    lwz 6, 0xa0(5)
    andc 6, 6, 9
    stw 6, 0xa0(5)
    lwz 6, 0xa4(5)
    andc 6, 6, 9
    stw 6, 0xa4(5)
    lwz 6, 0xb0(5)
    andc 6, 6, 9
    stw 6, 0xb0(5)
    lwz 6, 0xb4(5)
    andc 6, 6, 9
    stw 6, 0xb4(5)
    lwz 6, 0xc0(5)
    andc 6, 6, 9
    stw 6, 0xc0(5)
    lwz 6, 0xc4(5)
    andc 6, 6, 9
    stw 6, 0xc4(5)
    lbz 7, {J_COMBO}(3)
    cmpwi 7, 0
    bne jp_out                      # still held from the press that switched
    li 7, 1
    stb 7, {J_COMBO}(3)
    lbz 4, {J_ON}(3)
    xori 4, 4, 1
    stb 4, {J_ON}(3)
    lis 6, {JAK_SAVE_HA}
    stb 4, {JAK_SAVE_LO}(6)
    mr 3, 4
    bl jak_apply
    b jp_out
jp_no_combo:
    li 7, 0
    stb 7, {J_COMBO}(3)
jp_out:                             # what the pad holds, and the buttons Jak's moves took kept from the game until let go
    lis 3, {STATE_HA}
    addi 3, 3, {STATE_LO}
    lis 5, {PAD_HA}
    addi 5, 5, {PAD_LO}
    lwz 6, 0xa0(5)
    stw 6, {J_RAW_HELD}(3)
    lwz 4, {J_STICKY}(3)            # (the ones let go this read are cleared once more: their release)
    and 7, 4, 6
    stw 7, {J_STICKY}(3)
    cmpwi 4, 0
    beq jp_ret
    mr 3, 4
    bl jak_clear
jp_ret:
    addi 1, 1, 0x70
    ld 0, 0x10(1)
    mtlr 0
    blr
"""

LEVEL_CODE = """
jak_fixup:                          # replaces bl MODEL_FIXUP in the level loader (r3 model, r6 class)
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    mr 31, 3
    mr 30, 6
    bl {MODEL_FIXUP}
    cmpwi 30, 0
    beq jf_hero
    mr 3, 31                        # another class: a pickup's model is noted (orbs.py)
    mr 4, 30
    bl jak_orb_level
    b jf_out
jf_hero:
    mr 3, 31
    bl jak_level
jf_out:
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_room:                           # (r3 model) -> r3 1 when Jak's animation slots end before the mesh header (+0)
    lwz 4, 0(3)
    addi 5, 3, {ANIM_SLOTS} + {ANIM_BYTES}
    li 3, 0
    cmplw 5, 4
    bgtlr
    li 3, 1
    blr

jak_tables:                         # (r3 model) -> r3 the joint tree, r4 the bind matrices (made absolute)
    lwz 4, 0x18(3)
    cmplw 4, 3
    bge jt_tree
    add 4, 4, 3
jt_tree:
    lwz 5, 0x14(3)
    cmplw 5, 3
    bge jt_inv
    add 5, 5, 3
jt_inv:
    mr 3, 4
    mr 4, 5
    blr

jak_level:                          # (r3 Ratchet's model, just fixed up)
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0xa0(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 29, 0x80(1)
    std 28, 0x88(1)
    lis 31, {STATE_HA}
    addi 31, 31, {STATE_LO}
    mr 28, 3
    li 4, 0
    stw 4, {J_MODEL}(31)
    stb 4, {J_APPLIED}(31)
    stb 4, {J_SCALED}(31)
    stb 4, {J_BASE_ON}(31)          # (a new table)
    stw 4, {J_DAXQ_N}(31)           # (and Daxter's bones in its animations are the level's own)
    li 5, 2 * {HIDDEN_MAX}          # the hidden mobys were the last level's
    mtctr 5
    addi 5, 31, {J_HIDDEN} - 4
jl_clear:
    stwu 4, 4(5)
    bdnz jl_clear
    li 5, (({ECO_STATE_END}) - ({J_CLUSTERS})) / 4   # and the eco clusters and blasts (eco.py)
    mtctr 5
    addi 5, 31, {J_CLUSTERS} - 4
jl_clear_eco:
    stwu 4, 4(5)
    bdnz jl_clear_eco
    li 5, {SWAP_COUNT}              # and so were the pickups' models (their classes come after his in the loader)
    mtctr 5
    addi 5, 31, {J_ORB_MODEL} - 4
jl_clear_orbs:
    stwu 4, 4(5)
    bdnz jl_clear_orbs
    lwz 29, 0(28)                   # his mesh, if it is the one the mod knows
    lhz 4, 0x18(29)
    cmpwi 4, {RATCHET_VERTS}
    bne jl_out
    lwz 4, 0(29)
    cmpwi 4, {RATCHET_GROUPS}
    bne jl_out
    stw 28, {J_MODEL}(31)
    stw 29, {J_MESH}(31)
    addi 3, 31, {J_RMESH}           # this level's header of his mesh
    mr 4, 29
    li 5, 0x20
    bl {COPY}
    lwz 30, {J_BASE}(31)
    cmpwi 30, 0
    bne jl_have
    bl jak_install
    lwz 30, {J_BASE}(31)
jl_have:
    lbz 4, {J_RSKEL}(31)            # Ratchet's skeleton tables, once (the same in every level)
    cmpwi 4, 0
    bne jl_anims
    mr 3, 28
    bl jak_tables
    std 4, 0x90(1)
    mr 4, 3
    lis 3, {B_RSKEL_HI}
    ori 3, 3, {B_RSKEL_LO}
    add 3, 30, 3
    li 5, {TREE_SIZE}
    bl {COPY}
    lis 3, {B_RSKEL_HI}
    ori 3, 3, {B_RSKEL_LO}
    add 3, 30, 3
    addi 3, 3, {TREE_SIZE}
    ld 4, 0x90(1)
    li 5, {INV_SIZE}
    bl {COPY}
    li 4, 1
    stb 4, {J_RSKEL}(31)
jl_anims:
    mr 3, 28                        # (never past the table: jak_room)
    bl jak_room
    cmpwi 3, 0
    bne jl_room
    stw 3, {J_MODEL}(31)            # (no room: Jak stays off on this level)
    b jl_out
jl_room:
    addi 3, 28, {ANIM_SLOTS}        # Jak's animations into the empty slots of Ratchet's table
    lis 4, {ANIM_TABLE_HA}
    addi 4, 4, {ANIM_TABLE_LO}
    li 5, {ANIM_BYTES}
    bl {COPY}
    lis 6, {JAK_SAVE_HA}            # the choice: from the save at the first level of a boot (with --jak-on: on), then
    addi 6, 6, {JAK_SAVE_LO}        # the one in force (the game clears the save byte on some level changes: Jak
    lbz 4, {J_INIT}(31)             # went off after one, 2026-11-15); it is written back for the next save
    cmpwi 4, 0
    beq jl_first
    lbz 4, {J_ON}(31)
    stb 4, 0(6)
    b jl_saved
jl_first:
    li 4, 1
    stb 4, {J_INIT}(31)
    lis 4, {POOL_HA}
    addi 4, 4, {POOL_LO}
    lbz 4, {P_DEFAULT_ON}(4)
    cmpwi 4, 0
    beq jl_saved
    stb 4, 0(6)
jl_saved:
    lbz 4, 0(6)
    andi. 4, 4, 1
    stb 4, {J_ON}(31)
    beq jl_out
    li 3, 1
    bl jak_apply
jl_out:
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    ld 29, 0x80(1)
    ld 28, 0x88(1)
    addi 1, 1, 0xa0
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_install:                        # memory, textures, Jak's buffers; once per boot
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0xa0(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 27, 0x80(1)
    std 26, 0x88(1)
    lis 31, {STATE_HA}
    addi 31, 31, {STATE_LO}
    lis 3, {MAIN_HEAP_HA}           # memory from the top of both heaps
    addi 3, 3, {MAIN_HEAP_LO}
    lwz 30, 8(3)
    addis 30, 30, -{MAIN_RESERVE_HI}
    stw 30, 8(3)
    stw 30, 0xc(3)
    stw 30, {J_BASE}(31)            # r30 = the block
    lis 3, {GRAPHICS_HEAP_HA}
    addi 3, 3, {GRAPHICS_HEAP_LO}
    lwz 27, 8(3)
    addis 27, 27, -{GFX_RESERVE_HI}
    stw 27, 8(3)
    stw 27, 0xc(3)
    stw 27, {J_GFX}(31)             # r27 = the pixels
    lis 26, {GCM_PTR_HA}
    lwz 26, {GCM_PTR_LO}(26)        # r26 = the graphics struct
    mr 3, 30                        # the texture entries, their pixels' offsets made relative to the graphics memory
    lis 4, {ENTRIES_HA}
    addi 4, 4, {ENTRIES_LO}
    lis 5, {ENTRIES_SIZE_HI}
    ori 5, 5, {ENTRIES_SIZE_LO}
    bl {COPY}
    lwz 3, 0x4ac(26)
    subf 3, 3, 27
    li 4, {TEXTURE_COUNT}
    mtctr 4
    mr 4, 30
ji_entry:
    lwz 5, 0(4)
    add 5, 5, 3
    stw 5, 0(4)
    addi 4, 4, 0x24
    bdnz ji_entry
    mr 3, 27                        # the pixels
    lis 4, {PIXELS_HA}
    addi 4, 4, {PIXELS_LO}
    lis 5, {PIXELS_SIZE_HI}
    ori 5, 5, {PIXELS_SIZE_LO}
    bl {COPY}
    lis 3, {B_GROUPS_HI}            # the groups, their entry numbers made the entries' addresses
    ori 3, 3, {B_GROUPS_LO}
    add 3, 30, 3
    lis 4, {GROUPS_HA}
    addi 4, 4, {GROUPS_LO}
    lis 5, {GROUPS_SIZE_HI}
    ori 5, 5, {GROUPS_SIZE_LO}
    bl {COPY}
    lis 4, {B_GROUPS_HI}
    ori 4, 4, {B_GROUPS_LO}
    add 4, 30, 4
    li 5, {GROUP_COUNT}
    mtctr 5
ji_group:
    lwz 5, 0(4)
    mulli 5, 5, 0x24
    add 5, 5, 30
    stw 5, 0(4)
    addi 4, 4, 0x10
    bdnz ji_group
    lis 3, {B_VB_HI}                # the vertices and indices
    ori 3, 3, {B_VB_LO}
    add 3, 30, 3
    lis 4, {VERTS_HA}
    addi 4, 4, {VERTS_LO}
    lis 5, {VERTS_SIZE_HI}
    ori 5, 5, {VERTS_SIZE_LO}
    bl {COPY}
    lis 3, {B_IB_HI}
    ori 3, 3, {B_IB_LO}
    add 3, 30, 3
    lis 4, {INDICES_HA}
    addi 4, 4, {INDICES_LO}
    lis 5, {INDICES_SIZE_HI}
    ori 5, 5, {INDICES_SIZE_LO}
    bl {COPY}
    #INSTALL_ORB
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    ld 27, 0x80(1)
    ld 26, 0x88(1)
    addi 1, 1, 0xa0
    ld 0, 0x10(1)
    mtlr 0
    blr
"""

APPLY_CODE = """
jak_apply:                          # (r3 1 = Jak, 0 = Ratchet) on this level's model
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0xb0(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 29, 0x80(1)
    std 28, 0x88(1)
    std 27, 0x90(1)
    std 26, 0x98(1)
    lis 31, {STATE_HA}
    addi 31, 31, {STATE_LO}
    mr 27, 3
    lwz 28, {J_MODEL}(31)
    cmpwi 28, 0
    beq ja_out
    lwz 29, {J_MESH}(31)
    lwz 30, {J_BASE}(31)
    cmpwi 30, 0
    beq ja_out
    lbz 4, {J_APPLIED}(31)
    cmpw 4, 27
    beq ja_out
    cmpwi 27, 0
    beq ja_off
    lis 26, {GCM_PTR_HA}            # Jak: the mesh header onto his buffers and groups
    lwz 26, {GCM_PTR_LO}(26)
    lwz 26, 0x4a8(26)               # the graphics I/O base
    li 4, {GROUP_COUNT}
    stw 4, 0(29)
    lis 4, {B_GROUPS_HI}
    ori 4, 4, {B_GROUPS_LO}
    add 4, 30, 4
    stw 4, 8(29)
    lis 4, {B_VB_HI}
    ori 4, 4, {B_VB_LO}
    add 4, 30, 4
    subf 4, 26, 4
    stw 4, 0x10(29)
    lis 4, {B_IB_HI}
    ori 4, 4, {B_IB_LO}
    add 4, 30, 4
    subf 4, 26, 4
    stw 4, 0x14(29)
    li 4, {VCOUNT}
    sth 4, 0x18(29)
    li 4, 0
    sth 4, 0x1a(29)
    li 4, {VMAIN}
    sth 4, 0x1c(29)
    mr 3, 28                        # his skeleton (bones 1.., in the units the loader leaves: NOTES)
    bl jak_tables
    std 4, 0xa0(1)
    addi 3, 3, 0x10
    lis 4, {SKEL_HA}
    addi 4, 4, {SKEL_LO}
    addi 4, 4, 0x10
    li 5, {TREE_REST}
    bl {COPY}
    ld 3, 0xa0(1)
    addi 3, 3, 0x40
    lis 4, {SKEL_INV_HA}
    addi 4, 4, {SKEL_INV_LO}
    addi 4, 4, 0x40
    li 5, {INV_REST}
    bl {COPY}
    li 3, 1                         # the joint list's chains his parents break (JOINT_CHAINS)
    mr 4, 28
    bl jak_chains
    lbz 4, {J_SCALED}(31)           # Ratchet's animations' translations onto his lengths, once the level has
    cmpwi 4, 0                      # filled the animation table (after the model fixup; else jak_frame does it)
    bne ja_done
    lwz 4, 0x48(28)
    cmpwi 4, 0
    beq ja_done
    lis 3, {TSCALE_HA}
    addi 3, 3, {TSCALE_LO}
    bl jak_scale
    li 4, 1
    stb 4, {J_SCALED}(31)
    li 3, 1                         # Daxter's bones still in Ratchet's animations
    bl jak_daxq
    li 3, 1                         # then Jak's animations into Ratchet's slots
    bl jak_base
    b ja_done
ja_off:                             # Ratchet: his header, his tables, his translations
    mr 3, 29
    addi 4, 31, {J_RMESH}
    li 5, 0x20
    bl {COPY}
    mr 3, 28
    bl jak_tables
    std 4, 0xa0(1)
    lis 4, {B_RSKEL_HI}
    ori 4, 4, {B_RSKEL_LO}
    add 4, 30, 4
    li 5, {TREE_SIZE}
    bl {COPY}
    ld 3, 0xa0(1)
    lis 4, {B_RSKEL_HI}
    ori 4, 4, {B_RSKEL_LO}
    add 4, 30, 4
    addi 4, 4, {TREE_SIZE}
    li 5, {INV_SIZE}
    bl {COPY}
    li 3, 0
    mr 4, 28
    bl jak_chains
    li 3, 0                         # Ratchet's own animations back in his slots before his translations go back
    bl jak_base
    li 3, 0                         # and his turns of Daxter's bones
    bl jak_daxq
    lbz 4, {J_SCALED}(31)
    cmpwi 4, 0
    beq ja_done
    lis 3, {TSCALE_INV_HA}
    addi 3, 3, {TSCALE_INV_LO}
    bl jak_scale
    li 4, 0
    stb 4, {J_SCALED}(31)
ja_done:
    mr 3, 27                        # the pickups: Jak 1's on Jak (orbs.py)
    bl jak_orbs
    stb 27, {J_APPLIED}(31)
    li 4, 0                         # don't resume an old move when the character or level changes
    stw 4, {J_MOVE}(31)
    stw 4, {J_JUMP_T}(31)
    stw 4, {J_PINNED}(31)
    stw 4, {J_SPENT}(31)
    stw 4, {J_ATTACK_END}(31)
    stw 4, {J_AIR_USED}(31)
    stw 4, {J_JUMP_KIND}(31)
    stw 4, {J_STICKY}(31)
    stw 4, {J_END_ANIM}(31)
    stw 4, {J_AFTER_ROLL}(31)
    stw 4, {J_FLIP_LANDED}(31)
ja_out:
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    ld 29, 0x80(1)
    ld 28, 0x88(1)
    ld 27, 0x90(1)
    ld 26, 0x98(1)
    addi 1, 1, 0xb0
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_chains:                         # (r3 1 = Jak's, 0 = Ratchet's; r4 the model) the chains of JOINT_CHAINS
    lwz 5, 0x1c(4)                  # the joint list (made absolute by the loader; an offset is taken from the model)
    cmpwi 5, 0
    beqlr
    cmplw 5, 4
    bge jch_list
    add 5, 5, 4
jch_list:
    lis 6, {POOL_HA}
    addi 6, 6, {POOL_LO}
    addi 6, 6, {P_JOINT_CHAINS}
jch_next:
    lbz 7, 0(6)                     # (u8 joint, u8 n, n bytes Jak's, n bytes Ratchet's), 0xff at the end
    cmpwi 7, 0xff
    beqlr
    lbz 8, 1(6)
    lwz 10, 0(5)
    cmplw 7, 10
    bge jch_skip
    slwi 9, 7, 2
    add 9, 9, 5
    lwz 9, 4(9)                     # the entry: (u16 n, u16 k, the chain)
    cmplw 9, 4
    bge jch_entry
    add 9, 9, 4
jch_entry:
    lhz 10, 0(9)
    cmpw 10, 8                      # (only the chain it was made for)
    bne jch_skip
    addi 10, 6, 1
    cmpwi 3, 0
    bne jch_copy
    add 10, 10, 8
jch_copy:
    mtctr 8
    addi 9, 9, 3
jch_byte:
    lbzu 11, 1(10)
    stbu 11, 1(9)
    bdnz jch_byte
jch_skip:
    add 6, 6, 8
    add 6, 6, 8
    addi 6, 6, 2
    b jch_next

jak_base:                           # (r3 1 = Jak's animations into Ratchet's slots (BASE_TABLE: slot, animation), 0 =
    lis 5, {STATE_HA}               # his back): the game's states then play Jak's idle, run, jumps...
    addi 5, 5, {STATE_LO}
    lbz 6, {J_BASE_ON}(5)
    cmpw 6, 3
    beqlr
    lwz 7, {J_MODEL}(5)
    cmpwi 7, 0
    beqlr
    lwz 8, 0x48(7)                  # (not before the level has filled the table)
    cmpwi 8, 0
    beqlr
    stb 3, {J_BASE_ON}(5)
    lis 8, {BASE_TABLE_HA}
    addi 8, 8, {BASE_TABLE_LO}
    addi 9, 5, {J_BASE_SAVED}
    li 10, {BASE_COUNT}
    mtctr 10
jb_slot:
    lwz 10, 0(8)                    # the slot's place in the table
    slwi 10, 10, 2
    add 10, 10, 7
    cmpwi 3, 0
    beq jb_back
    lwz 11, 0x48(10)
    stw 11, 0(9)
    cmpwi 11, 0                     # (a slot this level has no animation in stays empty: swimming, ledges are not
    beq jb_next                     # in every level's table; put back as 0 again)
    lwz 11, 4(8)
    stw 11, 0x48(10)
    b jb_next
jb_back:
    lwz 11, 0(9)
    stw 11, 0x48(10)
jb_next:
    addi 8, 8, 8
    addi 9, 9, 4
    bdnz jb_slot
    blr

jak_daxq:                           # (r3 1: Daxter's bones get no turn in Ratchet's own animations (slots below FIRST_SLOT,
    lis 5, {STATE_HA}               # each animation once), their turns kept in B_DAXQ; 0: put back, last first)
    addi 5, 5, {STATE_LO}
    lwz 6, {J_BASE}(5)
    cmpwi 6, 0
    beqlr
    lis 7, {B_DAXQ_HI}
    ori 7, 7, {B_DAXQ_LO}
    add 6, 6, 7                     # r6 = the backup
    cmpwi 3, 0
    bne jdq_apply
    lwz 7, {J_DAXQ_N}(5)            # --- put back
jdq_back:
    cmpwi 7, 0
    ble jdq_back_done
    addi 7, 7, -1
    slwi 8, 7, 6
    add 8, 8, 6
    lwz 9, 0(8)
    addi 9, 9, 0x10 + 8 * {DAX_FIRST}
    li 10, 12
    mtctr 10
    addi 8, 8, 4
jdq_back_word:
    lwz 10, 0(8)
    stw 10, 0(9)
    addi 8, 8, 4
    addi 9, 9, 4
    bdnz jdq_back_word
    b jdq_back
jdq_back_done:
    li 7, 0
    stw 7, {J_DAXQ_N}(5)
    blr
jdq_apply:
    lwz 7, {J_DAXQ_N}(5)            # (applied already: nothing)
    cmpwi 7, 0
    bnelr
    lwz 11, {J_MODEL}(5)            # r11 model, r12 slot
    cmpwi 11, 0
    beqlr
    li 12, 0
jdq_slot:
    slwi 8, 12, 2
    add 8, 8, 11
    lwz 8, 0x48(8)                  # r8 = the animation
    cmpwi 8, 0
    beq jdq_next_slot
    li 9, 0
jdq_dup:                            # (an animation in two slots once)
    cmpw 9, 12
    bge jdq_frames
    slwi 10, 9, 2
    add 10, 10, 11
    lwz 10, 0x48(10)
    cmpw 10, 8
    beq jdq_next_slot
    addi 9, 9, 1
    b jdq_dup
jdq_frames:
    lbz 9, 0x10(8)                  # r9 frames left, r10 the frame pointers
    addi 10, 8, 0x1c
jdq_frame:
    cmpwi 9, 0
    ble jdq_next_slot
    lwz 4, {J_DAXQ_N}(5)
    cmpwi 4, {DAXQ_MAX}
    bge jdq_done
    slwi 3, 4, 6
    add 3, 3, 6
    addi 4, 4, 1
    stw 4, {J_DAXQ_N}(5)
    lwz 4, 0(10)                    # the frame
    stw 4, 0(3)
    addi 4, 4, 0x10 + 8 * {DAX_FIRST} - 4
    li 7, 6
    mtctr 7
    li 7, 0
    li 0, 0x7fff
jdq_quat:                           # keep it, then x y z 0, w 1 (32767)
    lwz 7, 4(4)
    stw 7, 4(3)
    lwz 7, 8(4)
    stw 7, 8(3)
    li 7, 0
    stw 7, 4(4)
    sth 7, 8(4)
    sth 0, 10(4)
    addi 3, 3, 8
    addi 4, 4, 8
    bdnz jdq_quat
    addi 10, 10, 4
    addi 9, 9, -1
    b jdq_frame
jdq_next_slot:
    addi 12, 12, 1
    cmpwi 12, {FIRST_SLOT}
    blt jdq_slot
jdq_done:
    blr

jak_scale:                          # (r3 a factor per bone) every translation of Ratchet's own animations (slots
    mflr 0                          # below FIRST_SLOT, each animation once) times its bone's factor
    std 0, 0x10(1)
    stdu 1, -0xd0(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 29, 0x80(1)
    std 28, 0x88(1)
    std 27, 0x90(1)
    std 26, 0x98(1)
    std 25, 0xa0(1)
    std 24, 0xa8(1)
    std 23, 0xb0(1)
    std 22, 0xb8(1)
    mr 31, 3
    lis 30, {STATE_HA}
    addi 30, 30, {STATE_LO}
    lwz 30, {J_MODEL}(30)
    li 29, 0
js_id:
    slwi 4, 29, 2
    add 4, 4, 30
    lwz 28, 0x48(4)
    cmpwi 28, 0
    beq js_next_id
    li 27, 0
js_dup:                             # an animation in two slots is scaled once
    cmpw 27, 29
    bge js_frames
    slwi 4, 27, 2
    add 4, 4, 30
    lwz 4, 0x48(4)
    cmpw 4, 28
    beq js_next_id
    addi 27, 27, 1
    b js_dup
js_frames:
    lbz 26, 0x10(28)
    li 25, 0
js_frame:
    cmpw 25, 26
    bge js_next_id
    slwi 4, 25, 2
    add 4, 4, 28
    lwz 24, 0x1c(4)
    lhz 4, 0xc(24)                  # the translation list: offset, count
    lhz 23, 0xe(24)
    add 22, 24, 4
    addi 22, 22, 0x10
js_entry:
    cmpwi 23, 0
    beq js_next_frame
    lbz 4, 6(22)                    # its bone
    cmplwi 4, {BONES}
    bge js_skip
    slwi 4, 4, 2
    lfsx 1, 31, 4
    lha 5, 0(22)
    bl js_mul
    sth 5, 0(22)
    lha 5, 2(22)
    bl js_mul
    sth 5, 2(22)
    lha 5, 4(22)
    bl js_mul
    sth 5, 4(22)
js_skip:
    addi 22, 22, 8
    addi 23, 23, -1
    b js_entry
js_next_frame:
    addi 25, 25, 1
    b js_frame
js_next_id:
    addi 29, 29, 1
    cmpwi 29, {FIRST_SLOT}
    blt js_id
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    ld 29, 0x80(1)
    ld 28, 0x88(1)
    ld 27, 0x90(1)
    ld 26, 0x98(1)
    ld 25, 0xa0(1)
    ld 24, 0xa8(1)
    ld 23, 0xb0(1)
    ld 22, 0xb8(1)
    addi 1, 1, 0xd0
    ld 0, 0x10(1)
    mtlr 0
    blr
js_mul:                             # r5 = round(r5 * f1), clamped to int16 (in jak_scale's frame at 0xc0)
    std 5, 0xc0(1)
    lfd 0, 0xc0(1)
    fcfid 0, 0
    fmul 0, 0, 1
    fctiw 0, 0
    stfd 0, 0xc0(1)
    lwz 5, 0xc4(1)
    cmpwi 5, 32767
    ble js_mul_lo
    li 5, 32767
js_mul_lo:
    cmpwi 5, -32768
    bge js_mul_out
    li 5, -32768
js_mul_out:
    blr
"""

# Jak 1's blink (engine/gfx/foreground/eye.gc, update-eyes): each character's random-time counts down from a
# random 60..240 frames; below 10 it indexes the blink table (jakfit.BLINK_TABLE), and the lid goes that far down.
# The eyes are baked per step (assets.eye_rows): jak_blink points each eye group at its step's texture entry.
FRAME_CODE = """
jak_blink:
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    std 29, 0x68(1)
    std 30, 0x70(1)
    std 31, 0x78(1)
    lis 31, {STATE_HA}
    addi 31, 31, {STATE_LO}
    li 30, 0                        # Jak, then Daxter
jbl_owner:
    slwi 29, 30, 2
    addi 29, 29, {J_BLINK}
    lwzx 3, 31, 29
    addi 3, 3, -1
    cmpwi 3, 0
    bge jbl_keep
    bl jak_rand                     # (0..99) -> 60..238 frames
    mulli 3, 3, 9
    li 4, 5
    divwu 3, 3, 4
    addi 3, 3, 60
jbl_keep:
    stwx 3, 31, 29
    addi 30, 30, 1
    cmpwi 30, 2
    blt jbl_owner
    lwz 8, {J_BASE}(31)
    cmpwi 8, 0
    beq jbl_done
    li 11, {EYE_COUNT}
    cmpwi 11, 0
    beq jbl_done
    mtctr 11
    lis 9, {POOL_HA}
    addi 9, 9, {POOL_LO}
    addi 10, 9, {P_EYE_ROWS}
    addi 9, 9, {P_BLINK_STEPS}
    lis 7, {B_GROUPS_HI}
    ori 7, 7, {B_GROUPS_LO}
    add 7, 7, 8                     # r7 = the groups
jbl_row:
    lbz 4, 2(10)                    # its owner's count
    slwi 4, 4, 2
    addi 4, 4, {J_BLINK}
    lwzx 4, 31, 4
    li 5, 0
    cmplwi 4, 10
    bge jbl_set
    lbzx 5, 9, 4                    # the step
jbl_set:
    slwi 5, 5, 1
    addi 5, 5, 4
    lhzx 5, 10, 5                   # its texture entry
    mulli 5, 5, 0x24
    add 5, 5, 8
    lhz 6, 0(10)
    slwi 6, 6, 4
    stwx 5, 7, 6                    # into the group's +0
    addi 10, 10, 16
    bdnz jbl_row
jbl_done:
    ld 29, 0x68(1)
    ld 30, 0x70(1)
    ld 31, 0x78(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_frame:                          # every frame (chained on bl HERO_MAIN): Ratchet's gear hidden on Jak
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x90(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 29, 0x80(1)
    lis 31, {STATE_HA}
    addi 31, 31, {STATE_LO}
    lbz 4, {J_APPLIED}(31)
    cmpwi 4, 0
    beq jfr_ratchet
    lis 4, {HERO_HA}                # the hero is not Ratchet (Clank, Giant Clank): his gear is not Ratchet's
    addi 4, 4, {HERO_LO}
    lbz 4, {HERO_KIND}(4)
    cmpwi 4, 0
    beq jfr_jak
jfr_ratchet:
    bl jak_show_all
    lis 30, {HERO_HA}               # the boots at their own size again
    addi 30, 30, {HERO_LO}
    lis 4, {POOL_HA}
    addi 4, 4, {POOL_LO}
    lfs 1, {P_ONE}(4)
    lwz 3, {SLOTS} + 0x50(30)
    bl jak_boot_size
    lis 4, {POOL_HA}
    addi 4, 4, {POOL_LO}
    lfs 1, {P_ONE}(4)
    lwz 3, {SLOTS} + 0x54(30)
    bl jak_boot_size
    b jfr_done
jfr_jak:
    lwz 3, {J_MODEL}(31)            # (never past the table: model +0 is the mesh header behind it)
    bl jak_room
    cmpwi 3, 0
    beq jfr_scaled
    lwz 3, {J_MODEL}(31)            # Jak's animations in the empty slots of the table: the level fills the table
    lwz 4, {ANIM_SLOTS}(3)          # after the model fixup and clears them, so they are put back here
    lis 5, {ANIM_TABLE_HA}
    lwz 5, {ANIM_TABLE_LO}(5)
    cmpw 4, 5
    beq jfr_scaled
    addi 3, 3, {ANIM_SLOTS}
    lis 4, {ANIM_TABLE_HA}
    addi 4, 4, {ANIM_TABLE_LO}
    li 5, {ANIM_BYTES}
    bl {COPY}
jfr_scaled:
    lbz 4, {J_SCALED}(31)           # the translations not scaled yet (the table was empty when Jak was put on)
    cmpwi 4, 0
    bne jfr_gear
    lwz 3, {J_MODEL}(31)
    lwz 4, 0x48(3)
    cmpwi 4, 0
    beq jfr_gear
    lis 3, {TSCALE_HA}
    addi 3, 3, {TSCALE_LO}
    bl jak_scale
    li 4, 1
    stb 4, {J_SCALED}(31)
    li 3, 1
    bl jak_daxq
    li 3, 1
    bl jak_base
jfr_gear:
    bl jak_blink
    lis 30, {HERO_HA}
    addi 30, 30, {HERO_LO}
    # RC1 can start blending to frame 14 at contact after jak_air_pose (even with rate zero).
    # Repair that late seek after HERO_STEP, only in the same pinned air clip. Entry fades
    # never set J_PINNED. A change to a landing or any other slot always takes precedence.
    lwz 5, {J_PINNED}(31)
    cmpwi 5, 0
    beq jfr_hand
    lwz 6, 0x2080(30)
    cmpwi 6, 0
    beq jfr_hand
    lbz 7, 0x53(6)
    cmpw 7, 5
    bne jfr_hand
    lbz 7, 0x52(6)
    cmpwi 7, 0xff
    bne jfr_hand
    ld 7, {J_AIR_POSE}(31)
    std 7, 0x50(6)
    ld 7, {J_AIR_POSE} + 8(31)
    std 7, 0x68(6)
jfr_hand:
    lwz 3, {SLOTS}(30)              # the hand: only the wrench
    cmpwi 3, 0
    beq jfr_feet
    lhz 4, 0xa6(3)
    cmpwi 4, {WRENCH_CLASS}
    bne jfr_hand_shown
    bl jak_hide
    b jfr_feet
jfr_hand_shown:
    lwz 3, {SLOTS}(30)
    bl jak_show
jfr_feet:
    lwz 3, {SLOTS} + 0x50(30)       # the feet: the gadget boots (Grindboots, Magneboots; the slot is empty without
    bl jak_show                     # them, Ratchet's own feet are his mesh's) on Jak's feet, at their length
    lwz 3, {SLOTS} + 0x54(30)
    bl jak_show
    lis 4, {POOL_HA}
    addi 4, 4, {POOL_LO}
    lfs 1, {P_BOOT_SCALE}(4)
    lwz 3, {SLOTS} + 0x50(30)
    bl jak_boot_size
    lis 4, {POOL_HA}
    addi 4, 4, {POOL_LO}
    lfs 1, {P_BOOT_SCALE}(4)
    lwz 3, {SLOTS} + 0x54(30)
    bl jak_boot_size
    lwz 3, {SLOTS} + 0xa0(30)       # the head
    bl jak_hide
    lwz 3, {SLOTS} + 0xa4(30)
    bl jak_hide
    lwz 5, 0x2084(30)               # the back: shown during a pack move
    #PACK_STATES
    lwz 3, {SLOTS} + 0xf0(30)
    bl jak_hide
    lwz 3, {SLOTS} + 0xf4(30)
    bl jak_hide
    b jfr_done
jfr_pack:
    lwz 3, {SLOTS} + 0xf0(30)
    bl jak_show
    lwz 3, {SLOTS} + 0xf4(30)
    bl jak_show
jfr_done:
    #PROBE
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    ld 29, 0x80(1)
    addi 1, 1, 0x90
    ld 0, 0x10(1)
    mtlr 0
jak_frame_next:
    {CHAIN}

jak_boot_size:                      # (r3 moby or 0, f1 factor) its scale: its model's own times the factor
    cmpwi 3, 0
    beqlr
    lwz 4, 0x24(3)
    cmpwi 4, 0
    beqlr
    lfs 2, 0x24(4)
    fmuls 2, 2, 1
    stfs 2, 0x2c(3)
    blr

jak_hide:                           # (r3 moby or 0) hidden, its draw distance kept in the list
    cmpwi 3, 0
    beqlr
    lhz 4, {DRAW_DISTANCE}(3)
    cmpwi 4, 0
    beqlr                           # hidden already
    lis 5, {STATE_HA}
    addi 5, 5, {STATE_LO}
    addi 5, 5, {J_HIDDEN}
    li 6, {HIDDEN_MAX}
    mtctr 6
jh_slot:
    lwz 6, 0(5)
    cmpwi 6, 0
    beq jh_free
    addi 5, 5, 8
    bdnz jh_slot
    b jh_hide                       # list full: hidden anyway (shown again with RESTORE_DISTANCE)
jh_free:
    stw 3, 0(5)
    lhz 6, 0xa6(3)
    sth 6, 4(5)
    sth 4, 6(5)
jh_hide:
    li 4, 0
    sth 4, {DRAW_DISTANCE}(3)
    lbz 4, 0x34(3)
    ori 4, 4, {HIDE_BIT}
    stb 4, 0x34(3)
    blr

jak_show:                           # (r3 moby or 0) shown again if the mod hid it
    cmpwi 3, 0
    beqlr
    lis 5, {STATE_HA}
    addi 5, 5, {STATE_LO}
    addi 5, 5, {J_HIDDEN}
    li 6, {HIDDEN_MAX}
    mtctr 6
js2_slot:
    lwz 6, 0(5)
    cmpw 6, 3
    beq js2_found
    addi 5, 5, 8
    bdnz js2_slot
    blr
js2_found:
    lhz 6, 4(5)
    lhz 7, 0xa6(3)
    cmpw 6, 7
    bne js2_clear                   # another moby now: not ours to change
    lhz 6, 6(5)
    sth 6, {DRAW_DISTANCE}(3)
    lbz 6, 0x34(3)
    rlwinm 6, 6, 0, 0, 30           # without HIDE_BIT (bit 0x1)
    stb 6, 0x34(3)
js2_clear:
    li 6, 0
    stw 6, 0(5)
    blr

jak_show_all:                       # every moby the mod hid shown again
    lis 5, {STATE_HA}
    addi 5, 5, {STATE_LO}
    addi 5, 5, {J_HIDDEN}
    li 6, {HIDDEN_MAX}
    mtctr 6
jsa_slot:
    lwz 3, 0(5)
    cmpwi 3, 0
    beq jsa_next
    lhz 6, 4(5)
    lhz 7, 0xa6(3)
    cmpw 6, 7
    bne jsa_clear
    lhz 6, 6(5)
    sth 6, {DRAW_DISTANCE}(3)
    lbz 6, 0x34(3)
    rlwinm 6, 6, 0, 0, 30
    stb 6, 0x34(3)
jsa_clear:
    li 6, 0
    stw 6, 0(5)
jsa_next:
    addi 5, 5, 8
    bdnz jsa_slot
    blr
"""
