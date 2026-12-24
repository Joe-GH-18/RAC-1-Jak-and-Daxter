"""Jak's moves (SPEC 2.3): spin kick, air spin kick, roll, roll jump, punch, uppercut, dive, and his air control.

jak_update replaces bl HERO_UPDATE in HERO_MAIN (UPDATE_HOOK) while Jak is on:
  * jak_moves_pre (before the game's update): starts a move from the buttons pressed this frame and the hero's
    state, and keeps the buttons it uses from the game (held, pressed and the press history the game's moves
    read), so the game doesn't start its own move from the same press;
  * the roll runs in place of the game's update (jak_roll: the Charge Boots' way in the RC1 repo: speed and
    heading set, BUILD_VELOCITY, the height kept on the ground);
  * jak_moves_post (after it): the move's animation, its velocity changes and its hits.

Buttons as in Jak 1 (target.gc; the user, 2026-11-11: "you changed circle and square"): Circle spin kick, Square
punch, Square crouched uppercut, Square in the air the dive, Circle in the air the air spin kick, R1 running the
roll. Circle is Jak's only with the wrench in hand (with a weapon in hand it fires it).

Carriers: the punch is the game's own wrench swing (state 0x13, Square on the ground), with Jak's animation and a
hit of his own; the spin kick enters that state itself (Circle). The roll jump and uppercut enter the running jump
(state 9) and set its speeds; the air spin kick and the dive change the jump that is going on. Square in the air
never reaches the game while Jak is on (no hyper-strike, no buffered swing on landing). Between moves his motion
is Jak 1's (control.py).

Numbers: Jak keeps Ratchet's run (5.7 units/s); Jak 1's moves are scaled to it from their ratio to Jak 1's run
(10 m/s: goal_src target-util.gc, surface-h.gc): roll 11.5 -> about 1.6x, roll jump about 2.5x. All are TUNE
values (SPEC 3.8): the pool constants below, changeable live with tools/peek.py.
"""

MOVE_NONE, MOVE_SPIN, MOVE_AIRSPIN, MOVE_ROLL, MOVE_ROLLJUMP, MOVE_PUNCH, MOVE_UPPERCUT, MOVE_DIVE, MOVE_DIVE_LAND, \
    MOVE_FLIPJUMP, MOVE_DUCKJUMP = range(11)

# Jak 1's end animations (target-stance / target-duck-stance play them while he stands; the stick, a jump or an
# attack cuts them off): J_END_ANIM the slot (0 none), J_END_T its frame
J_END_ANIM, J_END_T = 0x4D8, 0x4DC
J_JUMP_KIND = 0x7F0                            # the controller's next jump (control.py): 0 jump, 1 duck, 2 flip
J_ROLL_X, J_ROLL_Y = 0x7F4, 0x7F8              # his place a frame ago while he rolls (the wall test)
# The two jump channels share the art clock. J_JUMP_T is 1 on entry, 0 when inactive.
J_JUMP_T, J_FORWARD, J_AIR_YAW, J_SPENT = 0x878, 0x87C, 0x880, 0x884
J_PINNED, J_JUMP_FRAME = 0x888, 0x88C
J_AIR_POSE = 0x890                  # pinned keyframes and fraction (+0x50..57), pointers (+0x68..6f)
# Buttons kept from the game: the pad is read several times a frame, and a held button whose held bit was cleared
# came back as a new press at the next read (the user's trace, 2026-11-15: R1 during the roll re-pressed every frame,
# RC1 crouched him out of it; Cross for the roll jump made RC1's own jump). jak_mask puts them into J_STICKY, and
# jak_pad keeps them from the game at every read until they are let go; J_RAW_HELD is what the pad really holds
# (the moves' "held" tests read it)
J_STICKY, J_RAW_HELD = 0x8C4, 0x8C8
PAD_PORTS, PAD_PORT_SIZE = 0x965540, 0x564     # the pad read (0x11e2d4) copies the first active port's block to PAD
J_SPIN_VZ, J_UP_Z0, J_ATTACK_END, J_SPIN_FROM = 0x8B0, 0x8B4, 0x8B8, 0x8BC   # the air spin kick's own vertical
                                               # speed; where the uppercut left the ground; the frame counter when
                                               # the last spin kick ended (Jak 1's last-attack-end-time, 0 none); the
                                               # move the air spin kick began from
ATTACK_TIMEOUT = 18                            # *TARGET-bank* attack-timeout 0.3 s (can-feet?)
J_SPIN, J_SPIN_END = 0x4FC, 0x8C0              # the air spin kick: the body's turn (radians, added to the drawn
                                               # yaw by jak_spin_rows), the frame its end animation began (0 not yet)
# Jak 1's air spin kick (target-attack-air): the spin animation loops until he would land within 0.5 s (or 1.7 s
# have passed), then its end; meanwhile the body turns 6 times a second (quat-for-control, 393216 a second) and
# gravity is half Jak's for 0.5 s, then back to his within about 0.5 s (seek at 245760 a second squared)
AIRSPIN_START = 14                             # attack-from-jump: 0.233 s
AIRSPIN_MAX = 102                              # 1.7 s
AIRSPIN_END_FRAMES, AIRSPIN_END_TURN = 18, 6   # attack-from-jump-end 0.3 s; the turn goes on to its artist frame 32
                                               # (base 26, step 4.5, speed 0.222: its 6th frame)
SPIN_RATE = 6 * 2 * 3.14159265 / 60

# State block words (mods/game.py STATE)
J_MOVE, J_T, J_AIR_USED, J_AFTER_ROLL = 0x480, 0x484, 0x488, 0x48C
J_HITS, HITS_MAX = 0x490, 8                    # the mobys this move has hit (once each)
HERO_KIND = 0x20A4                             # hero byte: 0 Ratchet, else Clank (1) or Giant Clank (2)
J_ANIM_ID, J_ANIM_T0 = 0x4E0, 0x4E4             # the animation the move put on and the frame counter then (jak_anim)
J_AIR_SPEED = 0x4E8                            # his ground speed a frame ago (float), for the momentum in the air
J_JUMP_BUF = 0x4EC                             # Cross was pressed during the roll: the roll jump at its end (Jak 1)
J_FLIP_LANDED = 0x4F4                          # frames left after a roll jump's landing for the high jump (Jak 1)
J_R1_HELD = 0x4F8                              # R1 was held when the roll masked it (this frame)
J_RISE_V = 0x4F0                               # the rise of a roll jump or uppercut (float a frame; 0 not launched,
                                               # < 0 over)

BTN_R1, BTN_TRIANGLE, BTN_CIRCLE, BTN_CROSS, BTN_SQUARE = 0x8, 0x10, 0x20, 0x40, 0x80
STATE_IDLE, STATE_WALK, STATE_SKID, STATE_CROUCH, STATE_JUMP, STATE_RUN_JUMP = 0, 2, 3, 4, 7, 9
STATE_SWING, STATE_FALL, STATE_FALLING = 0x13, 0x45, 6   # (6: falling, e.g. off a ledge; seen 2026-11-11)
WRENCH_CLASS = 0x47
SKIP_CLASSES = (0x47, 0x259, 0x25F, 0x260, 0x261, 0xC3, 0xAD, 0x509, 0x50A)   # his own gear

# Frames of each move (60 a second). The root motion moves (roll, punch, roll jump, uppercut) take their lengths from
# assets.root_motion() (Jak 1's align joint): roll 25, punch 21 + 1, wheel flip 39, uppercut 6 + 40.
ROLL_JUMP_WINDOW = 6                           # Jak 1's wheel-jump-post-window, 0.1 s
UPPERCUT_WIND = 6                              # target-attack-uppercut: keyframes 0 .. 2.9 at 0.489 before the jump
DUCK_WIND = 15                                 # target-duck-high-jump: keyframes 0 .. 3.75 at 0.25 before the jump
PUNCH_HELD_FROM = 3                            # Jak 1: Square let go after 0.05 s: the lunge slows (x PUNCH_RELEASE)
SPIN_HIT = (10, 18)                            # the frames a move hits in (two sweeps at most)
# The swing state (0x13, the carrier of the spin kick and the punch) ends when hero +0xaa8, the keyframe it is at,
# reaches the combo table's (0x72317c, 0x2c each, +0x20): 23 for the first swing, keyframes of Ratchet's. Jak's
# animations are shorter and wrap before, so his moves end the swing themselves after their animation (keyframes x 2).
SPIN_FRAMES, PUNCH_FRAMES = 24, 22
SWING_ROLL_FROM = 10                           # from this frame of a spin kick or punch R1 rolls (SPEC 2.3's chain; Jak 1
                                               # has none: its roll starts only from target-walk)
PUNCH_UPPER_FROM = 6                           # target-running-attack: Cross is the uppercut after 0.1 s (sooner once
                                               # Square is let go); the spin kick jumps from its first frame
FLIP_JUMP_WINDOW = 6                           # Jak 1's 0.1 s after a roll jump lands for the high jump
AIRSPIN_HIT = (6, 14)
# Each frame after HERO_MAIN the hero is put on his moby: place +0x10, turn +0x40 from hero +0x90, the rows +0xc0
# (what is drawn) copied from the hero's matrix (hero +0x00..+0x2f), then SPIN_ROWS (0xf31a8): 0x7d6d0 (from 0x954c8,
# the path seen running) and 0x81e38 (from 0x8c3d0), at SPIN_ROWS_SITES. jak_spin_rows turns the rows by J_SPIN after that call during the air spin kick. (Seen
# 2026-12-13, with counters: neither a turn of the root bone in jak_interp nor the moby's yaw at 0x91ba8 / the calls
# in 0x914e0 ever reach what is drawn of the hero.)
SPIN_ROWS_SITES, SPIN_ROWS = (0x7D7D0, 0x81F30), 0xF31A8
AI_RECORD = 0xFCCCC                            # (r3 moby) -> its AI record, 0 none (the RC1 repo's coop/combat.py)
PUNCH_LUNGE, PUNCH_HIT = 16, (9, 9)
PUNCH_TURN_FRAMES = 6                          # Jak 1: the punch turns to the stick for its first 0.1 s
ROLL_WALL_FROM = 4                             # from this frame of the roll a wall stops it


def _pack(values):
    return __import__("struct").pack(f">{len(values)}f", *(float(v) for v in values))


UPPERCUT_HIT = (8, 16)
FLOP_DOWN = 15                                 # flop-down: 7 keyframes at 0.467, then down at 60 m/s
FLOP_JUMP_FROM, FLOP_JUMP_TO = 4, 8            # the landing's artist frames 21..25: Cross held = the flop jump
# When a move ends, Ratchet's own animation is put back (the game's states expect his, and play on from his
# keyframes): his idle, run and jump.
ANIM_R_IDLE, ANIM_R_RUN, ANIM_R_JUMP, ANIM_R_LAND = 0, 4, 7, 12
DIVE_START = 16                                # frames Jak's animation is held (each < its length)
DAMAGE_DESC = 0x10581C     # (r3 desc, r4 source moby, r5 flags, f1 damage, r7 direction vec4): what the hyper-strike
                           # hands COLLECT (0xb01b4); with flags 0x10 COLLECT deals it to what can take it (0xb01f4)

# Jak 1's numbers (OpenGOAL goal_src: target-util.gc *TARGET-bank*, target.gc states, surface-h.gc, gravity-h.gc),
# checked against the game 2026-11-11 (NOTES "Moves against Jak 1"). Scale: Ratchet's run 5.7 units/s for Jak's
# 10 m/s, 0.57 units a meter (RC1's full jump, 2.05 units, is then Jak 1's 3.5 m). RC1's gravity is 29 units/s²,
# Jak 1's 60 m/s² is 34 units/s²: close; only the dive gets the difference (JAK_G_EXTRA). RC1's jumps keep RC1's.
#   roll jump: 3.52 m high, 17.3 m in its 0.65 s  -> 2.0 units high, 15 units/s ahead (10 units)
#   uppercut: 4..5.5 m high                         -> 2.6 units high (air 0.78 s: its animation is 0.75 s)
# Heights: jak_rise takes over the game's jump from its launch.
#   air spin kick, falling: up at 8.25 m/s          -> 4.7 (its own gravity is half Jak's: about RC1's)
#   dive: up at 7.2 m/s, then 60 m/s² to 60 m/s     -> 4.1, then Jak's gravity to 34 units/s
#   high jump (Cross within 0.1 s of a roll jump's landing): 5..7 m -> 3.4 units
#   roll: 11.5 m/s at its start (6.6 units/s): kept at 9 (SPEC 2.3; Jak 1's roll speed comes from its animation's
#   root motion, which the export does not carry)
# RC1's jump (seen frame by frame, 2026-11-11): the running jump (state 9) crouches about 5 frames, then launches
# with a vz of its own (about 8 units/s) and loses 0.008 a frame each frame (29 units/s²; Jak 1's is 34).
RC1_G = 0.008


def launch(peak):
    """The launch speed a frame that rises to peak under RC1's gravity (jak_rise)."""
    return (2 * RC1_G * peak) ** 0.5
