"""The animation probe (build.py --jak-probe; never in a release build): the game's own pose of Jak's moby and a
frame-by-frame log of the hero, for tools/animprobe.py's checks against OpenGOAL (tools/animcheck.py).

jak_probe runs each frame at the end of jak_frame (after the hero's keyframe step, before HERO_MAIN). Its block
(data "jakprobe", its address in build/addresses.json):
  +0x00 request sequence, +0x04 the sequence answered (the host writes a request, then +0 one up)
  +0x08 the log on (not 0), +0x0c the log's next record (counts up; the ring holds RING_COUNT)
  +0x10 keyframe pointer A, +0x14 keyframe pointer B, +0x18 the fraction from A to B (float),
  +0x1c flags: 1 the moby's joint effects (+0x60), 2 its joint manipulators (+0x64)
  +0x20 the frame counter when answered
  +0x80 MASK: 128 bytes of 1 (every bone wanted)
  +0x100 POSE: the answer, the bones' matrices as the game makes them (0xf34e8: model space, 0x40 a bone)
  +0x2000 LOCAL: the local pose they were made from (after jak_interp, before effects and manipulators)
  +0x4000 RING: RING_COUNT records of 0x80: frame counter, hero state (+0x2084), place (+0x80, 3 floats), velocity
    (+0xe0, 3 floats, units a frame), moby +0x50..+0x53 (keyframe, next, blended from, animation), +0x54 the
    fraction, +0x68 / +0x6c the keyframe pointers, Jak's move and its frame (J_MOVE, J_T), the moby's
    forward row x and y (+0xc0, +0xc4: its drawn facing); +0x40 the buttons the pad holds (J_RAW_HELD), +0x44 the
    hero's ground speed (+0x194), +0x48 his target speed (+0x190), +0x4c his yaw (+0x98), +0x50 / +0x54 the
    controller's own velocity (J_VX, J_VY, units a frame), +0x58 its vertical speed (J_VZ), +0x5c the stick's length
    (+0x229c), +0x60 the spin angle, +0x64 the forward pose weight, +0x68 the pinned slot, +0x6c height over the ground
A request is answered the way 0xf9c58 poses a moby: 0xf3fe0 (bone count, joint tree, fraction, keyframes A and B)
interpolates the local pose, 0xf3b30 / 0xf3618 put on joint effects and manipulators (when asked), 0xf34e8 makes the
matrices (into 0xa4db40, copied to POSE). No moby field is written.
"""
MASK, POSE, LOCAL, RING, RING_COUNT, RECORD_SIZE = 0x80, 0x100, 0x2000, 0x4000, 512, 0x80
SIZE = RING + RECORD_SIZE * RING_COUNT
INTERPOLATE, JOINT_EFFECTS, MANIPULATORS, MATRICES = 0xF3FE0, 0xF3B30, 0xF3618, 0xF34E8


def block():
    b = bytearray(SIZE)
    b[MASK:MASK + 128] = bytes([1]) * 128
    return bytes(b)


