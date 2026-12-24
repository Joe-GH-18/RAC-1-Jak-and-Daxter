"""Jak 1's character controller (the user, 2026-11-11: "the physics are not on point, it feels still totally like
ratchet and clank ... please fix the character controller to match the jak one").

RC1's own states still run (their animations, slopes, ledges, landings, the transition function), but while Jak is
on and no move of his runs, jak_control decides his motion after the game's update, the way Jak 1's target does
(OpenGOAL goal_src: logic-target.gc add-thrust / add-gravity, target.gc init-var-jump / mod-var-jump, surface-h.gc
*stone-surface* x *walk-mods* / *jump-mods* / *double-jump-mods*, gravity-h.gc):

  * His horizontal velocity is a vector of its own (J_VX, J_VY) that seeks the stick's target (the stick's length
    times the top speed, along the stick's heading +0x180) by at most a rate a frame: Jak 1's seek0 / seek90 /
    seek180 by the target's angle to his facing while slower than the target, and his friction (times
    max(1, speed / nonlin-fric-dist)) while faster. On the ground that is 0 to the run in 0.27 s and a stop in about
    5 frames (his speed halves each frame); in the air a third of it (seek x 0.3, friction x 0.2).
  * He faces his velocity on the ground. In the air his facing follows the stick at 100 degrees/s independently
    of velocity (do-rotations2, *jump-mods* turnvv). On the ground the velocity goes
    through BUILD_VELOCITY along that heading (slopes as the game does them); in the air it is written as it is.
  * The vertical speed in the air is his own (J_VZ): Jak 1's gravity (60 m/s^2) and fall cap (40 m/s). A jump
    started from the ground (states 7 and 9) or a double jump (0xe) is Jak 1's variable jump: launched at once (no
    crouch), and while Cross is held during its first 0.1 s the speed is set so he reaches a height that grows from
    the low one to the high one (Jak 1: jump 0.41 -> 2.8 m, double jump 0.4 -> 1.8 m above the take-off, after
    the collide offset). The double jump launches at the unadjusted 1 m minimum before mod-var-jump runs. RC1's own launch is switched off (its +0x42c / +0x430 / +0x488 / +0x48c are 0).
  * The double jump whenever Jak 1 allows it (Cross in a jump with the vertical speed between -15 and +3 m/s): the
    game is put in its state 0xe (RC1 enters it itself only in a narrow window). Cross never reaches the game in a
    jump.
  * The game's skid (state 3, when the stick is let go running or turned round) is not his: the walk goes on while
    his own stop runs.
  * A sudden upward change of the game's vertical speed (a spring, a launcher) is taken over; so is a sudden stop
    on the way up (a ceiling).

Scale: 0.57 RC1 units a meter (moves.py: Ratchet's run 5.7 units/s is Jak 1's 10 m/s). All numbers are pool
constants (TUNE values, SPEC 3.8), units a frame at 60 frames a second.
"""

M = 0.57                         # RC1 units a meter
FPS = 60.0

# State block words (mods/game.py STATE; the Jak mod's block runs to STATE_END)
J_CTRL_ON, J_CTRL_FRAME, J_VX, J_VY, J_VZ = 0x7C0, 0x7C4, 0x7C8, 0x7CC, 0x7D0
J_VJ_T, J_Z0, J_VJ_LO, J_VJ_HI, J_PREV_STATE = 0x7D4, 0x7D8, 0x7DC, 0x7E0, 0x7E4
J_GAME_VZ = 0x7E8                # the game's own vertical speed this frame, before jak_control (for tools)
J_VJ_ON = 0x7EC                  # the variable jump runs (Cross held since the take-off)
J_JUMP_KIND = 0x7F0              # the next jump from the ground (set by moves.py): 0 Jak 1's jump, 1 the crouch jump
                                 # (target-duck-high-jump), 2 the high jump after a roll jump (target-high-jump 'flip)
CONTROL_STATE_END = 0x7FC              # (+0x7f4, +0x7f8: moves.py J_ROLL_X, J_ROLL_Y)

VJ_FRAMES = 6                    # Jak 1: 0.1 s of the variable jump (f30 = 0..1 in steps of 1/6)
BUMP_AFTER = 8                   # the ceiling test waits for RC1's take-off frames to pass


def _m(v):
    return v * M


def _accel(units_per_s2):        # Jak 1's units (4096 = 1 m) a second a second -> RC1 units a frame a frame
    return units_per_s2 / 4096 * M / FPS / FPS