MOVES_POOL = dict(
    HANG_VZ=33775.48 / 4096 * 0.57 / 60, AS_BLEND=4.5, JUMP_BLEND=3.0,
    JUMP_STEP_MAX=3.0, APEX_FRAME=20.0, TICKS_PER_FRAME=5.0,
    AS_K60=60.0, AS_INV2G=1 / 68.4, AS_HALFM=0.285, AS_G=34.2, AS_V0=0.1425, AS_INV60=1 / 60,
    AS_G_HALF=17.1 / 3600, AS_G_FULL=34.2 / 3600, AS_G_STEP=17.1 / 3600 / 30, AS_UPPER_MAX=5.5 * 0.57,
    AS_LOOKAHEAD=30.0, AS_TURN=SPIN_RATE, AS_HIT_R=2.2 * 0.57, AS_HIT_UP=1.6 * 0.57,
    AS_PI=3.14159265, AS_TWOPI=2 * 3.14159265, AS_SETTLE=0.2,
    HANG_MIN=-0.01, DIVE_MAX=-34.2 / 60, RC1_FALL_CAP=0.43, JAK_FALL_MAX=-22.8 / 60,
    RC1_G=RC1_G,
    JAK_G_EXTRA=(34.2 - 28.8) / 3600, FLIP_DECAY=0.9, PUNCH_RELEASE=0.8,   # target-wheel-flip, target-running-attack
    ROLL_TURN=30 * 3.14159265 / 180 / 60, HALF=0.5, UPPER_MIN_V=1.0 * 0.57 / 60,
    DIVE_VZ_MIN=-15 * 0.57 / 60, DIVE_VZ_MAX=6.5 * 0.57 / 60, DIVE_VZ_MAX_SLOW=5.4 * 0.57 / 60,
    DIVE_VZ_MAX_HIGH=18 * 0.57 / 60, FLOP_HOP=7.2 * 0.57 / 60, FLOP_AHEAD=10 * 0.57 / 60, FLOP_LAND=0.1,
    AIR_ACCEL_A=35.0 / 3600, AIR_ACCEL_B=20.0 / 3600, AIR_DRAG=1.5 / 3600,
    R_SPIN=2.0, R_AIRSPIN=2.0, R_PUNCH=1.3, R_UPPERCUT=1.6, R_DIVE=2.6, R_ROLL=1.0,
    D_SPIN=1.5, D_AIRSPIN=1.5, D_PUNCH=2.0, D_UPPERCUT=2.0, D_DIVE=2.0, D_CRATE=1.0,
    HIT_UP=1.4, HIT_FWD=1.4, ROLL_FWD=1.0, SEVEN=7.0, KNOCK=5627.9248, BIG=99999.0, BLEND=2.5, NEAR_GROUND=0.6, ZERO=0.0)