CODE = """
jak_probe:
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x90(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 29, 0x80(1)
    lis 31, {PROBE_HA}
    addi 31, 31, {PROBE_LO}
    lis 30, {HERO_HA}
    addi 30, 30, {HERO_LO}
    lwz 29, 0x2080(30)              # the hero's moby
    cmpwi 29, 0
    beq jp_done
    lwz 4, 0x24(29)
    cmpwi 4, 0
    beq jp_done
    lwz 3, 8(31)                    # the log
    cmpwi 3, 0
    beq jp_request
    lwz 4, 0xc(31)
    andi. 5, 4, @RING_MASK@
    addi 4, 4, 1
    stw 4, 0xc(31)
    slwi 5, 5, 7
    addi 5, 5, @RING@
    add 5, 5, 31
    lis 6, {FRAME_COUNTER_HA}
    lwz 6, {FRAME_COUNTER_LO}(6)
    stw 6, 0(5)
    lwz 6, 0x2084(30)
    stw 6, 4(5)
    lwz 6, 0x80(30)
    stw 6, 8(5)
    lwz 6, 0x84(30)
    stw 6, 0xc(5)
    lwz 6, 0x88(30)
    stw 6, 0x10(5)
    lwz 6, 0xe0(30)
    stw 6, 0x14(5)
    lwz 6, 0xe4(30)
    stw 6, 0x18(5)
    lwz 6, 0xe8(30)
    stw 6, 0x1c(5)
    lwz 6, 0x50(29)
    stw 6, 0x20(5)
    lwz 6, 0x54(29)
    stw 6, 0x24(5)
    lwz 6, 0x68(29)
    stw 6, 0x28(5)
    lwz 6, 0x6c(29)
    stw 6, 0x2c(5)
    lis 7, {STATE_HA}
    addi 7, 7, {STATE_LO}
    lwz 6, @J_MOVE@(7)
    stw 6, 0x30(5)
    lwz 6, @J_T@(7)
    stw 6, 0x34(5)
    lwz 6, 0xc0(29)                 # (the moby's forward row x, y: its drawn facing, the air spin's turn
    stw 6, 0x38(5)                  #  included)
    lwz 6, 0xc4(29)
    stw 6, 0x3c(5)
    lwz 6, @J_RAW@(7)
    stw 6, 0x40(5)
    lwz 6, 0x194(30)
    stw 6, 0x44(5)
    lwz 6, 0x190(30)
    stw 6, 0x48(5)
    lwz 6, 0x98(30)
    stw 6, 0x4c(5)
    lwz 6, @J_VX@(7)
    stw 6, 0x50(5)
    lwz 6, @J_VY@(7)
    stw 6, 0x54(5)
    lwz 6, @J_VZ@(7)
    stw 6, 0x58(5)
    lwz 6, 0x229c(30)
    stw 6, 0x5c(5)
    lwz 6, {J_SPIN}(7)
    stw 6, 0x60(5)
    lwz 6, {J_FORWARD}(7)
    stw 6, 0x64(5)
    lwz 6, {J_PINNED}(7)
    stw 6, 0x68(5)
    lwz 6, 0x2dc(30)
    stw 6, 0x6c(5)
jp_request:
    lwz 3, 0(31)
    lwz 4, 4(31)
    cmpw 3, 4
    beq jp_done
    lwz 6, 0x10(31)
    lwz 7, 0x14(31)
    cmpwi 6, 0                      # (no keyframe: nothing to pose)
    beq jp_answered
    cmpwi 7, 0
    beq jp_answered
    lwz 4, 0x24(29)
    lbz 3, 8(4)                     # the model's bones
    lwz 5, 0x18(4)                  # its joint tree
    lfs 1, 0x18(31)
    ori 4, 3, 0
    bl jak_interp                   # (as the game's calls do: mods/jak jak_interp)
    stw 3, 0x88(1)                  # the local pose
    ori 4, 3, 0                     # (a copy of it: LOCAL)
    addi 3, 31, @LOCAL@
    lwz 5, 0x24(29)
    lbz 5, 8(5)
    slwi 5, 5, 6
    bl {COPY}
    lwz 5, 0x1c(31)
    andi. 5, 5, 1
    beq jp_no_effects
    lwz 3, 0x60(29)
    cmpwi 3, 0
    beq jp_no_effects
    lwz 4, 0x88(1)
    bl jak_effects                  # (as the game's calls do: mods/jak jak_effects)
jp_no_effects:
    lwz 5, 0x1c(31)
    andi. 5, 5, 2
    beq jp_no_manipulators
    lwz 3, 0x64(29)
    cmpwi 3, 0
    beq jp_no_manipulators
    lwz 4, 0x88(1)
    bl jak_manip                    # (as the game's calls do: mods/jak jak_manip)
jp_no_manipulators:
    lwz 3, 0x88(1)
    lwz 4, 0x24(29)
    lbz 4, 8(4)
    addi 5, 31, @MASK@
    bl @MATRICES@
    ori 4, 3, 0
    addi 3, 31, @POSE@
    lwz 5, 0x24(29)
    lbz 5, 8(5)
    slwi 5, 5, 6
    bl {COPY}
jp_answered:
    lis 6, {FRAME_COUNTER_HA}
    lwz 6, {FRAME_COUNTER_LO}(6)
    stw 6, 0x20(31)
    lwz 3, 0(31)
    stw 3, 4(31)
jp_done:
    ld 29, 0x80(1)
    ld 30, 0x78(1)
    ld 31, 0x70(1)
    addi 1, 1, 0x90
    ld 0, 0x10(1)
    mtlr 0
    blr
"""


def code(j_move, j_t, j_raw, j_vx, j_vy, j_vz):
    out = CODE
    for k, v in dict(RING_MASK=RING_COUNT - 1, RING=RING, MASK=MASK, POSE=POSE, LOCAL=LOCAL, J_MOVE=j_move, J_T=j_t, J_RAW=j_raw, J_VX=j_vx, J_VY=j_vy, J_VZ=j_vz,
                     INTERPOLATE=INTERPOLATE, JOINT_EFFECTS=JOINT_EFFECTS, MANIPULATORS=MANIPULATORS,
                     MATRICES=MATRICES).items():
        # game functions in decimal: build.py encodes those branches itself (and only to the module's constants)
        out = out.replace(f"@{k}@", str(v) if k in ("INTERPOLATE", "JOINT_EFFECTS", "MANIPULATORS", "MATRICES") else hex(v))
    return out