def _speed(units_per_s):         # Jak 1's units a second -> RC1 units a frame
    return units_per_s / 4096 * M / FPS


G = 60 * M / FPS / FPS           # gravity-h.gc GRAVITY_AMOUNT
STONE = dict(seek0=153600.0, seek90=153600.0, seek180=256000.0, fric=153600.0, nonlin=5120.0)
WALK = dict(seek=1.0, fric=1.0, top=40960.0)       # *walk-mods*
JUMP = dict(seek=0.3, fric=0.2, top=40960.0)       # *jump-mods*
DJUMP = dict(seek=0.3, fric=0.2, top=32768.0)      # *double-jump-mods*
HIGH = dict(seek=0.9, fric=0.3, top=26624.0)       # *high-jump-mods* (the crouch jump)
FLIP = dict(seek=0.9, fric=0.3, top=51200.0)       # *flip-jump-mods* (the high jump after a roll jump)
JATTACK = dict(seek=0.9, fric=0.2, top=24576.0)    # *jump-attack-mods* (the air spin kick: 6 m/s)


def _rates(mods):
    return [_accel(STONE["seek0"] * mods["seek"]), _accel(STONE["seek90"] * mods["seek"]),
            _accel(STONE["seek180"] * mods["seek"]), _accel(STONE["fric"] * mods["fric"])]


# Each mode: seek0, seek90, seek180, fric, top speed (a block of 5 floats, MODE_SIZE bytes apart)
MODES = [_rates(m) + [_speed(m["top"])] for m in (WALK, JUMP, DJUMP, HIGH, FLIP, JATTACK)]
MODE_SIZE = 20

CONTROL_POOL = dict(
    C_MODES=b"".join(__import__("struct").pack(">5f", *m) for m in MODES),
    C_NONLIN=_speed(STONE["nonlin"]), C_G=G, C_HALF_G=G / 2, C_TWO_G=2 * G, C_FALL_MAX=-40 * M / FPS,
    C_DZ=0.17, C_DZ_SCALE=1 / (1 - 0.17), C_EPS=0.0005, C_STOPPED=0.00001,
    C_JUMP_LO=_m(1.01 - 0.6), C_JUMP_HI=_m(3.5 - 0.7),          # target.gc init-var-jump (collide offset 0.7)
    C_AIR_TURN=18204.445 * (2 * 3.14159265 / 65536) / FPS,
    C_DJ_LAUNCH=(2 * G * _m(1.0)) ** 0.5 - G / 2,
    C_FORWARD_MIN=_speed(10240), C_FORWARD_SCALE=1 / _speed(20480), C_BLEND_STEP=1 / FPS,
    C_DJUMP_LO=_m(1.0 - 0.6), C_DJUMP_HI=_m(2.5 - 0.7),
    C_DUCK_LO=_m(5.0 - 0.6), C_DUCK_HI=_m(7.0 - 0.7),       # duck-jump-height, flip-jump-height (*TARGET-bank*)
    C_DJ_VZ_MAX=12288 / 4096 * M / FPS, C_DJ_VZ_MIN=-61440 / 4096 * M / FPS,   # target-jump's double-jump test
    C_KICK=3.0 / FPS, C_BUMP=0.03, C_LAND=0.05, C_VJ_STEP=1.0 / VJ_FRAMES,
    C_PI=3.14159265, C_HALF_PI=1.5707963,
    C_AT1=0.99997726, C_AT3=-0.33262347, C_AT5=0.19354346, C_AT7=-0.11643287, C_AT9=0.05265332, C_AT11=-0.01172120)

STATE_SKID = 3
AIR_STATES = (7, 9, 0xE, 6, 0x45)
JUMP_STATES = (7, 9)
STATE_DJUMP = 0xE