MOVES_CODE = """
jak_update:                         # replaces bl HERO_UPDATE in HERO_MAIN
    lis 11, {STATE_HA}
    addi 11, 11, {STATE_LO}
    lbz 12, {J_APPLIED}(11)
    cmpwi 12, 0
    beq ju_game_only
    lis 11, {HERO_HA}               # the hero is not Ratchet (+0x20a4: Clank, Giant Clank): the game's own, as
    addi 11, 11, {HERO_LO}          # Ratchet's (SPEC 2.2: Jak's moves stand down)
    lbz 12, {HERO_KIND}(11)
    cmpwi 12, 0
    beq ju_jak
ju_game_only:
    b {HERO_UPDATE}                 # Ratchet: the game's update, as before
ju_jak:
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0xc0(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    std 29, 0x80(1)
    std 28, 0x88(1)
    lis 31, {STATE_HA}
    addi 31, 31, {STATE_LO}
    lis 30, {HERO_HA}
    addi 30, 30, {HERO_LO}
    lis 29, {POOL_HA}
    addi 29, 29, {POOL_LO}
    bl jak_moves_pre
    bl jak_control_pre
    lwz 4, {J_MOVE}(31)
    cmpwi 4, {MOVE_ROLL}
    bne ju_game
    lwz 4, 0x2084(30)
    cmpwi 4, {STATE_IDLE}
    beq ju_roll
    cmpwi 4, {STATE_WALK}
    beq ju_roll
    cmpwi 4, {STATE_SKID}           # (the stick let go: RC1 skids; Jak 1's roll goes on whatever the stick does)
    bne ju_roll_over
    li 3, {STATE_WALK}
    li 4, 0
    bl {HERO_SET_STATE}
    b ju_roll
ju_roll_over:
    li 4, 0                         # the game took him into another state (a fall, a hit): the roll is over
    stw 4, {J_MOVE}(31)
ju_game:
    bl {HERO_UPDATE}
    b ju_post
ju_roll:
    bl jak_roll
ju_post:
    bl jak_moves_post
    bl jak_control
    bl jak_air_pose
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    ld 29, 0x80(1)
    ld 28, 0x88(1)
    addi 1, 1, 0xc0
    ld 0, 0x10(1)
    mtlr 0
    blr

# Pin the jump, double jump and the three air spin clips after RC1 has made its state and
# animation requests. Each has one sample per tick. RC1 still owns collision and the
# transition to other states, including the packs. Never pose over a non-air state.
jak_air_pose:
    li 4, 0
    stw 4, {J_PINNED}(31)
    lwz 4, {J_MOVE}(31)
    cmpwi 4, {MOVE_AIRSPIN}
    beq jap_spin
    cmpwi 4, 0
    bne jap_clear
    lwz 4, {J_JUMP_T}(31)
    cmpwi 4, 0
    beqlr
    lwz 5, 0x2084(30)
    cmpwi 5, 0xe
    beq jap_double
    cmpwi 5, 7
    beq jap_jump
    cmpwi 5, 9
    bne jap_clear
jap_jump:                           # target-jump: frames 0, 1, then seek frame 20 at the apex.
    li 3, {ANIM_DOUBLE_FWD}         # separate carrier so the second X always starts a new fade
    lfs 2, {P_ZERO}(29)
    cmpwi 4, 1
    beq jap_store
    lfs 2, {J_JUMP_FRAME}(31)
    lfs 3, {P_ONE}(29)
    cmpwi 4, 2
    beq jap_advance
    lfs 4, {P_APEX_FRAME}(29)
    fsubs 4, 4, 2                   # remaining art frames
    lfs 5, {P_ZERO}(29)
    fcmpu 0, 4, 5
    ble jap_advance
    lfs 6, 0xe8(30)
    lfs 7, {P_C_G}(29)
    fadds 6, 6, 7                   # velocity before gravity
    fcmpu 0, 6, 5
    ble jap_advance
    lfs 8, {P_TICKS_PER_FRAME}(29)
    fdivs 6, 6, 7
    fmuls 6, 6, 8
    fctidz 6, 6                     # time-to-apex, in 1/300 s ticks
    fcfid 6, 6
    fmr 3, 4
    fcmpu 0, 6, 8
    ble jap_limit
    fmuls 3, 4, 8
    fdivs 3, 3, 6
jap_limit:
    lfs 4, {P_JUMP_STEP_MAX}(29)    # seek at most three frames per tick
    fcmpu 0, 3, 4
    ble jap_advance
    fmr 3, 4
jap_advance:
    fadds 2, 2, 3
jap_store:
    stfs 2, {J_JUMP_FRAME}(31)
    lfs 3, {P_HALF}(29)
    fadds 2, 2, 3
    fctidz 2, 2
    stfd 2, 0x90(1)                 # jak_update's scratch space, big endian
    lwz 5, 0x94(1)
    b jap_jump_pose
jap_double:
    li 3, {ANIM_DOUBLE}
    addi 5, 4, 4                    # target-double-jump starts at frame 5 and advances normally
jap_jump_pose:
    addi 4, 4, 1
    stw 4, {J_JUMP_T}(31)
    mr 4, 5
    lfs 1, {P_JUMP_BLEND}(29)
    lis 5, {ANIM_TABLE_HA}
    addi 5, 5, {ANIM_TABLE_LO}
    lwz 5, 4 * ({ANIM_DOUBLE} - {FIRST_SLOT})(5)
    lbz 5, 0x10(5)
    addi 5, 5, -1
    cmpw 4, 5
    blt jap_frame
jap_loop:
    li 3, {ANIM_JUMP_LOOP}
    b jak_anim
jap_clear:
    li 4, 0
    stw 4, {J_JUMP_T}(31)
    blr
jap_spin:
    li 4, 0
    stw 4, {J_JUMP_T}(31)
    lwz 4, {J_T}(31)
    addi 4, 4, -1                   # state-time starts at zero
    li 3, {ANIM_AIRSPIN}
    lfs 1, {P_AS_BLEND}(29)
    cmpwi 4, {AIRSPIN_START}
    blt jap_frame
    lwz 5, {J_SPIN_END}(31)
    cmpwi 5, 0
    bne jap_end
    li 3, {ANIM_AIRSPIN_LOOP}
    addi 4, 4, -{AIRSPIN_START}
    b jap_frame
jap_end:
    li 3, {ANIM_AIRSPIN_END}
    addi 4, 4, 1
    subf 4, 5, 4
jap_frame:                          # r3 slot, r4 tick, f1 entry blend. Check the actual model before HERO_SET_ANIM.
    lwz 6, 0x2080(30)
    cmpwi 6, 0
    beqlr
    lwz 7, 0x24(6)
    cmpwi 7, 0
    beqlr
    slwi 8, 3, 2
    add 7, 7, 8
    lwz 7, 0x48(7)
    cmpwi 7, 0
    beqlr
    lbz 8, 0x10(7)
    cmpwi 8, 1
    blelr
    addi 8, 8, -1
    cmpwi 4, 0
    bltlr
    cmpwi 3, {ANIM_AIRSPIN_LOOP}    # num-func-loop! wraps at length - 1, no repeated endpoint
    bne jap_clamp
    divwu 9, 4, 8
    mullw 9, 9, 8
    subf 4, 9, 4
jap_clamp:
    cmpw 4, 8
    ble jap_slot
    mr 4, 8
jap_slot:
    lbz 8, 0x53(6)
    cmpw 8, 3
    beq jap_ready
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    stw 3, 0x70(1)
    stw 4, 0x74(1)
    stw 7, 0x78(1)
    bl {HERO_SET_ANIM}
    lwz 3, 0x70(1)
    lwz 4, 0x74(1)
    lwz 7, 0x78(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    lwz 6, 0x2080(30)
jap_ready:
    addi 7, 7, 0x1c
    slwi 8, 4, 2
    lwzx 9, 7, 8                    # the current pose
    mr 10, 9
    lfs 1, {P_ZERO}(29)
    cmpwi 3, {ANIM_DOUBLE}
    beq jap_channels
    cmpwi 3, {ANIM_DOUBLE_FWD}
    bne jap_spin_blend
jap_channels:
    lis 7, {ANIM_TABLE_HA}
    addi 7, 7, {ANIM_TABLE_LO}
    lwz 9, 4 * ({ANIM_DOUBLE} - {FIRST_SLOT})(7)
    addi 9, 9, 0x1c
    lwzx 9, 9, 8
    lwz 7, 4 * ({ANIM_DOUBLE_FWD} - {FIRST_SLOT})(7)
    addi 7, 7, 0x1c
    lwzx 10, 7, 8                   # same frame of jump-forward, blended by speed
    lfs 1, {J_FORWARD}(31)
    lwz 7, {J_JUMP_T}(31)
    cmpwi 7, 5
    bge jap_pin
    lfs 2, {P_HALF}(29)
    fcmpu 0, 1, 2
    bge jap_fade
    mr 10, 9
    b jap_fade
jap_spin_blend:
    cmpwi 3, {ANIM_AIRSPIN}         # only the entry fades. Loop and end continue the same channel.
    bne jap_pin
    cmpwi 4, 5
    bge jap_pin
jap_fade:
    lbz 8, 0x52(6)
    cmpwi 8, 0xff
    bne jap_pin
    stb 4, 0x51(6)
    stw 10, 0x6c(6)
    blr
jap_pin:
    stw 3, {J_PINNED}(31)
    # A fraction of exactly 1 tells HERO_STEP to advance even with the rate held at zero.
    lfs 2, {P_ONE}(29)
    fcmpu 0, 1, 2
    blt jap_write
    mr 9, 10
    lfs 1, {P_ZERO}(29)
jap_write:
    stb 3, 0x52(6)
    stb 4, 0x50(6)
    stb 4, 0x51(6)
    stw 9, 0x68(6)
    stw 10, 0x6c(6)
    stfs 1, 0x54(6)
    ld 8, 0x50(6)
    std 8, {J_AIR_POSE}(31)
    ld 8, 0x68(6)
    std 8, {J_AIR_POSE} + 8(31)
    blr

jak_is_air:                         # (r3 state) -> r3 1 in the air (6 falling, 7, 9..0x12, 0x45)
    cmpwi 3, {STATE_JUMP}
    beq jia_yes
    cmpwi 3, {STATE_FALLING}
    beq jia_yes
    cmpwi 3, {STATE_FALL}
    beq jia_yes
    cmpwi 3, 9
    blt jia_no
    cmpwi 3, 0x12
    bgt jia_no
jia_yes:
    li 3, 1
    blr
jia_no:
    li 3, 0
    blr

jak_mask:                           # (r3 buttons) kept from the game until they are let go (J_STICKY)
    lis 7, {STATE_HA}
    addi 7, 7, {STATE_LO}
    lwz 8, {J_RAW_HELD}(7)          # (only buttons held now: masking one not pressed must not swallow its next press)
    and 8, 8, 3
    lwz 9, {J_STICKY}(7)
    or 8, 8, 9
    stw 8, {J_STICKY}(7)
jak_clear:                          # (r3 buttons) out of PAD's sets and the press history (r5..r6, ctr). Each set is
    lis 5, {PAD_HA}                 # held, pressed, released (+8) and +0xc (on while held after the first read): the
    addi 5, 5, {PAD_LO}             # release of a button kept from the game must not reach it either (2026-11-25: Cross
    lwz 6, 0xa0(5)                  # tapped during the roll was RC1's running jump at its release)
    andc 6, 6, 3
    stw 6, 0xa0(5)
    lwz 6, 0xa4(5)
    andc 6, 6, 3
    stw 6, 0xa4(5)
    lwz 6, 0xa8(5)
    andc 6, 6, 3
    stw 6, 0xa8(5)
    lwz 6, 0xac(5)
    andc 6, 6, 3
    stw 6, 0xac(5)
    lwz 6, 0xb0(5)
    andc 6, 6, 3
    stw 6, 0xb0(5)
    lwz 6, 0xb4(5)
    andc 6, 6, 3
    stw 6, 0xb4(5)
    lwz 6, 0xb8(5)
    andc 6, 6, 3
    stw 6, 0xb8(5)
    lwz 6, 0xbc(5)
    andc 6, 6, 3
    stw 6, 0xbc(5)
    lwz 6, 0xc0(5)
    andc 6, 6, 3
    stw 6, 0xc0(5)
    lwz 6, 0xc4(5)
    andc 6, 6, 3
    stw 6, 0xc4(5)
    lwz 6, 0xc8(5)
    andc 6, 6, 3
    stw 6, 0xc8(5)
    addi 5, 5, 0xe0
    li 6, 30
    mtctr 6
jm_history:
    lwz 6, 0(5)
    andc 6, 6, 3
    stw 6, 0(5)
    addi 5, 5, 4
    bdnz jm_history
                                    # and the press history of the pad ports PAD is copied from at every read
                                    # (PAD_PORTS, 4 x PAD_PORT_SIZE): else once let go the next copy brought the press
                                    # back, and RC1 took it as a buffered one (2026-11-25: Cross tapped in the roll
                                    # was RC1's running jump at its release)
    lis 5, 0x96
    ori 5, 5, 0x5620
    li 6, 30
    mtctr 6
jm_port0:
    lwz 6, 0(5)
    andc 6, 6, 3
    stw 6, 0(5)
    addi 5, 5, 4
    bdnz jm_port0
    lis 5, 0x96
    ori 5, 5, 0x5b84
    li 6, 30
    mtctr 6
jm_port1:
    lwz 6, 0(5)
    andc 6, 6, 3
    stw 6, 0(5)
    addi 5, 5, 4
    bdnz jm_port1
    lis 5, 0x96
    ori 5, 5, 0x60e8
    li 6, 30
    mtctr 6
jm_port2:
    lwz 6, 0(5)
    andc 6, 6, 3
    stw 6, 0(5)
    addi 5, 5, 4
    bdnz jm_port2
    lis 5, 0x96
    ori 5, 5, 0x664c
    li 6, 30
    mtctr 6
jm_port3:
    lwz 6, 0(5)
    andc 6, 6, 3
    stw 6, 0(5)
    addi 5, 5, 4
    bdnz jm_port3
    blr

jak_wrench_in_hand:                 # -> r3 1 when the wrench is in his hand (Circle is his then, not a weapon's)
    lis 3, {HERO_HA}
    addi 3, 3, {HERO_LO}
    lwz 3, {SLOTS}(3)
    cmpwi 3, 0
    beq jwh_no
    lhz 3, 0xa6(3)
    cmpwi 3, {WRENCH_CLASS}
    bne jwh_no
    li 3, 1
    blr
jwh_no:
    li 3, 0
    blr

jak_start:                          # (r3 move) the move begins: its timer and its hits cleared, its sound asked for
    lis 5, {STATE_HA}               # (sounds.py jak_sound_frame plays it: J_SND_PEND the move + 1)
    addi 5, 5, {STATE_LO}
    stw 3, {J_MOVE}(5)
    addi 4, 3, 1
    stw 4, {J_SND_PEND}(5)
    li 4, -1
    stw 4, {J_ANIM_ID}(5)
    li 4, 0
    stw 4, {J_RISE_V}(5)
    stw 4, {J_T}(5)
    stw 4, {J_END_ANIM}(5)          # (a move cuts the end animation of the last one off)
    stw 4, {J_SPIN}(5)
    stw 4, {J_SPIN_END}(5)
    addi 5, 5, {J_HITS} - 4
    li 6, {HITS_MAX}
    mtctr 6
jst_clear:
    stwu 4, 4(5)
    bdnz jst_clear
    blr

jak_anim:                           # (r3 animation) on him unless it is on already. The move's own animation that the
    mflr 0                          # game switched away (its states set Ratchet's, e.g. at the top of a jump) comes
    std 0, 0x10(1)                  # back at the keyframe the move is at, not from the start
    stdu 1, -0x70(1)
    lis 6, {HERO_HA}
    addi 6, 6, {HERO_LO}
    lwz 6, 0x2080(6)
    lbz 4, 0x53(6)
    cmpw 4, 3
    beq jan_sync
    lis 5, {STATE_HA}
    addi 5, 5, {STATE_LO}
    li 4, 0
    lwz 7, {J_ANIM_ID}(5)
    cmpw 7, 3
    bne jan_new
    cmpwi 3, {FIRST_SLOT}
    blt jan_set
    lis 7, {FRAME_COUNTER_HA}       # keyframe (frames since it was put on) / 2 (Jak's play 0.5 a frame), within
    lwz 7, {FRAME_COUNTER_LO}(7)    # the count
    lwz 8, {J_ANIM_T0}(5)
    subf 7, 8, 7
    srawi 7, 7, 1
    lwz 8, 0x24(6)
    slwi 9, 3, 2
    add 8, 8, 9
    lwz 8, 0x48(8)
    lbz 8, 0x10(8)
    cmpwi 8, 0
    beq jan_set
    divwu 9, 7, 8
    mullw 9, 9, 8
    subf 4, 9, 7
    b jan_set
jan_new:
    stw 3, {J_ANIM_ID}(5)
    lis 7, {FRAME_COUNTER_HA}       # (the game's frame counter: the moves count J_T from different frames)
    lwz 7, {FRAME_COUNTER_LO}(7)
    stw 7, {J_ANIM_T0}(5)
jan_set:
    lis 5, {POOL_HA}
    addi 5, 5, {POOL_LO}
    lfs 1, {P_BLEND}(5)
    bl {HERO_SET_ANIM}
jan_out:
    addi 1, 1, 0x70
    ld 0, 0x10(1)
    mtlr 0
    blr
jan_sync:                           # on already. Jak 1 plays a move's animation from its first tick at its art speed
    cmpwi 3, {FIRST_SLOT}           # (0.5 of these keyframes a frame), on through its fade-in (ja-channel-push!).
    blt jan_out                     # RC1's hero_set_anim fades from a snapshot of the last pose to one keyframe held
    lis 5, {STATE_HA}               # still (+0x51), then starts the animation: 4 frames late (seen with the probe,
    addi 5, 5, {STATE_LO}           # 2026-11-24). So the move's own animation is pinned to Jak 1's clock every frame:
    lwz 7, {J_ANIM_ID}(5)           # (frames since it went on) / 2 keyframes, within one round of it; while it fades
    cmpw 7, 3                       # in, the keyframe it fades to moves on with that clock
    bne jan_out
    lis 7, {FRAME_COUNTER_HA}
    lwz 7, {FRAME_COUNTER_LO}(7)
    lwz 8, {J_ANIM_T0}(5)
    subf 7, 8, 7                    # half keyframes since it went on (frames)
    cmpwi 7, 0
    blt jan_out
    lwz 10, 0x24(6)
    slwi 9, 3, 2
    add 10, 10, 9
    lwz 10, 0x48(10)                # the animation
    cmpwi 10, 0
    beq jan_out
    lbz 8, 0x10(10)                 # its keyframes
    cmpwi 8, 0
    beq jan_out
    slwi 9, 8, 1
    cmpwi 3, {ANIM_JUMP_LOOP}       # Jak 1's loops (loop!) go round; the others (seek!) stop on their last frame
    beq jan_round
    cmpwi 3, {ANIM_DIVE_LOOP}
    beq jan_round
    addi 11, 9, -2
    cmpw 7, 11
    ble jan_kf
    ori 7, 11, 0                    # (the last keyframe, its next the same)
    srawi 4, 7, 1
    ori 11, 4, 0
    b jan_next
jan_round:
    divwu 11, 7, 9
    mullw 11, 11, 9
    subf 7, 11, 7                   # within one round
jan_kf:
    srawi 4, 7, 1                   # r4 the keyframe, r11 the next (the game loops them)
    addi 11, 4, 1
    cmpw 11, 8
    blt jan_next
    li 11, 0
jan_next:
    addi 12, 10, 0x1c               # the frame pointers
    lbz 9, 0x52(6)
    cmpw 9, 3
    beq jan_pin
    cmpwi 9, 0xff                   # fading in: the keyframe it fades to
    bne jan_out
    stb 4, 0x51(6)
    slwi 9, 4, 2
    lwzx 9, 12, 9
    stw 9, 0x6c(6)
    b jan_out
jan_pin:
    stb 4, 0x50(6)
    stb 11, 0x51(6)
    slwi 9, 4, 2
    lwzx 9, 12, 9
    stw 9, 0x68(6)
    slwi 9, 11, 2
    lwzx 9, 12, 9
    stw 9, 0x6c(6)
    lis 5, {POOL_HA}
    addi 5, 5, {POOL_LO}
    lfs 1, {P_ZERO}(5)
    andi. 7, 7, 1
    beq jan_frac
    lfs 1, {P_HALF}(5)
jan_frac:
    stfs 1, 0x54(6)
    b jan_out

jak_moves_pre:                      # r31 state, r30 hero, r29 pool
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    std 27, 0x70(1)
    std 26, 0x78(1)
    lis 27, {PAD_HA}
    addi 27, 27, {PAD_LO}
    lwz 27, 0xa4(27)                # r27 = pressed this frame
    lwz 26, 0x2084(30)              # r26 = the hero's state
    lwz 4, {J_MOVE}(31)             # rolling: R1 held never reaches the game (it would crouch); whether it is
    cmpwi 4, {MOVE_ROLL}            # held is kept in J_R1_HELD for the roll's end
    bne jmp_state
    lwz 4, {J_RAW_HELD}(31)
    andi. 4, 4, {BTN_R1}
    stw 4, {J_R1_HELD}(31)
    li 3, {BTN_R1} | {BTN_CIRCLE} | {BTN_SQUARE}   # (Jak 1's target-wheel takes no attack: nor does the game)
    bl jak_mask
jmp_state:
    mr 3, 26
    bl jak_is_air
    cmpwi 3, 0
    beq jmp_ground
                                    # --- in the air
    lwz 4, {J_MOVE}(31)             # (the flop landing's spring lifts him: its own buttons still, as on the ground)
    cmpwi 4, {MOVE_DIVE_LAND}
    beq jmp_ground_on
    li 4, 1                         # (J_AIR_USED: he was in the air: the landing clears the attack timeout)
    stw 4, {J_AIR_USED}(31)
    li 3, {BTN_SQUARE}              # Square never reaches the game in the air (no hyper-strike, no buffered swing)
    and. 4, 27, 3
    bl jak_mask
    lwz 4, {J_MOVE}(31)
    cmpwi 4, {MOVE_AIRSPIN}         # (target-attack-air takes no button: no double jump, dive or second spin)
    beq jmp_air_take
    cmpwi 4, {MOVE_DIVE}
    bne jmp_air_flip
jmp_air_take:
    li 3, {BTN_CROSS} | {BTN_CIRCLE}   # (the flop takes nothing: no double jump under it)
    bl jak_mask
    b jmp_out
jmp_air_flip:
    cmpwi 4, {MOVE_ROLLJUMP}        # the wheel flip (target-wheel-flip): no double jump, no dive, the air spin kick
    bne jmp_air_duck                # only once its animation is over (jump-loop)
    li 3, {BTN_CROSS}
    bl jak_mask
    lwz 4, {J_T}(31)
    cmpwi 4, {FLIP_TICKS}
    bge jmp_air_spin
    li 3, {BTN_CIRCLE}
    bl jak_mask
    b jmp_out
jmp_air_duck:                       # the crouch jump (target-high-jump): no double jump; the dive and the air spin kick
    cmpwi 4, {MOVE_DUCKJUMP}        # (target-falling-trans) as from any jump
    beq jmp_duck_mask
    lwz 4, {J_SPENT}(31)
    cmpwi 4, 0
    bne jmp_air_spin                # target-falling after the spin: Circle only
    cmpwi 26, {STATE_FALLING}
    beq jmp_air_spin
    b jmp_air_dive
jmp_duck_mask:
    li 3, {BTN_CROSS}
    bl jak_mask
jmp_air_dive:
    andi. 4, 27, {BTN_SQUARE}       # Square: the dive (Jak 1's flop), within Jak 1's vertical speeds (target-jump,
    beq jmp_air_spin                # target-double-jump, target-attack-uppercut: -15 m/s .. +6.5, +5.4 in the
    lfs 1, 0xe8(30)                 # double jump and the uppercut)
    lfs 2, {P_DIVE_VZ_MIN}(29)
    fcmpu 0, 1, 2
    ble jmp_air_spin
    lfs 2, {P_DIVE_VZ_MAX}(29)
    lwz 4, {J_MOVE}(31)             # (target-high-jump: up to +18 m/s; the crouch jump and the flip jump are his)
    cmpwi 4, {MOVE_DUCKJUMP}
    beq jmp_dive_high
    lwz 4, {J_JUMP_KIND}(31)
    cmpwi 4, 0
    beq jmp_dive_dj
jmp_dive_high:
    lfs 2, {P_DIVE_VZ_MAX_HIGH}(29)
    b jmp_dive_vz
jmp_dive_dj:
    cmpwi 26, 0xe
    beq jmp_dive_slow
    lwz 4, {J_MOVE}(31)
    cmpwi 4, {MOVE_UPPERCUT}
    bne jmp_dive_vz
    lwz 4, {J_T}(31)                # (the uppercut: not on the ground before its jump)
    cmpwi 4, {UPPERCUT_WIND}
    ble jmp_air_spin
jmp_dive_slow:
    lfs 2, {P_DIVE_VZ_MAX_SLOW}(29)
jmp_dive_vz:
    fcmpu 0, 1, 2
    bge jmp_air_spin
    li 3, {MOVE_DIVE}
    bl jak_start
    li 3, {ANIM_DIVE}
    bl jak_anim
    lfs 1, {P_ZERO}(29)             # target-flop's entry: RC1's jump stops rising, a hop up at 7.2 m/s, and with the
    stfs 1, 0x42c(30)               # stick let go no speed ahead (set-forward-vel 0)
    stfs 1, 0x430(30)
    stfs 1, 0x488(30)
    stfs 1, 0x48c(30)
    lfs 1, {P_FLOP_HOP}(29)
    stfs 1, 0xe8(30)
    stfs 1, {J_SPIN_VZ}(31)         # (its own vertical speed from here: jmo_dive)
    bl jak_stick
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bgt jmp_out
    lfs 1, {P_ZERO}(29)
    bl jak_air_vel
    b jmp_out
jmp_air_spin:
    andi. 4, 27, {BTN_CIRCLE}       # Circle with the wrench in hand: the air spin kick whenever can-feet? lets it (0.3 s
    beq jmp_out                     # after the last spin kick ended; landing clears that)
    bl jak_wrench_in_hand
    cmpwi 3, 0
    beq jmp_out
    li 3, {BTN_CIRCLE}
    bl jak_mask
    bl jak_can_feet
    cmpwi 3, 0
    beq jmp_out
    lwz 4, {J_MOVE}(31)             # the uppercut: from its 12th artist frame (target-attack-uppercut-jump)
    cmpwi 4, {MOVE_UPPERCUT}
    bne jmp_air_spin_go
    lwz 4, {J_T}(31)
    cmpwi 4, {UPPERCUT_SPIN_FROM}
    blt jmp_out
jmp_air_spin_go:
    lwz 4, {J_MOVE}(31)
    stw 4, {J_SPIN_FROM}(31)
    li 3, {MOVE_AIRSPIN}
    bl jak_start
    lfs 1, 0xe8(30)                 # target-attack-air's lift: falling, up at 8.25 m/s; rising, to 0.5 m above where
    lfs 2, {P_ZERO}(29)             # the jump would have peaked: 0.25 + sqrt(g (h + 0.5)) m/s, h = v^2 / 2g (from the
    fcmpu 0, 1, 2                   # uppercut: h = 5.5 m less what he has risen); with half gravity it rises h + 0.5 m
    bgt jmp_airspin_rise
    lfs 2, {P_HANG_VZ}(29)
    stfs 2, 0xe8(30)
    stfs 2, {J_SPIN_VZ}(31)
    b jmp_airspin_anim
jmp_airspin_rise:
    lwz 4, {J_SPIN_FROM}(31)
    cmpwi 4, {MOVE_UPPERCUT}
    bne jmp_airspin_h
    lfs 1, 0x88(30)                 # (attack-jump-height-max 5.5 m = 3.135 units, less the rise; at least 0)
    lfs 2, {J_UP_Z0}(31)
    fsubs 1, 1, 2
    lfs 2, {P_AS_UPPER_MAX}(29)
    fsubs 1, 2, 1
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bge jmp_airspin_hm
    fmr 1, 2
    b jmp_airspin_hm
jmp_airspin_h:
    lfs 2, {P_AS_K60}(29)           # (units a second: Jak's g 34.2, 0.5 m = 0.285)
    fmuls 1, 1, 2
    fmuls 1, 1, 1
    lfs 2, {P_AS_INV2G}(29)
    fmuls 1, 1, 2
jmp_airspin_hm:
    lfs 2, {P_AS_HALFM}(29)
    fadds 1, 1, 2
    lfs 2, {P_AS_G}(29)
    fmuls 1, 1, 2
    fsqrts 1, 1
    lfs 2, {P_AS_V0}(29)
    fadds 1, 1, 2
    lfs 2, {P_AS_INV60}(29)
    fmuls 1, 1, 2
    stfs 1, 0xe8(30)
    stfs 1, {J_SPIN_VZ}(31)
jmp_airspin_anim:
    li 3, {BTN_CROSS}               # RC1 must not double jump during the entry frame either
    bl jak_mask
    b jmp_out
jmp_ground:                         # --- on the ground
    lwz 4, {J_AIR_USED}(31)         # (just landed: target-hit-ground clears last-attack-end-time)
    cmpwi 4, 0
    beq jmp_ground_on
    li 4, 0
    stw 4, {J_AIR_USED}(31)
    stw 4, {J_SPENT}(31)
    stw 4, {J_ATTACK_END}(31)
jmp_ground_on:
    lwz 4, {J_MOVE}(31)             # the flop's landing (target-flop-hit-ground): nothing reaches the game; Circle
    cmpwi 4, {MOVE_DIVE_LAND}       # spins him up out of it, Cross held in its window is the flop jump (5..7 m)
    bne jmp_flip_landed
    li 3, {BTN_CROSS} | {BTN_SQUARE} | {BTN_CIRCLE} | {BTN_R1}
    andi. 4, 27, {BTN_CIRCLE}
    beq jmp_land_jump
    bl jak_wrench_in_hand
    cmpwi 3, 0
    li 3, {BTN_CROSS} | {BTN_SQUARE} | {BTN_CIRCLE} | {BTN_R1}
    beq jmp_land_jump
    bl jak_mask
    li 3, {STATE_JUMP}
    li 4, 0
    bl {HERO_SET_STATE}
    li 3, {MOVE_AIRSPIN}
    bl jak_start
    lfs 1, {P_HANG_VZ}(29)          # (target-attack-air 'flop: up at 8.25 m/s)
    stfs 1, 0xe8(30)
    stfs 1, {J_SPIN_VZ}(31)
    b jmp_out
jmp_land_jump:
    lwz 4, {J_T}(31)
    cmpwi 4, {FLOP_JUMP_FROM}
    blt jmp_land_mask
    cmpwi 4, {FLOP_JUMP_TO}
    bgt jmp_land_mask
    lwz 4, {J_RAW_HELD}(31)
    andi. 4, 4, {BTN_CROSS}
    beq jmp_land_mask
    li 4, 1                         # (Cross is left to the game this frame: the controller's jump reads it held)
    stw 4, {J_JUMP_KIND}(31)
    li 4, 0
    stw 4, {J_MOVE}(31)
    li 3, {STATE_JUMP}
    li 4, 0
    bl {HERO_SET_STATE}
    li 3, {ANIM_R_JUMP}             # (Jak's jump, in Ratchet's slot)
    bl jak_anim
    b jmp_out
jmp_land_mask:
    bl jak_mask
    b jmp_out
jmp_flip_landed:
    lwz 4, {J_FLIP_LANDED}(31)      # Cross just after a roll jump's landing: Jak 1's high jump (flip-jump-height)
    cmpwi 4, 0
    ble jmp_swing
    addi 4, 4, -1
    stw 4, {J_FLIP_LANDED}(31)
    andi. 4, 27, {BTN_CROSS}
    beq jmp_swing
    li 3, {BTN_CROSS}
    bl jak_mask
    li 4, 0
    stw 4, {J_FLIP_LANDED}(31)
    li 4, 2                         # Jak 1's controller makes it: flip-jump-height 5..7 m, *flip-jump-mods*
    stw 4, {J_JUMP_KIND}(31)
    li 4, 0                         # (no end animation over it)
    stw 4, {J_END_ANIM}(31)
    li 3, {STATE_JUMP}
    li 4, 0
    bl {HERO_SET_STATE}
    b jmp_out
jmp_swing:
    cmpwi 26, {STATE_SWING}         # Cross in a spin kick: the jump from its first frame (target-attack); in the punch:
    bne jmp_rollwin                 # the uppercut (target-running-attack). Cross never reaches the game's swing (its
    lwz 4, {J_MOVE}(31)             # release stopped the punch dead, 2026-11-25)
    cmpwi 4, {MOVE_SPIN}
    beq jmp_swing_jump
    cmpwi 4, {MOVE_PUNCH}
    bne jmp_rollwin
jmp_swing_jump:
    andi. 4, 27, {BTN_CROSS}
    beq jmp_rollwin
    li 3, {BTN_CROSS}
    bl jak_mask
    lwz 4, {J_MOVE}(31)
    cmpwi 4, {MOVE_PUNCH}
    bne jmp_spin_jump
    lwz 4, {J_T}(31)                # the uppercut: after 0.1 s, or sooner once Square is let go, and moving faster
    cmpwi 4, {PUNCH_UPPER_FROM}     # than 1 m/s (ctrl-xz-vel > 4096); else the press is lost, as in Jak 1
    bge jmp_punch_speed
    lwz 4, {J_RAW_HELD}(31)
    andi. 4, 4, {BTN_SQUARE}
    bne jmp_out
jmp_punch_speed:
    lfs 1, 0x194(30)
    lfs 2, {P_UPPER_MIN_V}(29)
    fcmpu 0, 1, 2
    ble jmp_out
    b jmp_uppercut_go
jmp_spin_jump:
    lis 4, {FRAME_COUNTER_HA}       # target-attack exit also runs when X interrupts the ground spin
    lwz 4, {FRAME_COUNTER_LO}(4)
    stw 4, {J_ATTACK_END}(31)
    li 3, {STATE_JUMP}
    li 4, 0
    bl {HERO_SET_STATE}
    li 4, 0
    stw 4, {J_MOVE}(31)
    li 3, {ANIM_R_JUMP}             # (Jak's jump at once, as target-jump's ja-channel-push: the game's jump state
    bl jak_anim                     #  left the spin kick's playing until its top)
    b jmp_out
jmp_rollwin:
    lwz 4, {J_MOVE}(31)             # the roll jump: Cross during the roll or just after it
    cmpwi 4, {MOVE_ROLL}
    beq jmp_roll_window
    lwz 4, {J_AFTER_ROLL}(31)
    cmpwi 4, 0
    ble jmp_roll
jmp_roll_window:                    # (Jak 1: Cross during the roll is kept, and the flip starts at its end)
    andi. 4, 27, {BTN_CROSS}
    beq jmp_roll_buffered
    li 3, {BTN_CROSS}
    bl jak_mask
    lwz 4, {J_MOVE}(31)
    cmpwi 4, {MOVE_ROLL}
    bne jmp_roll_jump
    li 4, 1
    stw 4, {J_JUMP_BUF}(31)
    b jmp_out
jmp_roll_buffered:
    lwz 4, {J_MOVE}(31)
    cmpwi 4, {MOVE_ROLL}
    beq jmp_out                     # (rolling: nothing else starts)
    lwz 4, {J_JUMP_BUF}(31)
    cmpwi 4, 0
    beq jmp_roll
jmp_roll_jump:
    li 4, 0
    stw 4, {J_JUMP_BUF}(31)
    li 3, {STATE_RUN_JUMP}
    li 4, 0
    bl {HERO_SET_STATE}
    lfs 1, {P_FLIP_XZ}(29)          # the wheel flip's first frame (jmo_rolljump goes on with the curves)
    stfs 1, 0x194(30)
    stfs 1, 0x190(30)
    stfs 1, {J_AIR_SPEED}(31)
    lfs 1, {P_FLIP_VZ}(29)
    stfs 1, 0xe8(30)
    li 4, 0
    stw 4, {J_AFTER_ROLL}(31)
    li 3, {MOVE_ROLLJUMP}
    bl jak_start
    li 3, {ANIM_ROLLJUMP}
    bl jak_anim
    b jmp_out
jmp_roll:                           # R1 with the stick pushed: the roll (Jak 1's target-walk: stick0-speed not 0)
    andi. 4, 27, {BTN_R1}
    beq jmp_uppercut
    cmpwi 26, {STATE_WALK}
    beq jmp_roll_speed
    cmpwi 26, {STATE_IDLE}
    beq jmp_roll_speed
    cmpwi 26, {STATE_SWING}         # (a spin kick or punch goes on into a roll)
    bne jmp_uppercut
    lwz 4, {J_T}(31)
    cmpwi 4, {SWING_ROLL_FROM}
    blt jmp_uppercut
    b jmp_roll_go
jmp_roll_speed:
    bl jak_stick
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    ble jmp_uppercut
    lfs 1, 0x180(30)                # along the stick (Jak 1 faces it already when the roll starts)
    stfs 1, 0x98(30)
jmp_roll_go:
    li 3, {BTN_R1}
    bl jak_mask
    cmpwi 26, {STATE_WALK}
    beq jmp_roll_start
    li 3, {STATE_WALK}
    li 4, 0
    bl {HERO_SET_STATE}
jmp_roll_start:
    li 4, 0
    stw 4, {J_JUMP_BUF}(31)
    li 3, {MOVE_ROLL}
    bl jak_start
    li 3, {ANIM_ROLL}
    bl jak_anim
    b jmp_out
jmp_uppercut:                       # Square crouched: the uppercut
    cmpwi 26, {STATE_CROUCH}
    bne jmp_punch
    andi. 4, 27, {BTN_CROSS}        # Cross crouched with the stick let go: Jak 1's crouch jump (target-duck-high-jump:
    beq jmp_uppercut_btn            # a wind-up low on the ground, then 5..7 m). Moving, RC1's own (the packs' jumps)
    bl jak_stick
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bgt jmp_uppercut_btn
    li 3, {BTN_CROSS}
    bl jak_mask
    li 3, {MOVE_DUCKJUMP}
    bl jak_start
    li 3, {ANIM_DUCKJUMP}
    bl jak_anim
    b jmp_out
jmp_uppercut_btn:
    andi. 4, 27, {BTN_SQUARE}
    beq jmp_punch
    li 3, {BTN_SQUARE}
    bl jak_mask
jmp_uppercut_go:
    lfs 1, 0x88(30)
    stfs 1, {J_UP_Z0}(31)
    li 3, {STATE_RUN_JUMP}
    li 4, 0
    bl {HERO_SET_STATE}
    li 3, {MOVE_UPPERCUT}
    bl jak_start
    li 3, {ANIM_UPPERCUT}
    bl jak_anim
    b jmp_out
jmp_punch:                          # Circle with the wrench in hand, standing or running: the spin kick (Jak 1)
    andi. 4, 27, {BTN_CIRCLE}
    beq jmp_out
    cmpwi 26, {STATE_IDLE}
    beq jmp_punch_hand
    cmpwi 26, {STATE_WALK}
    bne jmp_out
jmp_punch_hand:
    bl jak_wrench_in_hand
    cmpwi 3, 0
    beq jmp_out
    bl jak_can_feet                 # (Jak 1: 0.3 s after the last spin kick ended)
    cmpwi 3, 0
    beq jmp_out
    li 3, {BTN_CIRCLE}
    bl jak_mask
    li 3, {STATE_SWING}
    li 4, 0
    bl {HERO_SET_STATE}
    li 3, {MOVE_SPIN}
    bl jak_start
    li 3, {ANIM_SPIN}
    bl jak_anim
jmp_out:
    lwz 4, {J_AFTER_ROLL}(31)
    cmpwi 4, 0
    ble jmp_ret
    addi 4, 4, -1
    stw 4, {J_AFTER_ROLL}(31)
jmp_ret:
    ld 27, 0x70(1)
    ld 26, 0x78(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_roll:                           # in place of the game's update while he rolls (idle or walk state)
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x90(1)
    li 3, {ANIM_ROLL}
    bl jak_anim
    li 3, 0                         # (set by hero_set_anim; the walk handler clears it, and it does not run)
    stw 3, 0xa9c(30)
    lwz 4, {J_T}(31)                # his speed along his heading: the roll's curve (ROLL_CURVE, a float a frame)
    cmpwi 4, {ROLL_FRAMES} - 1
    ble jr_curve
    li 4, {ROLL_FRAMES} - 1
jr_curve:
    slwi 4, 4, 2
    addi 5, 29, {P_ROLL_CURVE}
    lfsx 1, 5, 4
    stfs 1, 0x190(30)
    stfs 1, 0x194(30)
    lwz 4, {J_T}(31)                # into a wall (he moved under half the speed since the last frame: Jak 1's
    cmpwi 4, {ROLL_WALL_FROM}       # smack-surface): the roll stops there
    blt jr_mark
    lfs 2, 0x80(30)
    lfs 3, {J_ROLL_X}(31)
    fsubs 2, 2, 3
    lfs 3, 0x84(30)
    lfs 4, {J_ROLL_Y}(31)
    fsubs 3, 3, 4
    fmuls 2, 2, 2
    fmadds 2, 3, 3, 2
    fsqrts 2, 2
    lfs 3, {P_HALF}(29)
    fmuls 3, 1, 3
    fcmpu 0, 2, 3
    bge jr_mark
    lfs 1, {P_ZERO}(29)
    stfs 1, 0x194(30)
    li 4, {ROLL_FRAMES}
    stw 4, {J_T}(31)
jr_mark:
    lfs 2, 0x80(30)
    stfs 2, {J_ROLL_X}(31)
    lfs 2, 0x84(30)
    stfs 2, {J_ROLL_Y}(31)
jr_steer:                           # hardly steered: Jak 1's *wheel-mods* turnvv, 30 degrees a second
    bl jak_stick
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    ble jr_speed
    lfs 1, 0x180(30)
    lfs 2, 0x98(30)
    bl {ANGLE_DIFF}
    lfs 2, {P_ROLL_TURN}(29)
    fcmpu 0, 1, 2
    ble jr_turn_lo
    fmr 1, 2
jr_turn_lo:
    fneg 2, 2
    fcmpu 0, 1, 2
    bge jr_turn
    fmr 1, 2
jr_turn:
    lfs 2, 0x98(30)
    fadds 1, 2, 1
    stfs 1, 0x98(30)
jr_speed:
    lfs 1, {P_BIG}(29)
    bl {BUILD_VELOCITY}
    lfs 2, {P_ONE}(29)              # the stick as the transition function sees it (+0x229c, its length): it skids
    stfs 2, 0x229c(30)              # (0xc09ec) a walk whose stick is let go while +0x160, his speed, is high, and
                                    # Jak 1's roll never stops for the stick (the update that refreshes it is skipped)
    lfs 1, 0x2dc(30)                # on the ground: kept at its height; off a ledge the roll ends
    lfs 2, {P_NEAR_GROUND}(29)
    fcmpu 0, 1, 2
    bgt jr_off
    lfs 1, 0x2d8(30)
    stfs 1, 0x88(30)
    lfs 1, {P_ZERO}(29)
    stfs 1, 0xe8(30)
    b jr_crates
jr_off:
    li 3, 0
    stw 3, {J_MOVE}(31)
    li 3, {STATE_FALL}
    li 4, 0
    bl {HERO_SET_STATE}
    b jr_out
jr_crates:
    lwz 3, 0x2080(30)               # crates ahead of him break
    addi 4, 1, 0x70
    lfs 1, {P_ROLL_FWD}(29)
    lfs 2, {P_ZERO}(29)
    bl jak_point
    addi 3, 1, 0x70
    lfs 1, {P_R_ROLL}(29)
    bl jak_crates
jr_out:
    addi 1, 1, 0x90
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_rise:                           # (f1 launch speed a frame): the rise of the game's jump made Jak 1's. The running
    lfs 2, {J_RISE_V}(31)           # jump crouches about 5 frames and launches with its own vz: from that frame on
    lfs 3, {P_ZERO}(29)             # (vz > 0) vz is the launch less RC1's gravity a frame, until it is spent; the
    fcmpu 0, 2, 3                   # game's gravity does the fall. r31 state, r30 hero, r29 pool
    blt jri_out
    bgt jri_rising
    lfs 4, 0xe8(30)                 # not launched yet
    fcmpu 0, 4, 3
    blelr
    fmr 2, 1
    b jri_set
jri_rising:
    lfs 4, {P_RC1_G}(29)
    fsubs 2, 2, 4
    fcmpu 0, 2, 3
    bgt jri_set
    lfs 2, {P_ONE}(29)              # spent
    fneg 2, 2
    stfs 2, {J_RISE_V}(31)
    blr
jri_set:
    stfs 2, {J_RISE_V}(31)
    stfs 2, 0xe8(30)
jri_out:
    blr

jak_jump_height:                    # (f1 launch speed a frame, f2 height): the game's jump's own (+0x42c launch, +0x430
    stfs 1, 0x42c(30)               # height between +0x488 and +0x48c); the dive ends the rise with 0s. r30 hero
    stfs 1, 0xe8(30)
    stfs 2, 0x430(30)
    stfs 2, 0x488(30)
    stfs 2, 0x48c(30)
    blr

jak_gravity:                        # (f3 the fastest fall, negative): Jak 1's gravity on top of RC1's this frame (r30 hero,
    lfs 1, 0xe8(30)                 # r29 pool)
    lfs 2, {P_JAK_G_EXTRA}(29)
    fsubs 1, 1, 2
    fcmpu 0, 1, 3
    bge jg_set
    fmr 1, 3
jg_set:
    stfs 1, 0xe8(30)
    blr

jak_point:                          # (r3 moby, r4 out vec4, f1 forward, f2 up): his place + forward along his facing + up
    lfs 3, 0xc0(3)                  # the moby's forward row
    lfs 4, 0xc4(3)
    lfs 5, 0xc8(3)
    lis 5, {HERO_HA}
    addi 5, 5, {HERO_LO}
    lfs 6, 0x80(5)
    fmadds 6, 3, 1, 6
    stfs 6, 0(4)
    lfs 6, 0x84(5)
    fmadds 6, 4, 1, 6
    stfs 6, 4(4)
    lfs 6, 0x88(5)
    fmadds 6, 5, 1, 6
    fadds 6, 6, 2
    stfs 6, 8(4)
    lfs 6, 0x8c(5)
    stfs 6, 0xc(4)
    blr

jak_moves_post:                     # r31 state, r30 hero, r29 pool
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0xa0(1)
    std 27, 0x70(1)
    std 26, 0x78(1)
    lwz 26, 0x2084(30)
    lwz 27, {J_MOVE}(31)
    lwz 4, {J_T}(31)
    addi 4, 4, 1
    stw 4, {J_T}(31)
    mr 3, 26                        # in the air: Jak's air control
    bl jak_is_air
    cmpwi 3, 0
    beq jmo_ground_speed
    lfs 1, {P_AIR_ACCEL_A}(29)
    stfs 1, 0x480(30)
    lfs 1, {P_AIR_ACCEL_B}(29)
    stfs 1, 0x484(30)
    lfs 1, 0x194(30)                # momentum: in the air his speed falls no faster than AIR_DRAG (the game would
    cmpwi 27, {MOVE_DIVE}           # take it down to the run's at once; a roll jump keeps the roll's speed). Not
    beq jmo_keep                    # in the dive (straight down)
    lfs 2, {J_AIR_SPEED}(31)
    lfs 3, {P_AIR_DRAG}(29)
    fsubs 2, 2, 3
    fcmpu 0, 1, 2
    bge jmo_keep
    stfs 2, 0x194(30)
    fmr 1, 2
    b jmo_keep
jmo_ground_speed:
    lfs 1, 0x194(30)
jmo_keep:
    stfs 1, {J_AIR_SPEED}(31)
jmo_moves:
    cmpwi 27, {MOVE_SPIN}
    beq jmo_spin
    cmpwi 27, {MOVE_AIRSPIN}
    beq jmo_airspin
    cmpwi 27, {MOVE_ROLL}
    beq jmo_roll
    cmpwi 27, {MOVE_ROLLJUMP}
    beq jmo_rolljump
    cmpwi 27, {MOVE_PUNCH}
    beq jmo_punch
    cmpwi 27, {MOVE_UPPERCUT}
    beq jmo_uppercut
    cmpwi 27, {MOVE_DIVE}
    beq jmo_dive
    cmpwi 27, {MOVE_DIVE_LAND}
    beq jmo_dive_land
    cmpwi 27, {MOVE_FLIPJUMP}
    beq jmo_flipjump
    cmpwi 27, {MOVE_DUCKJUMP}
    beq jmo_duckjump
                                    # no move: the game's wrench swing (Square) becomes the punch (Jak 1)
    cmpwi 26, {STATE_SWING}
    bne jmo_out
    li 3, {MOVE_PUNCH}
    bl jak_start
    b jmo_punch
jmo_spin:
    cmpwi 26, {STATE_SWING}
    bne jmo_end
    lwz 4, {J_T}(31)                # his animation is over: the swing ends (the game's would wait for keyframe 23
    cmpwi 4, {SPIN_FRAMES}          # of Ratchet's swing, past the end of Jak's)
    bge jmo_swing_over
    li 3, {ANIM_SPIN}
    bl jak_anim
    lwz 4, {J_T}(31)                # yellow eco: a blast on the first hit frame
    cmpwi 4, {SPIN_HIT_FROM}
    bne jmo_nofire_spin
    mr 3, 27
    bl jak_eco_fire
jmo_nofire_spin:
    lfs 1, {P_ZERO}(29)
    lfs 2, {P_HIT_UP}(29)
    lfs 3, {P_R_SPIN}(29)
    lfs 4, {P_D_SPIN}(29)
    li 5, {SPIN_HIT_FROM}
    li 6, {SPIN_HIT_TO}
    bl jak_hit_window
    b jmo_out
jmo_airspin:                        # target-attack-air (see AIRSPIN_*): landed, over
    bl jak_landed
    cmpwi 3, 0
    bne jmo_end
    lwz 4, {J_T}(31)                # its own vertical speed: gravity half Jak's for 0.5 s, then back to his within
    lfs 2, {P_AS_G_HALF}(29)        # 0.5 s (seek at 60 m/s^2 a second), the fall capped at 40 m/s
    cmpwi 4, 30
    ble jmo_as_g
    lfs 2, {P_AS_G_FULL}(29)
    cmpwi 4, 60
    bge jmo_as_g
    addi 5, 4, -30                  # (half + (t - 30) x the step)
    lis 6, 0x4330
    stw 6, 0x80(1)
    stw 5, 0x84(1)
    lfd 3, 0x80(1)
    li 6, 0
    stw 6, 0x84(1)
    lfd 4, 0x80(1)
    fsub 3, 3, 4
    frsp 3, 3
    lfs 4, {P_AS_G_STEP}(29)
    lfs 2, {P_AS_G_HALF}(29)
    fmadds 2, 3, 4, 2
jmo_as_g:
    lfs 1, {J_SPIN_VZ}(31)
    stfs 1, 0x88(1)                 # target-attack-air checks time to ground before this tick's gravity
    fsubs 1, 1, 2
    lfs 3, {P_JAK_FALL_MAX}(29)
    fcmpu 0, 1, 3
    bge jmo_as_vz
    fmr 1, 3
jmo_as_vz:
    stfs 1, {J_SPIN_VZ}(31)
    stfs 1, 0xe8(30)
jmo_as_anim:
    lwz 4, {J_T}(31)
    addi 4, 4, -1
    cmpwi 4, {AIRSPIN_START}
    bge jmo_as_spin
                                    # attack-from-jump turns him by its align joint's turn (target-attack-air: align!
    cmpwi 4, {AIRSPIN_YAW_LAST}     # adjust-quat): about 2.8 turns in its 0.23 s, the same way the loop turns on
    ble jmo_as_yaw
    li 4, {AIRSPIN_YAW_LAST}
jmo_as_yaw:
    slwi 4, 4, 2
    addi 5, 29, {P_AIRSPIN_YAW}
    lfsx 2, 5, 4
    lfs 1, {J_SPIN}(31)
    fadds 1, 1, 2
    lfs 2, {P_AS_TWOPI}(29)
    fcmpu 0, 1, 2
    blt jmo_as_yaw_set
    fsubs 1, 1, 2
jmo_as_yaw_set:
    stfs 1, {J_SPIN}(31)
    b jmo_airspin_hit
jmo_as_spin:
    lwz 4, {J_T}(31)
    lwz 5, {J_SPIN_END}(31)
    cmpwi 5, 0
    bne jmo_as_ending
    cmpwi 4, {AIRSPIN_MAX} + 1          # the end: after 1.7 s, or falling with the ground less than 0.5 s away
    bge jmo_as_end_now
    lfs 1, 0x88(1)
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bge jmo_as_turn
    lfs 2, {P_AS_LOOKAHEAD}(29)     # (height < -vz a frame x 30 frames)
    fmuls 1, 1, 2
    fneg 1, 1
    lfs 2, 0x2dc(30)
    fcmpu 0, 2, 1
    bge jmo_as_turn
jmo_as_end_now:
    stw 4, {J_SPIN_END}(31)
    mr 5, 4
jmo_as_ending:
    subf 6, 5, 4
    cmpwi 6, {AIRSPIN_END_FRAMES}
    blt jmo_as_end_turn
    li 4, 1
    stw 4, {J_SPENT}(31)
    b jmo_air_handback
jmo_as_end_turn:
    cmpwi 6, {AIRSPIN_END_TURN}
    bge jmo_as_settle
    b jmo_as_turn
jmo_as_settle:                      # quaternion-rotate-y! by +0.2 x abs(deg-diff): keep turning the same way
    lfs 1, {J_SPIN}(31)
    lfs 2, {P_AS_PI}(29)
    fmr 3, 1
    fcmpu 0, 1, 2
    ble jmo_as_settle_mul
    lfs 2, {P_AS_TWOPI}(29)
    fsubs 3, 2, 1
jmo_as_settle_mul:
    lfs 2, {P_AS_SETTLE}(29)
    fmadds 1, 3, 2, 1
    b jmo_as_turn_wrap
jmo_as_turn:                        # the body turns 6 times a second
    lfs 1, {J_SPIN}(31)
    lfs 2, {P_AS_TURN}(29)
    fadds 1, 1, 2
jmo_as_turn_wrap:
    lfs 2, {P_AS_TWOPI}(29)
    fcmpu 0, 1, 2
    blt jmo_as_turn_set
    fsubs 1, 1, 2
jmo_as_turn_set:
    stfs 1, {J_SPIN}(31)
jmo_airspin_hit:
    lwz 4, {J_T}(31)                # yellow eco: a blast on the first hit frame
    cmpwi 4, {AIRSPIN_HIT_FROM}
    bne jmo_nofire_airspin
    mr 3, 27
    bl jak_eco_fire
jmo_nofire_airspin:                 # Jak 1: its danger sphere is on through the whole spin ('spin-air: spin-radius
    lwz 3, 0x2080(30)               # 2.2 m, spin-offset 1.6 m up) and hurts each target once (the attack id)
    addi 4, 1, 0x80
    lfs 1, {P_ZERO}(29)
    lfs 2, {P_AS_HIT_UP}(29)
    bl jak_point
    addi 3, 1, 0x80
    lfs 1, {P_AS_HIT_R}(29)
    lfs 2, {P_D_AIRSPIN}(29)
    bl jak_hit_once
    b jmo_out
jmo_roll:
    lwz 4, {J_T}(31)
    cmpwi 4, {ROLL_FRAMES}
    blt jmo_out
    li 4, {ROLL_JUMP_WINDOW}        # the roll is over: the roll jump can still start for a moment
    stw 4, {J_AFTER_ROLL}(31)
    lwz 4, {J_R1_HELD}(31)          # R1 still held: crouched (Jak 1's target-duck-stance after the roll)
    cmpwi 4, 0
    beq jmo_roll_on
    lfs 1, {P_ZERO}(29)
    stfs 1, 0x194(30)
    li 3, {STATE_CROUCH}
    li 4, 0
    bl {HERO_SET_STATE}
    b jmo_roll_end
jmo_roll_on:                        # else on from the speed it ends at (jak_control takes it from +0x194)
    li 3, {ANIM_R_RUN}
    bl jak_anim
jmo_roll_end:                       # standing (the stick let go), Jak 1's duck-roll-end (target-duck-stance)
    li 4, {ANIM_ROLL_END}
    b jmo_set_end
jmo_rolljump:                       # the wheel flip (target-wheel-flip): its speed and height each frame are Jak 1's
    lwz 4, {J_T}(31)                # root motion (FLIP_XZ, FLIP_VZ), then x 0.9 a frame in the air after it
    cmpwi 4, 6                      # (RC1's running jump leaves the ground a few frames in)
    blt jmo_rj_air
    bl jak_landed
    cmpwi 3, 0
    beq jmo_rj_air
    li 4, {FLIP_JUMP_WINDOW}        # landed: the high jump for a moment
    stw 4, {J_FLIP_LANDED}(31)
    lwz 4, {J_T}(31)
    cmpwi 4, {FLIP_TICKS}
    bgt jmo_end                     # (from the jump-loop after it: the game's landing, as Jak 1's target-hit-ground)
    li 4, {ANIM_FLIP_LAND}          # in the flip: wheel-flip-land (target-stance)
    b jmo_set_end
jmo_rj_air:
    lwz 4, {J_T}(31)
    cmpwi 4, {FLIP_TICKS}
    bgt jmo_rj_after
    addi 4, 4, -1
    slwi 4, 4, 2
    addi 5, 29, {P_FLIP_VZ}
    lfsx 2, 5, 4
    stfs 2, 0xe8(30)
    addi 5, 29, {P_FLIP_XZ}
    lfsx 1, 5, 4
    bl jak_air_vel
    li 3, {ANIM_ROLLJUMP}
    bl jak_anim
    b jmo_out
jmo_rj_after:
    lfs 1, {J_AIR_SPEED}(31)
    lfs 2, {P_FLIP_DECAY}(29)
    fmuls 1, 1, 2
    bl jak_air_vel
    lfs 3, {P_JAK_FALL_MAX}(29)
    bl jak_gravity
    li 3, {ANIM_JUMP_LOOP}
    bl jak_anim
    b jmo_out
jmo_set_end:                        # (r4 the end animation's slot) the move is over, its end animation follows
    stw 4, {J_END_ANIM}(31)
    li 4, 0
    stw 4, {J_END_T}(31)
    b jmo_end
jmo_duckjump:                       # Jak 1's crouch jump: the wind-up crouched, then the controller's jump
    lwz 4, {J_T}(31)                # (J_JUMP_KIND 1: duck-jump-height 5..7 m, *high-jump-mods*)
    cmpwi 4, {DUCK_WIND}
    bgt jmo_dj_air
    blt jmo_dj_anim
    li 4, 1
    stw 4, {J_JUMP_KIND}(31)
    li 3, {STATE_JUMP}
    li 4, 0
    bl {HERO_SET_STATE}
    b jmo_dj_anim
jmo_dj_air:
    mr 3, 26
    bl jak_is_air
    cmpwi 3, 0
    beq jmo_end
jmo_dj_anim:
    lwz 4, {J_T}(31)
    cmpwi 4, {DUCK_HOLD}
    bge jmo_dj_loop
    li 3, {ANIM_DUCKJUMP}
    bl jak_anim
    b jmo_out
jmo_dj_loop:
    li 3, {ANIM_JUMP_LOOP}
    bl jak_anim
    b jmo_out
jmo_punch:
    cmpwi 26, {STATE_SWING}
    bne jmo_end
    lwz 4, {J_T}(31)
    cmpwi 4, {PUNCH_FRAMES}
    bge jmo_swing_over
    li 3, {ANIM_PUNCH}
    bl jak_anim
    lwz 4, {J_T}(31)                # the lunge: PUNCH_CURVE (Jak 1's comes from the punch's root motion), turned to
    cmpwi 4, {PUNCH_TURN_FRAMES}    # the stick in its first 0.1 s (*run-attack-mods* turnvv), straight after
    bge jmo_punch_speed
    bl jak_stick
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    ble jmo_punch_speed
    lfs 1, 0x180(30)
    stfs 1, 0x98(30)
jmo_punch_speed:
    lwz 4, {J_T}(31)                # Square let go after 0.05 s: 0.8 x his speed a frame instead of the lunge
    cmpwi 4, {PUNCH_HELD_FROM}
    blt jmo_punch_lunge
    lwz 5, {J_RAW_HELD}(31)
    andi. 5, 5, {BTN_SQUARE}
    bne jmo_punch_lunge
    lfs 1, 0x194(30)
    lfs 2, {P_PUNCH_RELEASE}(29)
    fmuls 1, 1, 2
    b jmo_punch_set
jmo_punch_lunge:
    lwz 4, {J_T}(31)                # (J_T is 0 on the frame the game's swing became the punch)
    cmpwi 4, 0                      # Jak 1's first tick sets no speed (target-running-attack: not ja-min?): he
    bne jmo_punch_tick              # keeps his own; then the align joint's, tick by tick (the probe, 2026-11-24:
    lfs 1, 0x194(30)                # the lunge had been one tick early, 0.24 units further)
    b jmo_punch_set
jmo_punch_tick:
    addi 4, 4, -1
jmo_punch_last:
    cmpwi 4, {PUNCH_CURVE_LAST}
    ble jmo_punch_curve
    li 4, {PUNCH_CURVE_LAST}
jmo_punch_curve:
    slwi 4, 4, 2
    addi 5, 29, {P_PUNCH_CURVE}
    lfsx 1, 5, 4
jmo_punch_set:
    stfs 1, 0x194(30)
    stfs 1, 0x190(30)
    lfs 1, {P_BIG}(29)
    bl {BUILD_VELOCITY}
jmo_punch_hit:
    lwz 4, {J_T}(31)                # yellow eco: a blast on the first hit frame
    cmpwi 4, {PUNCH_HIT_FROM}
    bne jmo_nofire_punch
    mr 3, 27
    bl jak_eco_fire
jmo_nofire_punch:
    lfs 1, {P_HIT_FWD}(29)
    lfs 2, {P_HIT_UP}(29)
    lfs 3, {P_R_PUNCH}(29)
    lfs 4, {P_D_PUNCH}(29)
    li 5, {PUNCH_HIT_FROM}
    li 6, {PUNCH_HIT_TO}
    bl jak_hit_window
    b jmo_out
jmo_uppercut:                       # target-attack-uppercut: the wind-up (RC1's take-off), then its rise from the
    lwz 4, {J_T}(31)                # animation's root motion x 0.95 (UPPERCUT_VZ), then the fall
    cmpwi 4, {UPPERCUT_WIND} + 6
    blt jmo_up_air
    bl jak_landed
    cmpwi 3, 0
    bne jmo_end
jmo_up_air:
    lwz 4, {J_T}(31)
    cmpwi 4, {UPPERCUT_WIND}
    ble jmo_up_anim
    cmpwi 4, {UPPERCUT_WIND} + {UPPERCUT_TICKS}
    bgt jmo_up_fall
    addi 4, 4, -{UPPERCUT_WIND} - 1
    slwi 4, 4, 2
    addi 5, 29, {P_UPPERCUT_VZ}
    lfsx 1, 5, 4
    stfs 1, 0xe8(30)
    b jmo_up_anim
jmo_up_fall:
    lfs 3, {P_JAK_FALL_MAX}(29)
    bl jak_gravity
jmo_up_anim:
    lwz 4, {J_T}(31)
    cmpwi 4, {UPPERCUT_HOLD}
    bge jmo_air_handback
    li 3, {ANIM_UPPERCUT}
    bl jak_anim
    lfs 1, {P_ZERO}(29)
    lfs 2, {P_HIT_UP}(29)
    lfs 3, {P_R_UPPERCUT}(29)
    lfs 4, {P_D_UPPERCUT}(29)
    li 5, {UPPERCUT_HIT_FROM}
    li 6, {UPPERCUT_HIT_TO}
    bl jak_hit_window
    b jmo_out
jmo_dive:                           # Jak 1's flop: the hop and flop-down (FLOP_DOWN frames, Jak's gravity), then down at
    mr 3, 26                        # 60 m/s (DIVE_MAX) no faster ahead than his run; landed where the ground is (RC1's
    bl jak_is_air                   # jump state would hold him a few frames at the ground)
    cmpwi 3, 0
    beq jmo_dive_landed
    lwz 4, {J_T}(31)
    cmpwi 4, 3
    blt jmo_dive_fall
    lfs 1, 0xe8(30)
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bgt jmo_dive_fall
    lfs 1, 0x2dc(30)
    lfs 2, {P_FLOP_LAND}(29)
    fcmpu 0, 1, 2
    ble jmo_dive_landed
jmo_dive_fall:
    lwz 4, {J_T}(31)
    cmpwi 4, {FLOP_DOWN}
    bge jmo_dive_down
    li 3, {ANIM_DIVE}
    bl jak_anim
    lfs 1, {J_SPIN_VZ}(31)          # its own vertical speed (J_SPIN_VZ: the air spin's, unused meanwhile): the hop,
    lfs 2, {P_AS_G_FULL}(29)        # then Jak 1's 60 m/s^2 (*flop*: gravity-length 245760), to 60 m/s down
    fsubs 1, 1, 2                   # (gravity-max 245760). It had leaned on RC1's gravity plus the difference, which
    lfs 3, {P_DIVE_MAX}(29)         # differs by RC1's state: 70 m/s^2 after a jump, the hop 0.31 m high instead of
    fcmpu 0, 1, 3                   # Jak 1's 0.43 (seen with the probe, 2026-11-24)
    bge jmo_dive_vz
    fmr 1, 3
jmo_dive_vz:
    stfs 1, {J_SPIN_VZ}(31)
    stfs 1, 0xe8(30)
    b jmo_dive_ahead
jmo_dive_down:
    li 3, {ANIM_DIVE_LOOP}
    bl jak_anim
    lfs 1, {P_DIVE_MAX}(29)
    stfs 1, 0xe8(30)
    lfs 1, 0x2dc(30)                # RC1 moves the hero at most 0.43 units a frame down (its fall cap: seen 45 m/s
    lfs 2, {P_RC1_FALL_CAP}(29)     # where Jak 1's flop falls at 60): the rest of Jak 1's fall is put on his place
    fsubs 1, 1, 2                   # directly, never past the ground (+0x2dc, his height above it)
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    ble jmo_dive_ahead
    fneg 1, 1                       # (-(height - cap): the most he may go)
    lfs 2, {P_DIVE_MAX}(29)
    lfs 3, {P_RC1_FALL_CAP}(29)
    fadds 2, 2, 3                   # (DIVE_MAX + cap: what the cap leaves out, negative)
    fcmpu 0, 2, 1
    bge jmo_dive_extra
    fmr 2, 1
jmo_dive_extra:
    lfs 1, 0x88(30)
    fadds 1, 1, 2
    stfs 1, 0x88(30)
jmo_dive_ahead:
    lfs 1, {J_AIR_SPEED}(31)        # (*flop-mods* transv-max: 10 m/s)
    lfs 2, {P_FLOP_AHEAD}(29)
    fcmpu 0, 1, 2
    ble jmo_dive_keep
    fmr 1, 2
jmo_dive_keep:
    bl jak_air_vel
    b jmo_out
jmo_dive_landed:
    mr 3, 26
    bl jak_is_air
    cmpwi 3, 0
    beq jmo_dive_land_go
    li 3, {STATE_IDLE}
    li 4, 0
    bl {HERO_SET_STATE}
jmo_dive_land_go:
    li 3, {MOVE_DIVE_LAND}
    bl jak_start
    li 3, {ANIM_DIVE_LAND}
    bl jak_anim
    bl jak_hold
    lfs 1, {P_ZERO}(29)             # the ring around him as he lands
    lfs 2, {P_ZERO}(29)
    lfs 3, {P_R_DIVE}(29)
    lfs 4, {P_D_DIVE}(29)
    li 5, 0
    li 6, 0
    bl jak_hit_window
    b jmo_out
jmo_dive_land:                      # the landing (target-flop-hit-ground, target-hit-ground-anim): no speed ahead; the
    lwz 4, {J_T}(31)                # align joint springs him up off his hands and down again (FLOP_LAND_VZ: Jak 1's
    cmpwi 4, {DIVE_LAND_FRAMES}     # align! adjust-y-vel, its gravity taken off), RC1's running jump state meanwhile
    bgt jmo_dl_over
    li 3, {ANIM_DIVE_LAND}
    bl jak_anim
    lwz 4, {J_T}(31)
    addi 4, 4, -1
    slwi 4, 4, 2
    addi 5, 29, {P_FLOP_LAND_VZ}
    lfsx 1, 5, 4
    stfs 1, 0x80(1)
    mr 3, 26
    bl jak_is_air
    cmpwi 3, 0
    bne jmo_dl_air
    lfs 1, 0x80(1)                  # on the ground: held, unless the spring lifts him now
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    ble jmo_dl_hold
    li 3, {STATE_RUN_JUMP}
    li 4, 0
    bl {HERO_SET_STATE}
    b jmo_dl_move
jmo_dl_air:
    lfs 1, 0x80(1)                  # coming down: on the ground again where it is (jak_landed stands him there)
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bgt jmo_dl_move
    stfs 1, 0xe8(30)
    bl jak_landed
    cmpwi 3, 0
    bne jmo_dl_hold
jmo_dl_move:
    lfs 1, 0x80(1)
    stfs 1, 0xe8(30)
    lfs 1, {P_ZERO}(29)
    bl jak_air_vel
    b jmo_out
jmo_dl_hold:
    bl jak_hold
    b jmo_out
jmo_dl_over:
    mr 3, 26
    bl jak_is_air
    cmpwi 3, 0
    bne jmo_air_handback            # (off an edge: falling)
    b jmo_end
jmo_swing_over:                     # the swing state left for standing (its own way on to walking, Ratchet's idle),
    li 3, {STATE_IDLE}              # with the move's end animation while he stands (Jak 1's target-stance)
    li 4, 0
    bl {HERO_SET_STATE}
    li 4, {ANIM_SPIN_END}
    cmpwi 27, {MOVE_PUNCH}
    bne jmo_set_end
    li 4, {ANIM_PUNCH_END}
    b jmo_set_end
jmo_flipjump:                       # (the high jump after a roll jump is the controller's now: J_JUMP_KIND 2)
    b jmo_end
jmo_air_handback:                   # in the air with the move over: falling (target-falling: jump-loop)
    li 3, {ANIM_JUMP_LOOP}
    bl jak_anim
jmo_end:
    cmpwi 27, {MOVE_SPIN}           # a spin kick over: can-feet? waits 0.3 s from now
    beq jmo_end_attack
    cmpwi 27, {MOVE_AIRSPIN}
    bne jmo_end_move
jmo_end_attack:
    lis 4, {FRAME_COUNTER_HA}
    lwz 4, {FRAME_COUNTER_LO}(4)
    stw 4, {J_ATTACK_END}(31)
jmo_end_move:
    li 4, 0
    stw 4, {J_MOVE}(31)
jmo_out:
jmo_net:
    lwz 3, 0x2080(30)               # the safety net: one of Jak's animations at its last keyframe while the game has
    lbz 4, 0x53(3)                  # the hero (no move of Jak's, or the swing state, which ends itself) -> Ratchet's
    cmpwi 4, {FIRST_SLOT}
    blt jmo_ret
    lwz 5, {J_MOVE}(31)
    cmpwi 5, 0
    bne jmo_ret
    lwz 5, {J_END_ANIM}(31)         # (an end animation ends itself: jak_end_anim)
    cmpwi 5, 0
    bne jmo_ret
    cmpwi 26, {STATE_SWING}
    beq jmo_ret
    cmpwi 26, 0xe
    beq jmo_ret
    cmpwi 4, {ANIM_DOUBLE}
    beq jmo_ret
    cmpwi 4, {ANIM_DOUBLE_FWD}
    beq jmo_ret
    cmpwi 4, {ANIM_AIRSPIN}
    beq jmo_ret
    cmpwi 4, {ANIM_AIRSPIN_LOOP}
    beq jmo_ret
    cmpwi 4, {ANIM_AIRSPIN_END}
    beq jmo_ret
    lwz 6, 0x24(3)
    slwi 7, 4, 2
    add 6, 6, 7
    lwz 6, 0x48(6)
    cmpwi 6, 0
    beq jmo_safe
    lbz 6, 0x10(6)
    addi 6, 6, -2
    lbz 5, 0x51(3)
    cmpw 5, 6
    blt jmo_ret
jmo_safe:
    mr 3, 26
    bl jak_is_air
    li 4, {ANIM_R_IDLE}
    cmpwi 3, 0
    beq jmo_safe_set
    li 4, {ANIM_R_JUMP}
jmo_safe_set:
    mr 3, 4
    bl jak_anim
jmo_ret:
    bl jak_end_anim
    bl jak_eco_frame                # eco: clusters, the eco on him, blasts (eco.py)
    bl jak_sound_frame              # Jak's sounds (sounds.py)
    ld 27, 0x70(1)
    ld 26, 0x78(1)
    addi 1, 1, 0xa0
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_end_anim:                       # Jak 1's end animations (J_END_ANIM) while he stands with the stick let go, no
    mflr 0                          # move on (target-stance, target-duck-stance); else they are cut off. r31 state,
    std 0, 0x10(1)                  # r30 hero, r29 pool
    stdu 1, -0x80(1)
    lwz 4, {J_MOVE}(31)             # a fall a move handed back (jump-loop, Jak 1's target-falling) that has landed:
    cmpwi 4, 0                      # Jak 1's target-hit-ground plays jump-land (Jak's, in Ratchet's landing slot).
    bne jea_fall_done               # RC1's jump lands by keyframes of its own animation, so he stood on in the falling
    lwz 4, 0x2084(30)               # pose (seen with the probe after an uppercut, 2026-11-24)
    cmpwi 4, {STATE_IDLE}
    beq jea_fall_ground
    cmpwi 4, {STATE_WALK}
    bne jea_fall_done
jea_fall_ground:
    lwz 6, 0x2080(30)
    lbz 4, 0x53(6)
    cmpwi 4, {ANIM_JUMP_LOOP}
    beq jea_land
    cmpwi 4, {ANIM_DOUBLE}
    beq jea_land
    cmpwi 4, {ANIM_DOUBLE_FWD}
    beq jea_land
    cmpwi 4, {ANIM_AIRSPIN}
    beq jea_land
    cmpwi 4, {ANIM_AIRSPIN_LOOP}
    beq jea_land
    cmpwi 4, {ANIM_AIRSPIN_END}
    bne jea_fall_done
jea_land:
    li 3, {ANIM_R_LAND}
    li 4, 0
    lfs 1, {P_BLEND}(29)
    bl {HERO_SET_ANIM}
jea_fall_done:
    lwz 3, {J_END_ANIM}(31)
    cmpwi 3, 0
    beq jea_out
    lwz 4, {J_MOVE}(31)
    cmpwi 4, 0
    bne jea_clear
    lwz 4, 0x2084(30)
    cmpwi 4, {STATE_IDLE}
    beq jea_stick
    cmpwi 4, {STATE_WALK}
    beq jea_stick
    cmpwi 4, {STATE_SKID}           # (the controller turns a skid back into the walk)
    beq jea_stick
    cmpwi 4, {STATE_CROUCH}
    bne jea_clear
jea_stick:
    bl jak_stick
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bgt jea_clear
    lwz 3, {J_END_ANIM}(31)
    lwz 6, 0x2080(30)               # its length: keyframes x 2 frames (rate 0.5)
    lwz 7, 0x24(6)
    slwi 8, 3, 2
    add 7, 7, 8
    lwz 7, 0x48(7)
    cmpwi 7, 0
    beq jea_clear
    lbz 7, 0x10(7)
    slwi 7, 7, 1
    lwz 4, {J_END_T}(31)
    cmpw 4, 7
    bge jea_done
    addi 5, 4, 1
    stw 5, {J_END_T}(31)
    bl jak_anim                     # on, on Jak 1's clock (again at its frame if the game's state put its own over it)
    b jea_out
jea_done:
    lwz 4, 0x2084(30)               # over: the stance (crouched: the duck stance, the game's own)
    cmpwi 4, {STATE_CROUCH}
    beq jea_clear
    li 3, {ANIM_R_IDLE}
    li 4, 0
    lfs 1, {P_BLEND}(29)
    bl {HERO_SET_ANIM}
jea_clear:
    li 4, 0
    stw 4, {J_END_ANIM}(31)
jea_out:
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_can_feet:                       # -> r3 1 when a spin kick may start (can-feet?: 0.3 s after the last one ended)
    lwz 4, {J_ATTACK_END}(31)
    li 3, 1
    cmpwi 4, 0
    beqlr
    lis 5, {FRAME_COUNTER_HA}
    lwz 5, {FRAME_COUNTER_LO}(5)
    subf 5, 4, 5
    cmpwi 5, 0                      # (the counter starts again with each level)
    bltlr
    cmpwi 5, {ATTACK_TIMEOUT}
    bgelr
    li 3, 0
    blr

jak_landed:                         # -> r3 1 when he is on the ground: the game's state says so, or he is falling at
    mflr 0                          # the ground while RC1's air state has not noticed yet (it holds him there a few
    std 0, 0x10(1)                  # frames: then he is put standing). r26 state, r30 hero, r29 pool
    stdu 1, -0x70(1)
    mr 3, 26
    bl jak_is_air
    cmpwi 3, 0
    beq jld_yes
    lfs 1, 0xe8(30)
    lfs 2, {P_ZERO}(29)
    fcmpu 0, 1, 2
    bgt jld_no
    lfs 1, 0x2dc(30)
    lfs 2, {P_FLOP_LAND}(29)
    fcmpu 0, 1, 2
    bgt jld_no
    li 3, {STATE_IDLE}
    li 4, 0
    bl {HERO_SET_STATE}
jld_yes:
    li 3, 1
    b jld_out
jld_no:
    li 3, 0
jld_out:
    addi 1, 1, 0x70
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_hold:                           # on the ground, no speed (the game's own vertical speed kept: its push to the
    mflr 0                          # ground). r30 hero, r29 pool
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    lfs 1, 0xe8(30)
    stfs 1, 0x70(1)
    lfs 1, {P_ZERO}(29)
    stfs 1, 0x190(30)
    stfs 1, 0x194(30)
    lfs 1, {P_BIG}(29)
    bl {BUILD_VELOCITY}
    lfs 1, 0x70(1)
    stfs 1, 0xe8(30)
    lfs 1, {P_ZERO}(29)             # (and the stick as the transition function sees it: no walk out of it)
    stfs 1, 0x229c(30)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_air_vel:                        # (f1 speed a frame) his speed in the air along his facing: +0x190/+0x194,
    mflr 0                          # J_AIR_SPEED and the velocity +0xe0/+0xe4 (r31 state, r30 hero)
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    stfd 31, 0x70(1)
    fmr 31, 1
    stfs 1, 0x194(30)
    stfs 1, 0x190(30)
    stfs 1, {J_AIR_SPEED}(31)
    lfs 1, 0x98(30)
    bl {COS}
    fmuls 1, 1, 31
    stfs 1, 0xe0(30)
    lfs 1, 0x98(30)
    bl {SIN}
    fmuls 1, 1, 31
    stfs 1, 0xe4(30)
    lfd 31, 0x70(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_spin_rows:                      # replaces bl 0xf31a8 (r3 the hero's moby) (see SPIN_ROWS_SITES); the
    mflr 0                          # rows then turned by the air spin (jak_spin_turn)
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    std 31, 0x70(1)
    ori 31, 3, 0
    bl {SPIN_ROWS}
    ori 3, 31, 0
    bl jak_spin_turn
    ld 31, 0x70(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_spin_turn:                      # (r3 a moby) the hero's moby during Jak's air spin kick: its three rows (+0xc0,
    lis 4, {HERO_HA}                # +0xd0, +0xe0: what is drawn) turned about the up axis by J_SPIN. The rows are
    addi 4, 4, {HERO_LO}            # made anew each frame from the hero's matrix, so it never adds up
    lwz 5, 0x2080(4)
    cmpw 5, 3
    bnelr
    lbz 6, {HERO_KIND}(4)
    cmpwi 6, 0
    bnelr
    lis 5, {STATE_HA}
    addi 5, 5, {STATE_LO}
    lbz 6, {J_APPLIED}(5)
    cmpwi 6, 0
    beqlr
    lwz 6, {J_MOVE}(5)
    cmpwi 6, {MOVE_AIRSPIN}
    bnelr
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x90(1)
    std 31, 0x70(1)
    stfd 30, 0x78(1)
    stfd 31, 0x80(1)
    ori 31, 3, 0
    lfs 1, {J_SPIN}(5)
    stfs 1, 0x68(1)
    bl {SIN}
    fmr 31, 1
    lfs 1, 0x68(1)
    bl {COS}
    fmr 30, 1                       # f30 cos, f31 sin
    li 6, 3
    addi 7, 31, 0xc0
jst_row:
    lfs 1, 0(7)
    lfs 2, 4(7)
    fmuls 3, 30, 1
    fnmsubs 3, 31, 2, 3             # x' = c x - s y
    fmuls 4, 31, 1
    fmadds 4, 30, 2, 4              # y' = s x + c y
    stfs 3, 0(7)
    stfs 4, 4(7)
    addi 7, 7, 0x10
    addi 6, 6, -1
    cmpwi 6, 0
    bne jst_row
    lfd 30, 0x78(1)
    lfd 31, 0x80(1)
    ld 31, 0x70(1)
    addi 1, 1, 0x90
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_hit_window:                     # (f1 forward, f2 up, f3 radius, f4 damage, r5/r6 the two frames of the move it hits in)
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0xa0(1)
    lis 7, {STATE_HA}
    addi 7, 7, {STATE_LO}
    lwz 7, {J_T}(7)
    cmpw 7, 5
    beq jhw_hit
    cmpw 7, 6
    bne jhw_out
jhw_hit:
    stfs 3, 0x80(1)
    stfs 4, 0x84(1)
    lis 3, {HERO_HA}
    addi 3, 3, {HERO_LO}
    lwz 3, 0x2080(3)
    addi 4, 1, 0x70
    bl jak_point
    addi 3, 1, 0x70
    lfs 1, 0x80(1)
    lfs 2, 0x84(1)
    bl jak_hit
jhw_out:
    addi 1, 1, 0xa0
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_hit_once:                       # (r3 centre vec4, f1 radius, f2 damage): each enemy (model +0x46 kind 5, alive, an AI
    stdu 1, -0x140(1)               # record: the RC1 repo's coop_enemy) and crate in the sphere hurt once a move
    mflr 0                          # (J_HITS: Jak 1's attack id), through DEAL_DAMAGE as the wrench's (flags
    std 0, 0x150(1)                 # 0x10000); red eco: more damage, a bigger sphere. r29 pool
    std 31, 0x100(1)
    std 30, 0x108(1)
    std 28, 0x110(1)
    std 27, 0x118(1)
    std 26, 0x120(1)
    std 25, 0x128(1)
    lis 4, {STATE_HA}
    addi 4, 4, {STATE_LO}
    lwz 4, {J_ECO_KIND}(4)
    cmpwi 4, {ECO_RED}
    bne jho_store
    lfs 0, {P_RED_RADIUS}(29)
    fmuls 1, 1, 0
    lfs 0, {P_RED_DAMAGE}(29)
    fmuls 2, 2, 0
jho_store:
    stfs 2, 0xb4(1)
    mr 27, 3
    lis 31, {HERO_HA}
    addi 31, 31, {HERO_LO}
    li 5, 0                         # what is in the sphere (no damage yet)
    lwz 6, 0x2080(31)
    li 7, 0
    bl {COLLECT}
    cmpwi 3, 16                     # (copied: what the hits set off may call COLLECT again)
    ble jho_count
    li 3, 16
jho_count:
    mr 30, 3
    cmpwi 30, 0
    ble jho_done
    mtctr 30
    lis 4, {RESULTS_HA}
    addi 4, 4, {RESULTS_LO} - 4
    addi 5, 1, 0xc0 - 4
jho_copy:
    lwzu 6, 4(4)
    stwu 6, 4(5)
    bdnz jho_copy
    addi 3, 1, 0x70                 # the direction: 7 x his movement, as the game's crate sweeps
    addi 4, 31, 0x100
    lfs 1, {P_SEVEN}(29)
    bl {VEC_SCALE}
    li 28, 0
jho_next:
    cmpw 28, 30
    bge jho_done
    slwi 4, 28, 2
    addi 4, 4, 0xc0
    lwzx 26, 1, 4                   # r26 = the moby
    addi 28, 28, 1
    cmpwi 26, 0
    beq jho_next
    lis 4, {STATE_HA}               # hit already by this move: not again
    addi 4, 4, {STATE_LO} + {J_HITS} - 4
    li 5, {HITS_MAX}
    mtctr 5
    li 25, 0                        # r25 = a free place in the list
jho_seen:
    lwzu 5, 4(4)
    cmpw 5, 26
    beq jho_next
    cmpwi 5, 0
    bne jho_seen_next
    cmpwi 25, 0
    bne jho_seen_next
    mr 25, 4
jho_seen_next:
    bdnz jho_seen
    mr 3, 26                        # a crate: the crate's damage
    bl {IS_CRATE}
    cmpwi 3, 0
    lfs 1, {P_D_CRATE}(29)
    bne jho_deal
    lwz 4, 0x24(26)                 # an enemy: the move's
    cmpwi 4, 0
    beq jho_next
    lha 4, 0x46(4)
    cmpwi 4, 5
    bne jho_next
    lbz 4, 0x20(26)
    cmpwi 4, 0xfd
    beq jho_next
    cmpwi 4, 0xfe
    beq jho_next
    mr 3, 26
    bl {AI_RECORD}
    cmpwi 3, 0
    beq jho_next
    lfs 1, 0xb4(1)
jho_deal:
    cmpwi 25, 0                     # (into the list; a full list hits anyway)
    beq jho_hit
    stw 26, 0(25)
jho_hit:
    mr 3, 26
    lwz 4, 0x2080(31)
    lis 5, 1
    addi 7, 26, 0x10
    addi 8, 1, 0x70
    bl {DEAL_DAMAGE}
    b jho_next
jho_done:
    ld 31, 0x100(1)
    ld 30, 0x108(1)
    ld 28, 0x110(1)
    ld 27, 0x118(1)
    ld 26, 0x120(1)
    ld 25, 0x128(1)
    ld 0, 0x150(1)
    mtlr 0
    addi 1, 1, 0x140
    blr

jak_hit:                            # (r3 centre vec4, f1 radius, f2 damage): the game's own way (the hyper-strike's): a
    stdu 1, -0x120(1)               # damage descriptor (DAMAGE_DESC, wrench flags 0x10000) handed to COLLECT with flags
    mflr 0                          # 0x10, which deals it to the mobys in the sphere that take damage
    std 0, 0x130(1)
    std 31, 0xd0(1)
    std 27, 0xd8(1)
    lis 4, {STATE_HA}               # red eco: more damage, a bigger sphere (eco.py)
    addi 4, 4, {STATE_LO}
    lwz 4, {J_ECO_KIND}(4)
    cmpwi 4, {ECO_RED}
    bne jh_store
    lfs 0, {P_RED_RADIUS}(29)
    fmuls 1, 1, 0
    lfs 0, {P_RED_DAMAGE}(29)
    fmuls 2, 2, 0
jh_store:
    stfs 1, 0xb0(1)
    stfs 2, 0xb4(1)
    mr 27, 3
    lis 31, {HERO_HA}
    addi 31, 31, {HERO_LO}
    addi 3, 1, 0x70                 # direction = 7 x his movement, as the game's crate sweeps do
    addi 4, 31, 0x100
    lfs 1, {P_SEVEN}(29)
    bl {VEC_SCALE}
    addi 3, 1, 0x80                 # the descriptor
    lwz 4, 0x2080(31)
    lis 5, 1
    lfs 1, 0xb4(1)
    addi 7, 1, 0x70
    bl {DAMAGE_DESC}
    li 3, 0
    stb 3, 0x98(1)
    li 3, 1
    stb 3, 0x99(1)
    li 3, {WRENCH_CLASS}
    sth 3, 0x9a(1)
    lfs 1, {P_KNOCK}(29)
    stfs 1, 0x8c(1)
    mr 3, 27
    lfs 1, 0xb0(1)
    li 5, 0x10
    lwz 6, 0x2080(31)
    addi 7, 1, 0x80
    bl {COLLECT}
    ld 31, 0xd0(1)
    ld 27, 0xd8(1)
    ld 0, 0x130(1)
    mtlr 0
    addi 1, 1, 0x120
    blr

jak_crates:                         # (r3 centre vec4, f1 radius): crates in the sphere damaged (the roll; as the
    stdu 1, -0xd0(1)                # RC1 repo's crate sweep: DEAL_DAMAGE on crates only)
    mflr 0
    std 0, 0xe0(1)
    std 31, 0xc8(1)
    std 30, 0xc0(1)
    std 28, 0xb0(1)
    stfs 1, 0x94(1)
    mr 30, 3
    lis 31, {HERO_HA}
    addi 31, 31, {HERO_LO}
    addi 3, 1, 0x70
    addi 4, 31, 0x100
    lfs 1, {P_SEVEN}(29)
    bl {VEC_SCALE}
    mr 3, 30
    lfs 1, 0x94(1)
    li 5, 0
    lwz 6, 0x2080(31)
    li 7, 0
    bl {COLLECT}
    mr 30, 3
    lis 28, {RESULTS_HA}
    addi 28, 28, {RESULTS_LO}
jc_loop:
    cmpwi 30, 0
    ble jc_done
    lwz 3, 0(28)
    bl {IS_CRATE}
    cmpwi 3, 0
    beq jc_next
    lwz 3, 0(28)
    lwz 4, 0x2080(31)
    lis 5, 1
    lfs 1, {P_D_CRATE}(29)
    addi 7, 31, 0x80
    addi 8, 1, 0x70
    bl {DEAL_DAMAGE}
jc_next:
    addi 28, 28, 4
    addi 30, 30, -1
    b jc_loop
jc_done:
    ld 28, 0xb0(1)
    ld 30, 0xc0(1)
    ld 31, 0xc8(1)
    ld 0, 0xe0(1)
    mtlr 0
    addi 1, 1, 0xd0
    blr
"""


