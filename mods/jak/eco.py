"""Eco (SPEC 2.4, 3.6): clusters dropped by crates, picked up by walking through them, and yellow eco's blasts.

All of it is the game's own glowing puffs (PUFF, the ones a breaking crate gives off; RC1 repo NOTES: r3 place
vec4, r4 velocity vec4, r5/r6 colours AABBGGRR, r8/r9 frames, f1 the size it grows to, f2 scatter, on the stack
the generation (2: it sends off no grey children) and flags), no moby of the mod's own:

  * A crate's contents (0x3a4da0, its five calls hooked: jak_eco_crate) are followed, while Jak is on, by a roll
    of the dice (jak_rand): YELLOW_PCT of crates leave a yellow eco cluster above where they stood. Clusters live
    in the state block (J_CLUSTERS, CLUSTER_MAX), glow (a puff every frame) for CLUSTER_FRAMES and are picked up
    when Jak comes within PICK_R of one.
  * Yellow eco lasts ECO_FRAMES (a new cluster refills it), glows on him, and makes the spin kick (ground and air)
    and the punch fire a blast on their first hit frame: a ball of puffs flying ahead of him at BLAST_SPEED for
    BLAST_FRAMES (15 units at 12 units/s), dealing BLAST_DAMAGE through Jak's own hit (jak_hit, COLLECT) to what
    it meets, and bursting there.

  * Blue eco (BLUE_PCT of crates, its own colour) lasts as long: running at BLUE_RUN times the run's speed, orbs
    lying within PULL_R fly to him (the bolt update's own PULL_BOLT), crates within TOUCH_R break (jak_crates).
  * Red eco (RED_PCT of crates) lasts as long: all of Jak's hits (jak_hit) deal RED_DAMAGE times their damage
    in RED_RADIUS times their sphere.
  * The meter (SPEC 3.7) sits under the HUD's bolt (orb) count: while eco runs, jak_eco_frame keeps that widget
    shown (set up with HUD_SHOW as a bolt's pickup does; then its last seen count +0x74 kept off the count, which
    makes its update show it), and at the end of its draw function (METER_HOOK) jak_meter adds two rectangles with
    the game's FILL_RECT, the strip and the eco left in its colour (FILL_RECT draws only inside a widget's draw;
    called from HUD_HOOK it showed nothing).

The numbers are POOL values (ECO_POOL), the colours and frame counts code constants.
"""

# State block words (mods/game.py STATE)
J_ECO_KIND, J_ECO_T, J_RNG = 0x5C0, 0x5C4, 0x5C8   # the eco on him (0 none, 1 yellow), frames left, the dice
J_CLUSTERS, CLUSTER_MAX, CLUSTER_SIZE = 0x600, 8, 0x20   # {place vec4, kind, frames left}
J_BLASTS, BLAST_MAX, BLAST_SIZE = 0x700, 4, 0x30         # {place vec4, step vec4 (a frame's way), frames left}
ECO_STATE_END = J_BLASTS + BLAST_MAX * BLAST_SIZE