CONTROL_CODE = """
jak_control_pre:                    # before the game's update. r31 state, r30 hero, r29 pool
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x70(1)
    lwz 4, {J_MOVE}(31)
    cmpwi 4, 0
    bne jcp_out
    lwz 4, 0x2084(30)
    cmpwi 4, {STATE_WALK}           # walking with the stick let go: the game's skid test sees no speed (0x160)
    bne jcp_air
    bl jak_stick
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bgt jcp_out
    stfs 2, 0x160(30)
    b jcp_out
jcp_air:                            # Cross in a jump: the double jump only within Jak 1's vertical speeds
    cmpwi 4, 7
    beq jcp_dj
    cmpwi 4, 9
    bne jcp_out
jcp_dj:
    lwz 5, {J_JUMP_KIND}(31)       # high jumps and target-falling after a spin have no double jump
    cmpwi 5, 0
    bne jcp_mask
    lwz 5, {J_SPENT}(31)
    cmpwi 5, 0
    bne jcp_mask
    lwz 5, {J_PREV_STATE}(31)       # (the jump launched: jak_control has had a frame of it)
    cmpw 5, 4
    bne jcp_out
    lis 5, {PAD_HA}
    addi 5, 5, {PAD_LO}
    lwz 5, 0xa4(5)
    andi. 5, 5, {BTN_CROSS}
    beq jcp_out
    lfs 1, 0xe8(30)
    lfs 2, {P_C_DJ_VZ_MAX}(29)
    fcmpu 0, 1, 2
    bge jcp_mask
    lfs 2, {P_C_DJ_VZ_MIN}(29)
    fcmpu 0, 1, 2
    ble jcp_mask
    li 3, {BTN_CROSS}               # within them: the double jump, his own (RC1's state 0xe, entered here: the game's
    bl jak_mask                     # own test wants a frame window and flags of Ratchet's)
    li 3, {STATE_DJUMP}
    li 4, 0
    bl {HERO_SET_STATE}
    b jcp_out
jcp_mask:
    li 3, {BTN_CROSS}
    bl jak_mask
jcp_out:
    addi 1, 1, 0x70
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_stick:                          # -> f1 the stick's length past the dead zone, 0..1 (r30 hero, r29 pool)
    lfs 1, 0x1d20(30)
    lfs 2, 0x1d24(30)
    fmuls 1, 1, 1
    fmadds 1, 2, 2, 1
    fsqrts 1, 1
    lfs 2, {P_C_DZ}(29)
    fsubs 1, 1, 2
    lfs 2, {P_C_DZ_SCALE}(29)
    fmuls 1, 1, 2
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bge js_hi
    fmr 1, 2
    blr
js_hi:
    lfs 2, {P_ONE}(29)
    fcmpu 0, 1, 2
    blelr
    fmr 1, 2
    blr

jak_atan2:                          # (f1 y, f2 x) -> f1 the angle in radians, -pi..pi (r29 pool; f0-f5, r5)
    fabs 3, 1
    fabs 4, 2
    lfs 0, {P_ZERO}(29)
    li 5, 0
    fcmpu 0, 3, 4
    ble jat_div
    fmr 5, 3
    fmr 3, 4
    fmr 4, 5
    li 5, 1
jat_div:
    fcmpu 0, 4, 0
    beq jat_zero
    fdivs 3, 3, 4                   # a = min / max, 0..1
    fmuls 4, 3, 3
    lfs 5, {P_C_AT11}(29)
    lfs 0, {P_C_AT9}(29)
    fmadds 5, 5, 4, 0
    lfs 0, {P_C_AT7}(29)
    fmadds 5, 5, 4, 0
    lfs 0, {P_C_AT5}(29)
    fmadds 5, 5, 4, 0
    lfs 0, {P_C_AT3}(29)
    fmadds 5, 5, 4, 0
    lfs 0, {P_C_AT1}(29)
    fmadds 5, 5, 4, 0
    fmuls 3, 3, 5                   # atan(a)
    cmpwi 5, 0
    beq jat_x
    lfs 5, {P_C_HALF_PI}(29)
    fsubs 3, 5, 3
jat_x:
    lfs 0, {P_ZERO}(29)
    fcmpu 0, 2, 0
    bge jat_y
    lfs 5, {P_C_PI}(29)
    fsubs 3, 5, 3
jat_y:
    fcmpu 0, 1, 0
    bge jat_done
    fneg 3, 3
jat_done:
    fmr 1, 3
    blr
jat_zero:
    lfs 1, {P_ZERO}(29)
    blr

jak_vj_speed:                       # -> f1 the speed a frame that reaches lo + (hi - lo) t / VJ_FRAMES above the take-off
    lwz 4, {J_VJ_T}(31)             # (t = J_VJ_T), less what he has risen: sqrt(2 g h) + g / 2 (Jak 1's half frame)
    lis 5, 0x4330
    stw 5, 0x88(1)
    stw 4, 0x8c(1)
    lfd 2, 0x88(1)
    li 5, 0
    stw 5, 0x8c(1)
    lfd 3, 0x88(1)
    fsub 2, 2, 3
    frsp 2, 2
    lfs 1, {P_C_VJ_STEP}(29)
    fmuls 1, 1, 2
    lfs 2, {J_VJ_LO}(31)
    lfs 3, {J_VJ_HI}(31)
    fsubs 3, 3, 2
    fmadds 1, 3, 1, 2
    lfs 2, 0x88(30)
    lfs 3, {J_Z0}(31)
    fsubs 2, 2, 3
    fsubs 1, 1, 2
    lfs 0, {P_ZERO}(29)
    fcmpu 0, 1, 0
    bge jvs_sqrt
    fmr 1, 0
jvs_sqrt:
    lfs 2, {P_C_TWO_G}(29)
    fmuls 1, 1, 2
    fsqrts 1, 1
    lfs 2, {P_C_HALF_G}(29)
    fadds 1, 1, 2
    blr

jak_control:                        # after the game's update and Jak's moves. r31 state, r30 hero, r29 pool
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0xd0(1)
    stfd 31, 0xa0(1)
    stfd 30, 0xa8(1)
    stfd 29, 0xb0(1)
    stfd 28, 0xb8(1)
    std 28, 0xc0(1)
    std 27, 0xc8(1)
    std 26, 0x90(1)
    lfs 1, 0xe8(30)
    stfs 1, {J_GAME_VZ}(31)
    lwz 27, 0x2084(30)              # r27 the state, r28 the mode: 1 ground, 2 air, 0 not his
    li 28, 0
    lwz 4, {J_MOVE}(31)
    cmpwi 4, {MOVE_DUCKJUMP}        # (the crouch jump's flight is the controller's; its animation is moves.py's)
    beq jc_mode_states
    cmpwi 4, {MOVE_AIRSPIN}         # (the air spin kick's speed ahead is the controller's, its height moves.py's)
    beq jc_mode_states
    cmpwi 4, {MOVE_SPIN}            # the spin kick moves as Jak 1's *attack-mods* (the walk's rates and top speed: the
    bne jc_mode_none                # stick steers it, let go he stands), not RC1's swing lunge (2026-11-25)
    cmpwi 27, {STATE_SWING}
    beq jc_ground
jc_mode_none:
    cmpwi 4, 0
    bne jc_moded
jc_mode_states:
    cmpwi 27, 0
    beq jc_ground
    cmpwi 27, {STATE_WALK}
    beq jc_ground
    cmpwi 27, {STATE_SKID}
    beq jc_ground
#AIR_TESTS
    b jc_moded
jc_ground:
    li 28, 1
    b jc_moded
jc_air:
    li 28, 2
jc_moded:
    lis 5, {FRAME_COUNTER_HA}
    lwz 5, {FRAME_COUNTER_LO}(5)
    lwz 6, {J_CTRL_FRAME}(31)
    stw 5, {J_CTRL_FRAME}(31)
    cmpwi 28, 0
    bne jc_on
    li 4, 0
    stw 4, {J_CTRL_ON}(31)
    b jc_out
jc_on:
    addi 6, 6, 1
    lwz 4, {J_CTRL_ON}(31)
    cmpwi 4, 0
    beq jc_init
    cmpw 5, 6
    beq jc_cont
jc_init:                            # taken over (a level, a move over, a state of the game's): from what the game has
    li 4, 1
    stw 4, {J_CTRL_ON}(31)
    li 4, 0
    stw 4, {J_JUMP_T}(31)
    stw 4, {J_SPENT}(31)
    li 4, -1
    stw 4, {J_VJ_T}(31)
    li 4, 0
    stw 4, {J_VJ_ON}(31)
    lfs 1, 0x98(30)
    bl {COS}
    lfs 2, 0x194(30)
    fmuls 1, 1, 2
    stfs 1, {J_VX}(31)
    lfs 1, 0x98(30)
    bl {SIN}
    lfs 2, 0x194(30)
    fmuls 1, 1, 2
    stfs 1, {J_VY}(31)
    lfs 1, 0xe8(30)
    stfs 1, {J_VZ}(31)
    mr 4, 27                        # a jump state only counts as new when he is still at the ground
    cmpwi 28, 2
    bne jc_init_prev
    lfs 1, 0x2dc(30)
    lfs 2, {P_NEAR_GROUND}(29)
    fcmpu 0, 1, 2
    bgt jc_init_prev
    li 4, 0
jc_init_prev:
    stw 4, {J_PREV_STATE}(31)
    lfs 1, 0x98(30)
    stfs 1, {J_AIR_YAW}(31)
jc_cont:
    # ---- the horizontal velocity: J_V seeks the stick's target
    bl jak_stick
    fmr 31, 1                       # f31 = the stick, 0..1
    addi 26, 29, {P_C_MODES}        # r26 = the mode's rates
    cmpwi 28, 1
    beq jc_rates
    addi 26, 26, {MODE_SIZE}
    lwz 4, {J_MOVE}(31)
    cmpwi 4, {MOVE_AIRSPIN}
    bne jc_dj_rates
    addi 26, 26, 4 * {MODE_SIZE}
    b jc_rates
jc_dj_rates:
    lwz 4, {J_SPENT}(31)
    cmpwi 4, 0
    bne jc_rates                   # target-falling uses *jump-mods*, even out of a double jump
    cmpwi 27, {STATE_DJUMP}
    bne jc_kind_rates
    addi 26, 26, {MODE_SIZE}
    b jc_rates
jc_kind_rates:                      # the crouch jump and the flip jump: their own surfaces
    lwz 4, {J_JUMP_KIND}(31)
    cmpwi 4, 0
    beq jc_rates
    addi 26, 26, 2 * {MODE_SIZE}
    cmpwi 4, 1
    beq jc_rates
    addi 26, 26, {MODE_SIZE}
jc_rates:
    std 26, 0x98(1)
    lfs 1, 16(26)
    fmuls 31, 31, 1                 # f31 = |T|, the target speed
    lfs 1, 0x180(30)
    bl {COS}
    fmuls 1, 1, 31
    stfs 1, 0x70(1)                 # Tx
    lfs 1, 0x180(30)
    bl {SIN}
    fmuls 1, 1, 31
    stfs 1, 0x74(1)                 # Ty
    ld 26, 0x98(1)
    lfs 2, {J_VX}(31)
    lfs 3, {J_VY}(31)
    fmuls 1, 2, 2
    fmadds 1, 3, 3, 1
    fsqrts 30, 1                    # f30 = |V|
    fcmpu 0, 30, 31
    blt jc_seek
    lfs 1, {P_C_NONLIN}(29)         # friction: fric x max(1, |V| / nonlin)
    fdivs 1, 30, 1
    lfs 2, {P_ONE}(29)
    fcmpu 0, 1, 2
    bge jc_fric
    fmr 1, 2
jc_fric:
    lfs 2, 12(26)
    fmuls 29, 1, 2                  # f29 = the rate this frame
    b jc_step
jc_seek:                            # by the target's angle to his facing (c = cos): seek0 c + seek90 (1 - c), or
    lwz 3, 0x2080(30)               # seek180 |c| + seek90 (1 + c) behind him
    lfs 1, 0xc0(3)
    lfs 2, 0xc4(3)
    lfs 3, 0x70(1)
    lfs 4, 0x74(1)
    fmuls 1, 1, 3
    fmadds 1, 2, 4, 1
    fdivs 1, 1, 31                  # c (|T| > |V| >= 0)
    lfs 2, {P_ONE}(29)
    lfs 5, 4(26)                    # seek90
    lfs 0, {P_ZERO}(29)
    fcmpu 0, 1, 0
    blt jc_behind
    lfs 4, 0(26)                    # seek0
    fsubs 3, 2, 1
    fmuls 3, 3, 5
    fmadds 29, 1, 4, 3
    b jc_step
jc_behind:
    lfs 4, 8(26)                    # seek180
    fadds 3, 2, 1
    fmuls 3, 3, 5
    fneg 1, 1
    fmadds 29, 1, 4, 3
jc_step:                            # D = T - V, no longer than the rate; V += D
    lfs 1, 0x70(1)
    lfs 2, {J_VX}(31)
    fsubs 1, 1, 2
    lfs 3, 0x74(1)
    lfs 4, {J_VY}(31)
    fsubs 3, 3, 4
    fmuls 5, 1, 1
    fmadds 5, 3, 3, 5
    fsqrts 5, 5
    fcmpu 0, 5, 29
    ble jc_add
    fdivs 5, 29, 5
    fmuls 1, 1, 5
    fmuls 3, 3, 5
jc_add:
    fadds 2, 2, 1
    fadds 4, 4, 3
    stfs 2, {J_VX}(31)
    stfs 4, {J_VY}(31)
    fmuls 1, 2, 2
    fmadds 1, 4, 4, 1
    fsqrts 30, 1                    # f30 = |V| now
    cmpwi 28, 2
    bne jc_ground_face
    # In the air turn toward the stick, not the instantaneous velocity. Keep the last heading on release.
    lfs 1, {J_AIR_YAW}(31)
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 31, 2
    ble jc_air_faced
    fmr 2, 1
    lfs 1, 0x180(30)
    bl {ANGLE_DIFF}
    lfs 2, {P_C_AIR_TURN}(29)
    fcmpu 0, 1, 2
    ble jc_turn_min
    fmr 1, 2
jc_turn_min:
    fneg 2, 2
    fcmpu 0, 1, 2
    bge jc_turn_add
    fmr 1, 2
jc_turn_add:
    lfs 2, {J_AIR_YAW}(31)
    fadds 1, 1, 2
    lfs 2, {P_ZERO}(29)
    bl {ANGLE_DIFF}
jc_air_faced:
    stfs 1, 0x98(30)
    b jc_faced
jc_ground_face:
    lfs 1, {P_C_EPS}(29)            # he faces where he goes; standing, where the stick points
    fcmpu 0, 30, 1
    blt jc_face_stick
    fmr 1, 4
    bl jak_atan2
    stfs 1, 0x98(30)
    b jc_faced
jc_face_stick:
    lfs 1, {P_C_STOPPED}(29)
    fcmpu 0, 30, 1
    bge jc_faced
    lfs 1, {P_ZERO}(29)             # (all but stopped: stopped)
    stfs 1, {J_VX}(31)
    stfs 1, {J_VY}(31)
    fmr 30, 1
    fcmpu 0, 31, 1
    ble jc_faced
    lfs 1, 0x180(30)
    stfs 1, 0x98(30)
jc_faced:
    lfs 1, 0x98(30)
    stfs 1, {J_AIR_YAW}(31)
    stfs 30, 0x194(30)
    cmpwi 28, 1
    bne jc_air_move
    # ---- on the ground: along his heading at |V| (slopes the game's way); no skid
    lfs 1, {P_BIG}(29)
    bl {BUILD_VELOCITY}
    lfs 1, {J_GAME_VZ}(31)          # the game's own vertical speed (its push to the ground, the slope's)
    stfs 1, 0xe8(30)
    lfs 1, {P_ZERO}(29)
    stfs 1, {J_VZ}(31)
    li 4, -1
    stw 4, {J_VJ_T}(31)
    li 4, 0
    stw 4, {J_VJ_ON}(31)
    stw 4, {J_SPENT}(31)
    stw 4, {J_JUMP_KIND}(31)        # (on the ground the next jump is a plain one unless a move says otherwise)
    cmpwi 27, {STATE_SKID}
    bne jc_ctrl_done
    li 3, {STATE_WALK}
    li 4, 0
    bl {HERO_SET_STATE}
    b jc_ctrl_done
jc_air_move:
    lfs 1, {J_VX}(31)
    stfs 1, 0xe0(30)
    lfs 1, {J_VY}(31)
    stfs 1, 0xe4(30)
    lwz 4, {J_MOVE}(31)             # the air spin kick: its height is the move's; the fall after it goes on from there
    cmpwi 4, {MOVE_AIRSPIN}
    bne jc_air_vertical
    lfs 1, 0xe8(30)
    stfs 1, {J_VZ}(31)
    li 4, -1
    stw 4, {J_VJ_T}(31)
    li 4, 0
    stw 4, {J_VJ_ON}(31)
    b jc_ctrl_done
jc_air_vertical:
    # target-jump initializes the forward pose at 2.5..7.5 m/s. The double jump inherits this
    # weight and seeks the new value by seconds-per-frame, independent of the animation clock.
    lfs 1, {P_C_FORWARD_MIN}(29)
    fsubs 1, 30, 1
    lfs 2, {P_C_FORWARD_SCALE}(29)
    fmuls 1, 1, 2
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bge jc_forward_max
    fmr 1, 2
jc_forward_max:
    lfs 2, {P_ONE}(29)
    fcmpu 0, 1, 2
    ble jc_forward_seek
    fmr 1, 2
jc_forward_seek:
    lwz 4, {J_PREV_STATE}(31)
    cmpwi 4, 7
    beq jc_forward_step
    cmpwi 4, 9
    beq jc_forward_step
    cmpwi 4, {STATE_DJUMP}
    bne jc_forward_set
jc_forward_step:
    lfs 2, {J_FORWARD}(31)
    lfs 3, {P_C_BLEND_STEP}(29)
    fadds 4, 2, 3
    fcmpu 0, 1, 4
    ble jc_forward_down
    fmr 1, 4
jc_forward_down:
    fsubs 4, 2, 3
    fcmpu 0, 1, 4
    bge jc_forward_set
    fmr 1, 4
jc_forward_set:
    stfs 1, {J_FORWARD}(31)
    # ---- in the air: a new jump or double jump, else on with his own vertical speed
    lwz 4, {J_PREV_STATE}(31)
    cmpwi 27, {STATE_DJUMP}
    bne jc_jump_test
    cmpwi 4, {STATE_DJUMP}
    beq jc_vertical
    li 4, 1                         # start the double jump clock
    stw 4, {J_JUMP_T}(31)
    lfs 1, {P_C_DJUMP_LO}(29)
    lfs 2, {P_C_DJUMP_HI}(29)
    b jc_launch
jc_jump_test:
    cmpwi 27, 7
    beq jc_jump_state
    cmpwi 27, 9
    bne jc_vertical
jc_jump_state:
#PREV_GROUND_TESTS
jc_new_jump:
    lfs 1, {P_C_JUMP_LO}(29)
    lfs 2, {P_C_JUMP_HI}(29)
    lwz 4, {J_JUMP_KIND}(31)
    cmpwi 4, 0
    bne jc_high
    li 4, 1
    stw 4, {J_JUMP_T}(31)
    b jc_launch
jc_high:
    lfs 1, {P_C_DUCK_LO}(29)
    lfs 2, {P_C_DUCK_HI}(29)
jc_launch:                          # Jak 1's init-var-jump; the launch is for the low height
    stfs 1, {J_VJ_LO}(31)
    stfs 2, {J_VJ_HI}(31)
    lfs 3, 0x88(30)
    stfs 3, {J_Z0}(31)
    li 4, 0
    stw 4, {J_VJ_T}(31)
    li 4, 1
    stw 4, {J_VJ_ON}(31)
    lfs 0, {P_ZERO}(29)             # RC1's own launch off
    stfs 0, 0x42c(30)
    stfs 0, 0x430(30)
    stfs 0, 0x488(30)
    stfs 0, 0x48c(30)
    cmpwi 27, {STATE_DJUMP}        # target-double-jump skips mod-var-jump on its entry tick.
    bne jc_normal_launch
    lfs 1, {P_C_DJ_LAUNCH}(29)      # init-var-jump uses arg0 itself, then add-gravity
    stfs 1, {J_VZ}(31)
    b jc_write_vz
jc_normal_launch:
    bl jak_vj_speed
    lfs 2, {P_C_G}(29)              # (and this frame's gravity, as Jak 1's post does after init-var-jump / mod-var-jump:
    fsubs 1, 1, 2                   # without it every jump rose 8.6 % too high, 3.04 m for 2.8: the probe, 2026-11-24)
    stfs 1, {J_VZ}(31)
    b jc_write_vz
jc_vertical:
    lwz 4, {J_VJ_T}(31)             # frames since the take-off, counted to BUMP_AFTER
    cmpwi 4, 0
    blt jc_landing
    addi 4, 4, 1
    cmpwi 4, {BUMP_AFTER}
    ble jc_count
    li 4, -1
jc_count:
    stw 4, {J_VJ_T}(31)
    cmpwi 4, 0                      # (RC1's jump launches at the end of its take-off: not taken over)
    bge jc_var
jc_landing:
    cmpwi 27, 7                     # down from a jump: straight on standing or walking (Jak 1 has no landing pause;
    beq jc_land_test                # RC1's jump state would hold him in its landing)
    cmpwi 27, 9
    beq jc_land_test
    cmpwi 27, {STATE_DJUMP}
    bne jc_kick
jc_land_test:
    lfs 1, {J_VZ}(31)
    lfs 0, {P_ZERO}(29)
    fcmpu 0, 1, 0
    bgt jc_kick
    lfs 1, 0x2dc(30)
    lfs 2, {P_C_LAND}(29)
    fcmpu 0, 1, 2
    bgt jc_kick
    stfs 0, {J_VZ}(31)
    stfs 0, 0xe8(30)
    li 3, {STATE_IDLE}
    lfs 1, {P_C_STOPPED}(29)
    fcmpu 0, 30, 1
    ble jc_land_state
    li 3, {STATE_WALK}
jc_land_state:
    li 4, 0
    bl {HERO_SET_STATE}
    b jc_ctrl_done
jc_kick:
    lfs 1, {J_GAME_VZ}(31)          # the game's own change: a kick up is taken over (springs, launchers) ...
    lfs 2, {J_VZ}(31)
    fsubs 3, 1, 2
    lfs 4, {P_C_KICK}(29)
    fcmpu 0, 3, 4
    ble jc_bump
    stfs 1, {J_VZ}(31)
    li 4, 0
    stw 4, {J_VJ_ON}(31)
    b jc_write_vz
jc_bump:                            # ... and so is a stop on the way up (a ceiling), after the take-off frames
    lwz 4, {J_VJ_T}(31)
    cmpwi 4, 0
    bge jc_var
    lfs 0, {P_ZERO}(29)
    fcmpu 0, 2, 0
    ble jc_var
    lfs 4, {P_C_BUMP}(29)
    fneg 4, 4
    fcmpu 0, 3, 4
    bge jc_var
    stfs 1, {J_VZ}(31)
    li 4, 0
    stw 4, {J_VJ_ON}(31)
    b jc_write_vz
jc_var:                             # Jak 1's mod-var-jump: Cross held for 0.1 s, the height grows to the high one
    lwz 4, {J_VJ_ON}(31)
    cmpwi 4, 0
    beq jc_fall
    lwz 4, {J_VJ_T}(31)
    cmpwi 4, 0
    blt jc_vj_off
    cmpwi 4, {VJ_FRAMES}
    bgt jc_vj_off
    lwz 5, {J_RAW_HELD}(31)         # (the pad's own: a Cross kept from the game is still held)
    andi. 5, 5, {BTN_CROSS}
    beq jc_vj_off
    bl jak_vj_speed
    lfs 2, {P_C_G}(29)              # (this frame's gravity: add-gravity in Jak 1's post)
    fsubs 1, 1, 2
    stfs 1, {J_VZ}(31)
    b jc_write_vz
jc_vj_off:
    li 4, 0
    stw 4, {J_VJ_ON}(31)
jc_fall:                            # gravity, to the fall cap
    lfs 1, {J_VZ}(31)
    lfs 2, {P_C_G}(29)
    fsubs 1, 1, 2
    lfs 2, {P_C_FALL_MAX}(29)
    fcmpu 0, 1, 2
    bge jc_fall_set
    fmr 1, 2
jc_fall_set:
    stfs 1, {J_VZ}(31)
jc_write_vz:
    lfs 1, {J_VZ}(31)
    stfs 1, 0xe8(30)
jc_ctrl_done:
    stw 27, {J_PREV_STATE}(31)
jc_out:
    lfd 31, 0xa0(1)
    lfd 30, 0xa8(1)
    lfd 29, 0xb0(1)
    lfd 28, 0xb8(1)
    ld 28, 0xc0(1)
    ld 27, 0xc8(1)
    ld 26, 0x90(1)
    addi 1, 1, 0xd0
    ld 0, 0x10(1)
    mtlr 0
    blr
"""