def moves_pool(curves):
    """MOVES_POOL with Jak 1's root motion curves (assets.root_motion())."""
    pool = dict(MOVES_POOL)
    for name, values in curves.items():
        pool[name] = _pack(values)
    return pool


def moves_code(anim_slot, curves, durations):
    """durations: {glTF animation: seconds} for the animations whose length a move waits for."""
    code = MOVES_CODE.replace("{FIRST_SLOT}", str(min(anim_slot.values())))
    uppercut_ticks = len(curves["UPPERCUT_VZ"])
    fields = dict(ANIM_DOUBLE=anim_slot["double"], ANIM_DOUBLE_FWD=anim_slot["double-forward"],
                  FLIP_JUMP_WINDOW=FLIP_JUMP_WINDOW, SWING_ROLL_FROM=SWING_ROLL_FROM, PUNCH_UPPER_FROM=PUNCH_UPPER_FROM, SPIN_FRAMES=SPIN_FRAMES,
                  PUNCH_FRAMES=len(curves["PUNCH_CURVE"]) + 1, PUNCH_CURVE_LAST=len(curves["PUNCH_CURVE"]) - 1,
                  ROLL_FRAMES=len(curves["ROLL_CURVE"]), FLIP_TICKS=len(curves["FLIP_XZ"]),
                  AIRSPIN_YAW_LAST=len(curves["AIRSPIN_YAW"]) - 1,
                  UPPERCUT_WIND=UPPERCUT_WIND, UPPERCUT_TICKS=uppercut_ticks,
                  UPPERCUT_HOLD=UPPERCUT_WIND + uppercut_ticks,
                  UPPERCUT_SPIN_FROM=UPPERCUT_WIND + 7,      # artist frame 12 (Jak 1's test) at 0.44 keyframes a frame
                  DUCK_WIND=DUCK_WIND, DUCK_HOLD=int(round(durations["eichar-duck-high-jump"] * 60)),
                  PUNCH_HELD_FROM=PUNCH_HELD_FROM, FLOP_DOWN=FLOP_DOWN, FLOP_JUMP_FROM=FLOP_JUMP_FROM,
                  FLOP_JUMP_TO=FLOP_JUMP_TO, DIVE_LAND_FRAMES=len(curves["FLOP_LAND_VZ"]),
                  ANIM_SPIN_END=anim_slot["eichar-attack-from-stance-end"],
                  ANIM_AIRSPIN_LOOP=anim_slot["eichar-attack-from-jump-loop"],
                  ANIM_AIRSPIN_END=anim_slot["eichar-attack-from-jump-end"], AIRSPIN_START=AIRSPIN_START,
                  AIRSPIN_MAX=AIRSPIN_MAX, ATTACK_TIMEOUT=ATTACK_TIMEOUT, AIRSPIN_END_FRAMES=AIRSPIN_END_FRAMES, AIRSPIN_END_TURN=AIRSPIN_END_TURN,
                  ANIM_PUNCH_END=anim_slot["eichar-attack-punch-end"],
                  ANIM_ROLL_END=anim_slot["eichar-duck-roll-end"], ANIM_FLIP_LAND=anim_slot["eichar-wheel-flip-land"],
                  ANIM_DUCKJUMP=anim_slot["eichar-duck-high-jump"], ANIM_JUMP_LOOP=anim_slot["eichar-jump-loop"],
                  SPIN_HIT_FROM=SPIN_HIT[0], SPIN_HIT_TO=SPIN_HIT[1], AIRSPIN_HIT_FROM=AIRSPIN_HIT[0],
                  AIRSPIN_HIT_TO=AIRSPIN_HIT[1], PUNCH_HIT_FROM=PUNCH_HIT[0], PUNCH_HIT_TO=PUNCH_HIT[1],
                  UPPERCUT_HIT_FROM=UPPERCUT_HIT[0], UPPERCUT_HIT_TO=UPPERCUT_HIT[1],
                  ANIM_SPIN=anim_slot["spin"], ANIM_AIRSPIN=anim_slot["eichar-attack-from-jump"],
                  ANIM_ROLL=anim_slot["eichar-duck-roll"], ANIM_ROLLJUMP=anim_slot["eichar-wheel-flip"],
                  ANIM_PUNCH=anim_slot["punch"], ANIM_UPPERCUT=anim_slot["eichar-attack-uppercut"],
                  ANIM_DIVE=anim_slot["eichar-flop-down"], ANIM_DIVE_LOOP=anim_slot["eichar-flop-down-loop"],
                  ANIM_DIVE_LAND=anim_slot["eichar-flop-down-land"])
    for k, v in fields.items():
        code = code.replace("{" + k + "}", str(v))
    return code