ECO_YELLOW, ECO_BLUE, ECO_RED = 1, 2, 3
YELLOW_PCT, BLUE_PCT, RED_PCT = 15, 15, 10   # of crates (SPEC 2.4)
PULL_BOLT = 0x240F38               # (r3 a bolt, r4 the moby it flies to, f1 = f2 = 0): what the bolt update does in reach
MOBY_FIRST, MOBY_LAST = 0xA390A0, 0xA390A4   # -> the first and the last moby, 0x100 each; +0x20 their state
BOLT_LYING = 3                     # a bolt's state on the ground (4: flying to a moby)
CLUSTER_FRAMES = 900               # 15 s, then it fades
ECO_FRAMES = 600                   # 10 s
BLAST_FRAMES = 75                  # 15 units at 12 units/s
CRATE_CONTENTS = 0x3A4DA0          # (r3 the crate): bolts, ammunition and the like out of it
CRATE_SITES = (0x3A6F60, 0x3A785C, 0x3A786C, 0x3A7878, 0x3A7FE8)
PUFF = 0x123390
# Puff looks: (colour, second colour, frames), AABBGGRR. The second colour is the one that shows most (RC1 repo,
# mods/weaponlevels/fx.py: the level-up's gold puffs, whose pair this is); from an alpha of 0x18 a puff a frame is a
# solid ball of glow. An end colour with alpha 0 left dim brown smoke (seen in game, 2026-11-11).
CLUSTER_COLOUR, CLUSTER_END, CLUSTER_PUFF_FRAMES = 0x7010F0FF, 0x6008E0FF, 16
GLOW_COLOUR, GLOW_END, GLOW_PUFF_FRAMES = 0x5010E0FF, 0x4008D0FF, 12
BLAST_COLOUR, BLAST_END, BLAST_PUFF_FRAMES = 0x7010F0FF, 0x6008E0FF, 14
BURST_COLOUR, BURST_END, BURST_PUFF_FRAMES = 0x6020FFFF, 0x5010E0FF, 30
BLUE_COLOUR, BLUE_END = 0x70FF9038, 0x60F07020             # blue eco's cluster
BLUE_GLOW, BLUE_GLOW_END = 0x50FF9038, 0x40F07020
RED_COLOUR, RED_END = 0x701020FF, 0x600810E0                # red eco's
RED_GLOW, RED_GLOW_END = 0x501020FF, 0x400810E0

# The HUD's bolt count: widget 2 of the 13 at HUD_WIDGETS (0x90 each; +0xc the value's address, +0x50/+0x54 its
# place, +0x5c its height, +0x7c the frames it stays shown). Its draw function 0xd1110 ends at METER_HOOK.
HUD_WIDGETS, BOLT_WIDGET, BOLT_COUNT = 0x723B10, 2, 0x969CA0
METER_HOOK, METER_HOOK_WORD = 0xD1778, 0x807F0058   # lwz r3, 0x58(r31), r31 the widget
FILL_RECT = 0xCA72C                # (x0, y0, x1, y1, colour AABBGGRR, 0), in a widget's draw
METER_BELOW, METER_H, METER_SHOW = 4, 5, 30
# The count is drawn leftwards of the widget's x (+0x50), its icon just before x: the meter spans the same
METER_LEFT, METER_RIGHT = 88, 2
# HUD_SHOW(widget, icon, init, update and draw descriptors, the value's address, its maximum): sets a widget up and
# shows it; the bolt pickup (0x240800) calls it with these for the bolt count.
HUD_SHOW = 0xC8444
BOLT_ICON, BOLT_W_INIT, BOLT_W_UPDATE, BOLT_W_DRAW, BOLT_MAX = 0x754E, 0x705810, 0x705818, 0x705820, 9999999
METER_YELLOW, METER_BLUE, METER_RED, METER_BACK = 0x8010D0FF, 0x80FF9038, 0x801828FF, 0x40000000

ECO_POOL = dict(
    CLUSTER_UP=0.7, CLUSTER_SIZE_P=150000.0, CLUSTER_SCATTER=0.05, PICK_R2=1.3 * 1.3, HERO_MID=0.7,
    GLOW_SIZE=110000.0, GLOW_SCATTER=0.03, GLOW_SIDE=0.32, BLAST_SPEED=12.0 / 60, BLAST_AHEAD=0.9, BLAST_UP=0.75,
    BLAST_SIZE_P=220000.0, BLAST_SCATTER=0.05, BLAST_R=1.1, BLAST_DAMAGE=2.0,
    PULL_R2=6.0 * 6.0, TOUCH_R=1.2, BLUE_RUN=1.3, RED_DAMAGE=2.0, RED_RADIUS=1.3,
    BURST_SIZE=400000.0, BURST_SCATTER=0.3, ZERO4=(0.0, 0.0, 0.0, 0.0), RISE4=(0.0, 0.0, 0.004, 0.0))