def control_code():
    air = "\n".join(f"    cmpwi 27, {s:#x}\n    beq jc_air" for s in AIR_STATES)
    prev = "\n".join(f"    cmpwi 4, {s:#x}\n    beq jc_vertical" for s in AIR_STATES)
    code = CONTROL_CODE.replace("#AIR_TESTS", air.lstrip()).replace("#PREV_GROUND_TESTS", prev.lstrip())
    fields = dict(J_JUMP_KIND=J_JUMP_KIND, J_CTRL_ON=J_CTRL_ON, J_CTRL_FRAME=J_CTRL_FRAME, J_VX=J_VX, J_VY=J_VY, J_VZ=J_VZ, J_VJ_T=J_VJ_T,
                  J_Z0=J_Z0, J_VJ_LO=J_VJ_LO, J_VJ_HI=J_VJ_HI, J_PREV_STATE=J_PREV_STATE, J_GAME_VZ=J_GAME_VZ, J_VJ_ON=J_VJ_ON,
                  VJ_FRAMES=VJ_FRAMES, BUMP_AFTER=BUMP_AFTER, MODE_SIZE=MODE_SIZE, STATE_SKID=STATE_SKID,
                  STATE_DJUMP=STATE_DJUMP)
    for k, v in fields.items():
        code = code.replace("{" + k + "}", str(v))
    return code