ECO_CODE = """
jak_eco_crate:                      # replaces bl CRATE_CONTENTS in the crate update (r3 the crate)
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    mr 31, 3
    bl {CRATE_CONTENTS}
    lis 30, {STATE_HA}
    addi 30, 30, {STATE_LO}
    lbz 4, {J_APPLIED}(30)
    cmpwi 4, 0
    beq jec_out
    bl jak_rand                     # r3 = 0..99: the eco, or none
    li 7, {ECO_YELLOW}
    cmpwi 3, {YELLOW_PCT}
    blt jec_kind
    li 7, {ECO_BLUE}
    cmpwi 3, {YELLOW_PCT} + {BLUE_PCT}
    blt jec_kind
    li 7, {ECO_RED}
    cmpwi 3, {YELLOW_PCT} + {BLUE_PCT} + {RED_PCT}
    bge jec_out
jec_kind:
    addi 5, 30, {J_CLUSTERS}        # a free cluster (or none: no eco)
    li 6, {CLUSTER_MAX}
    mtctr 6
jec_find:
    lwz 6, 0x14(5)
    cmpwi 6, 0
    beq jec_put
    addi 5, 5, {CLUSTER_SIZE}
    bdnz jec_find
    b jec_out
jec_put:
    lis 4, {POOL_HA}
    addi 4, 4, {POOL_LO}
    lfs 1, 0x10(31)                 # above the crate's place
    stfs 1, 0(5)
    lfs 1, 0x14(31)
    stfs 1, 4(5)
    lfs 1, 0x18(31)
    lfs 2, {P_CLUSTER_UP}(4)
    fadds 1, 1, 2
    stfs 1, 8(5)
    lfs 1, {P_ONE}(4)
    stfs 1, 0xc(5)
    stw 7, 0x10(5)
    li 6, {CLUSTER_FRAMES}
    stw 6, 0x14(5)
jec_out:
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_rand:                           # -> r3 0..99 (xorshift32 in J_RNG, seeded from the frame counter)
    lis 5, {STATE_HA}
    addi 5, 5, {STATE_LO}
    lwz 3, {J_RNG}(5)
    cmpwi 3, 0
    bne jr_go
    lis 3, {FRAME_COUNTER_HA}
    lwz 3, {FRAME_COUNTER_LO}(3)
    ori 3, 3, 0x2545
jr_go:
    slwi 4, 3, 13
    xor 3, 3, 4
    srwi 4, 3, 17
    xor 3, 3, 4
    slwi 4, 3, 5
    xor 3, 3, 4
    stw 3, {J_RNG}(5)
    li 4, 100
    divwu 6, 3, 4
    mullw 6, 6, 4
    subf 3, 6, 3
    blr

jak_puff:                           # (r3 place vec4, r4 velocity vec4, r5 colour, r6 end colour, r7 frames, f1 size,
    mflr 0                          # f2 scatter): one of the game's glowing puffs
    std 0, 0x10(1)
    stdu 1, -0x90(1)
    mr 8, 7
    addi 9, 7, 5
    li 7, 0
    li 10, 0
    li 0, 2                         # generation 2: no grey children
    std 0, 0x70(1)
    li 0, 0
    std 0, 0x78(1)
    bl {PUFF}
    addi 1, 1, 0x90
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_burst:                          # (r3 place vec4): yellow eco's burst
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    mr 31, 3
    li 30, 8
jb_loop:
    mr 3, 31
    addi 4, 29, {P_ZERO4}
    lis 5, {BURST_COLOUR_HA}
    addi 5, 5, {BURST_COLOUR_LO}
    lis 6, {BURST_END_HA}
    addi 6, 6, {BURST_END_LO}
    li 7, {BURST_PUFF_FRAMES}
    lfs 1, {P_BURST_SIZE}(29)
    lfs 2, {P_BURST_SCATTER}(29)
    bl jak_puff
    addi 30, 30, -1
    cmpwi 30, 0
    bgt jb_loop
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_eco_fire:                       # (r3 the move): yellow eco's blast, on a spin kick's, air spin kick's or punch's
    lis 5, {STATE_HA}               # first hit frame. r29 pool
    addi 5, 5, {STATE_LO}
    lwz 6, {J_ECO_KIND}(5)
    cmpwi 6, {ECO_YELLOW}
    bnelr
    cmpwi 3, {MOVE_SPIN}
    beq jef_go
    cmpwi 3, {MOVE_AIRSPIN}
    beq jef_go
    cmpwi 3, {MOVE_PUNCH}
    bnelr
jef_go:
    addi 5, 5, {J_BLASTS}           # a free blast (or the first one again)
    mr 7, 5
    li 6, {BLAST_MAX}
    mtctr 6
jef_find:
    lwz 6, 0x20(5)
    cmpwi 6, 0
    beq jef_put
    addi 5, 5, {BLAST_SIZE}
    bdnz jef_find
    mr 5, 7
jef_put:
    lis 6, {HERO_HA}
    addi 6, 6, {HERO_LO}
    lwz 7, 0x2080(6)                # his facing: the moby's forward row, flat
    lfs 3, 0xc0(7)
    lfs 4, 0xc4(7)
    lfs 0, {P_BLAST_SPEED}(29)
    fmuls 5, 3, 0
    stfs 5, 0x10(5)
    fmuls 5, 4, 0
    stfs 5, 0x14(5)
    lfs 5, {P_ZERO}(29)
    stfs 5, 0x18(5)
    stfs 5, 0x1c(5)
    lfs 0, {P_BLAST_AHEAD}(29)      # where it starts: ahead of him at his middle
    lfs 5, 0x80(6)
    fmadds 5, 3, 0, 5
    stfs 5, 0(5)
    lfs 5, 0x84(6)
    fmadds 5, 4, 0, 5
    stfs 5, 4(5)
    lfs 5, 0x88(6)
    lfs 0, {P_BLAST_UP}(29)
    fadds 5, 5, 0
    stfs 5, 8(5)
    lfs 5, {P_ONE}(29)
    stfs 5, 0xc(5)
    li 6, {BLAST_FRAMES}
    stw 6, 0x20(5)
    blr

jak_eco_frame:                      # each frame while Jak is on, from jak_moves_post: r31 state, r30 hero, r29 pool
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0xb0(1)
    std 28, 0x80(1)
    std 27, 0x88(1)
    std 26, 0x90(1)
    addi 28, 31, {J_CLUSTERS}       # --- clusters: glow, fade, picked up
    li 27, {CLUSTER_MAX}
jef_cluster:
    lwz 4, 0x14(28)
    cmpwi 4, 0
    beq jef_next_cluster
    addi 4, 4, -1
    stw 4, 0x14(28)
    lfs 1, 0(28)                    # within PICK_R of his middle: his
    lfs 2, 0x80(30)
    fsubs 1, 1, 2
    fmuls 3, 1, 1
    lfs 1, 4(28)
    lfs 2, 0x84(30)
    fsubs 1, 1, 2
    fmadds 3, 1, 1, 3
    lfs 1, 8(28)
    lfs 2, 0x88(30)
    fsubs 1, 1, 2
    lfs 2, {P_HERO_MID}(29)
    fsubs 1, 1, 2
    fmadds 3, 1, 1, 3
    lfs 2, {P_PICK_R2}(29)
    fcmpu 0, 3, 2
    bge jef_glow
    lwz 4, 0x10(28)
    stw 4, {J_ECO_KIND}(31)
    li 4, {ECO_FRAMES}
    stw 4, {J_ECO_T}(31)
    li 4, 0
    stw 4, 0x14(28)
    mr 3, 28
    bl jak_burst
    b jef_next_cluster
jef_glow:
    mr 3, 28
    addi 4, 29, {P_RISE4}
    lis 5, {CLUSTER_COLOUR_HA}
    addi 5, 5, {CLUSTER_COLOUR_LO}
    lis 6, {CLUSTER_END_HA}
    addi 6, 6, {CLUSTER_END_LO}
    lwz 7, 0x10(28)
    cmpwi 7, {ECO_RED}
    bne jef_cluster_blue
    lis 5, {RED_COLOUR_HA}
    addi 5, 5, {RED_COLOUR_LO}
    lis 6, {RED_END_HA}
    addi 6, 6, {RED_END_LO}
jef_cluster_blue:
    cmpwi 7, {ECO_BLUE}
    bne jef_cluster_puff
    lis 5, {BLUE_COLOUR_HA}
    addi 5, 5, {BLUE_COLOUR_LO}
    lis 6, {BLUE_END_HA}
    addi 6, 6, {BLUE_END_LO}
jef_cluster_puff:
    li 7, {CLUSTER_PUFF_FRAMES}
    lfs 1, {P_CLUSTER_SIZE_P}(29)
    lfs 2, {P_CLUSTER_SCATTER}(29)
    bl jak_puff
jef_next_cluster:
    addi 28, 28, {CLUSTER_SIZE}
    addi 27, 27, -1
    cmpwi 27, 0
    bgt jef_cluster
    lwz 4, {J_ECO_T}(31)            # --- the eco on him: runs out, glows
    cmpwi 4, 0
    beq jef_blasts
    addi 4, 4, -1
    stw 4, {J_ECO_T}(31)
    cmpwi 4, 0
    bne jef_on
    stw 4, {J_ECO_KIND}(31)
    b jef_blasts
jef_on:                             # the bolt count stays shown (the meter is under it): set up as a bolt's pickup
    lis 5, {HUD_WIDGETS_HA}         # does (HUD_SHOW) when it is not, and kept shown by its own update: it shows
    addi 5, 5, {HUD_WIDGETS_LO} + {BOLT_WIDGET} * 0x90    # itself when the count is not the one it saw last (+0x74)
    lwz 6, 0xc(5)
    lis 7, {BOLT_COUNT_HA}
    addi 7, 7, {BOLT_COUNT_LO}
    cmpw 6, 7
    beq jef_seen
    li 3, {BOLT_WIDGET}
    li 4, {BOLT_ICON}
    lis 5, {BOLT_W_INIT_HA}
    addi 5, 5, {BOLT_W_INIT_LO}
    lis 6, {BOLT_W_UPDATE_HA}
    addi 6, 6, {BOLT_W_UPDATE_LO}
    lis 7, {BOLT_W_DRAW_HA}
    addi 7, 7, {BOLT_W_DRAW_LO}
    lis 8, {BOLT_COUNT_HA}
    addi 8, 8, {BOLT_COUNT_LO}
    lis 9, {BOLT_MAX_HA}
    addi 9, 9, {BOLT_MAX_LO}
    bl {HUD_SHOW}
    b jef_puff_side
jef_seen:
    lwz 6, 0(7)
    addi 6, 6, -1
    stw 6, 0x74(5)
jef_puff_side:                      # a glow puff a frame at his left or right (by the frame), at his middle
    lwz 4, {J_ECO_T}(31)
    andi. 4, 4, 1
    lfs 3, {P_GLOW_SIDE}(29)
    beq jef_side
    fneg 3, 3
jef_side:
    lwz 5, 0x2080(30)               # his left: the moby's forward row turned (-fy, fx)
    lfs 4, 0xc0(5)
    lfs 5, 0xc4(5)
    lfs 1, 0x80(30)
    fnmsubs 1, 5, 3, 1
    stfs 1, 0x70(1)
    lfs 1, 0x84(30)
    fmadds 1, 4, 3, 1
    stfs 1, 0x74(1)
    lfs 1, 0x88(30)
    lfs 2, {P_HERO_MID}(29)
    fadds 1, 1, 2
    stfs 1, 0x78(1)
    lfs 1, {P_ONE}(29)
    stfs 1, 0x7c(1)
    addi 3, 1, 0x70
    addi 4, 29, {P_RISE4}
    lis 5, {GLOW_COLOUR_HA}
    addi 5, 5, {GLOW_COLOUR_LO}
    lis 6, {GLOW_END_HA}
    addi 6, 6, {GLOW_END_LO}
    lwz 7, {J_ECO_KIND}(31)
    cmpwi 7, {ECO_RED}
    bne jef_glow_blue
    lis 5, {RED_GLOW_HA}
    addi 5, 5, {RED_GLOW_LO}
    lis 6, {RED_GLOW_END_HA}
    addi 6, 6, {RED_GLOW_END_LO}
jef_glow_blue:
    cmpwi 7, {ECO_BLUE}
    bne jef_glow_puff
    lis 5, {BLUE_GLOW_HA}
    addi 5, 5, {BLUE_GLOW_LO}
    lis 6, {BLUE_GLOW_END_HA}
    addi 6, 6, {BLUE_GLOW_END_LO}
jef_glow_puff:
    li 7, {GLOW_PUFF_FRAMES}
    lfs 1, {P_GLOW_SIZE}(29)
    lfs 2, {P_GLOW_SCATTER}(29)
    bl jak_puff
    lwz 4, {J_ECO_KIND}(31)
    cmpwi 4, {ECO_BLUE}
    bne jef_blasts
    bl jak_blue
jef_blasts:                         # --- blasts: fly, glow, hit
    addi 28, 31, {J_BLASTS}
    li 27, {BLAST_MAX}
jef_blast:
    lwz 4, 0x20(28)
    cmpwi 4, 0
    beq jef_next_blast
    addi 4, 4, -1
    stw 4, 0x20(28)
    lfs 1, 0(28)
    lfs 2, 0x10(28)
    fadds 1, 1, 2
    stfs 1, 0(28)
    lfs 1, 4(28)
    lfs 2, 0x14(28)
    fadds 1, 1, 2
    stfs 1, 4(28)
    lfs 1, 8(28)
    lfs 2, 0x18(28)
    fadds 1, 1, 2
    stfs 1, 8(28)
    li 26, 2
jef_trail:
    mr 3, 28
    addi 4, 29, {P_ZERO4}
    lis 5, {BLAST_COLOUR_HA}
    addi 5, 5, {BLAST_COLOUR_LO}
    lis 6, {BLAST_END_HA}
    addi 6, 6, {BLAST_END_LO}
    li 7, {BLAST_PUFF_FRAMES}
    lfs 1, {P_BLAST_SIZE_P}(29)
    lfs 2, {P_BLAST_SCATTER}(29)
    bl jak_puff
    addi 26, 26, -1
    cmpwi 26, 0
    bgt jef_trail
    mr 3, 28
    lfs 1, {P_BLAST_R}(29)
    lfs 2, {P_BLAST_DAMAGE}(29)
    bl jak_hit
    cmpwi 3, 0
    ble jef_next_blast
    li 4, 0                         # it met something: a burst there, and it is over
    stw 4, 0x20(28)
    mr 3, 28
    bl jak_burst
jef_next_blast:
    addi 28, 28, {BLAST_SIZE}
    addi 27, 27, -1
    cmpwi 27, 0
    bgt jef_blast
    ld 28, 0x80(1)
    ld 27, 0x88(1)
    ld 26, 0x90(1)
    addi 1, 1, 0xb0
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_blue:                           # blue eco's frame: r31 state, r30 hero, r29 pool
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0xa0(1)
    std 28, 0x80(1)
    std 27, 0x88(1)
    lwz 4, 0x2084(30)               # running: the run's target speed x BLUE_RUN (when he goes slower than that)
    cmpwi 4, 2
    bne jbl_crates
    lfs 1, 0x190(30)
    lfs 2, {P_BLUE_RUN}(29)
    fmuls 1, 1, 2
    lfs 2, 0x194(30)
    fcmpu 0, 2, 1
    bge jbl_crates
    stfs 1, 0x194(30)
jbl_crates:
    lfs 1, 0x80(30)                 # crates break on touch
    stfs 1, 0x70(1)
    lfs 1, 0x84(30)
    stfs 1, 0x74(1)
    lfs 1, 0x88(30)
    lfs 2, {P_HERO_MID}(29)
    fadds 1, 1, 2
    stfs 1, 0x78(1)
    lfs 1, {P_ONE}(29)
    stfs 1, 0x7c(1)
    addi 3, 1, 0x70
    lfs 1, {P_TOUCH_R}(29)
    bl jak_crates
    lis 28, {MOBY_FIRST_HA}         # orbs lying within PULL_R fly to him
    lwz 28, {MOBY_FIRST_LO}(28)
    lis 27, {MOBY_LAST_HA}
    lwz 27, {MOBY_LAST_LO}(27)
    cmpwi 28, 0
    beq jbl_out
jbl_moby:
    cmplw 28, 27
    bgt jbl_out
    lbz 4, 0x20(28)
    cmpwi 4, {BOLT_LYING}
    bne jbl_next
    lhz 4, 0xa6(28)
    addi 4, 4, -0xd
    cmplwi 4, 4
    bge jbl_next
    lfs 1, 0x10(28)
    lfs 2, 0x80(30)
    fsubs 1, 1, 2
    fmuls 3, 1, 1
    lfs 1, 0x14(28)
    lfs 2, 0x84(30)
    fsubs 1, 1, 2
    fmadds 3, 1, 1, 3
    lfs 1, 0x18(28)
    lfs 2, 0x88(30)
    fsubs 1, 1, 2
    fmadds 3, 1, 1, 3
    lfs 2, {P_PULL_R2}(29)
    fcmpu 0, 3, 2
    bge jbl_next
    mr 3, 28
    lwz 4, 0x2080(30)
    lfs 1, {P_ZERO}(29)
    fmr 2, 1
    bl {PULL_BOLT}
jbl_next:
    addi 28, 28, 0x100
    b jbl_moby
jbl_out:
    ld 28, 0x80(1)
    ld 27, 0x88(1)
    addi 1, 1, 0xa0
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_meter:                          # at METER_HOOK, the end of the bolt count's draw (r31 the widget): the eco meter
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x90(1)
    std 30, 0x70(1)
    lis 9, {STATE_HA}
    addi 9, 9, {STATE_LO}
    lbz 4, {J_APPLIED}(9)
    cmpwi 4, 0
    beq jm_out
    lwz 4, {J_ECO_T}(9)
    cmpwi 4, 0
    ble jm_out
    lwz 4, 0xc(31)                  # (the bolt count's widget only)
    lis 5, {BOLT_COUNT_HA}
    addi 5, 5, {BOLT_COUNT_LO}
    cmpw 4, 5
    bne jm_out
    lwz 30, {J_ECO_KIND}(9)
    lwz 5, 0x50(31)                 # the strip: under the count and its icon
    addi 3, 5, -{METER_LEFT}
    addi 5, 5, -{METER_RIGHT}
    lwz 4, 0x54(31)
    lwz 6, 0x5c(31)
    add 4, 4, 6
    addi 4, 4, {METER_BELOW}
    addi 6, 4, {METER_H}
    extsw 3, 3
    extsw 4, 4
    extsw 5, 5
    extsw 6, 6
    lis 7, {METER_BACK_HA}
    addi 7, 7, {METER_BACK_LO}
    clrldi 7, 7, 32
    li 8, 0
    bl {FILL_RECT}
    lis 9, {STATE_HA}               # the eco left
    addi 9, 9, {STATE_LO}
    lwz 5, {J_ECO_T}(9)
    mulli 5, 5, {METER_LEFT} - {METER_RIGHT}
    li 6, {ECO_FRAMES}
    divw 5, 5, 6
    lwz 3, 0x50(31)
    addi 3, 3, -{METER_LEFT}
    add 5, 3, 5
    lwz 4, 0x54(31)
    lwz 6, 0x5c(31)
    add 4, 4, 6
    addi 4, 4, {METER_BELOW}
    addi 6, 4, {METER_H}
    extsw 3, 3
    extsw 4, 4
    extsw 5, 5
    extsw 6, 6
    lis 7, {METER_YELLOW_HA}
    addi 7, 7, {METER_YELLOW_LO}
    cmpwi 30, {ECO_BLUE}
    bne jm_red
    lis 7, {METER_BLUE_HA}
    addi 7, 7, {METER_BLUE_LO}
jm_red:
    cmpwi 30, {ECO_RED}
    bne jm_colour
    lis 7, {METER_RED_HA}
    addi 7, 7, {METER_RED_LO}
jm_colour:
    clrldi 7, 7, 32
    li 8, 0
    bl {FILL_RECT}
jm_out:
    ld 30, 0x70(1)
    addi 1, 1, 0x90
    ld 0, 0x10(1)
    mtlr 0
    lwz 3, 0x58(31)                 # what METER_HOOK did
    blr
"""
