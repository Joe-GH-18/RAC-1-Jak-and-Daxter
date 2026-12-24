"""Jak 1's pickups in place of RC1's while Jak is on (SPEC 2.4, 3.6): Precursor orbs for bolts, power cells for gold
bolts (assets.SWAPS).

Each such class's model keeps everything of its own (its update, spin, pickup, value) but its mesh: at each level
load (jak_fixup) jak_orb_level notes the model and a copy of its mesh header, and while Jak's look is applied the
header points at the Jak 1 model's groups, the class's own vertex set and the model's indices (installed by
jak_install with Jak's mesh; the textures are among Jak's entries; SWAP_TABLE in the data says which are whose).
The second group list (+4, a second pass of the bolts' metal) is left out. Off, the copy goes back.
"""
from . import assets

SWAP_COUNT = len(assets.SWAPS)
SWAP_ENTRY = assets.SWAP_ENTRY

# State block words (mods/game.py STATE)
J_ORB_MODEL = 0x500                # the classes' models in this level, SWAPS order (0 = not in it)
J_ORB_RMESH = 0x520                # their mesh headers as the level has them (0x20 each)
assert J_ORB_MODEL + 4 * SWAP_COUNT <= J_ORB_RMESH and J_ORB_RMESH + 0x20 * SWAP_COUNT <= 0x5E0

ORB_CODE = """
jak_orb_level:                      # (r3 a model, r4 its class) just fixed up: one of SWAPS' is noted (and swapped
    lis 5, {SWAP_TABLE_HA}          # if Jak is on)
    addi 5, 5, {SWAP_TABLE_LO}
    li 6, 0
jol_find:
    lwz 7, 0(5)
    cmpw 7, 4
    beq jol_found
    addi 5, 5, {SWAP_ENTRY}
    addi 6, 6, 1
    cmpwi 6, {SWAP_COUNT}
    blt jol_find
    blr
jol_found:
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    mr 30, 6
    lis 31, {STATE_HA}
    addi 31, 31, {STATE_LO}
    slwi 5, 6, 2
    add 5, 5, 31
    stw 3, {J_ORB_MODEL}(5)
    lwz 4, 0(3)                     # its mesh header
    slwi 3, 30, 5
    add 3, 3, 31
    addi 3, 3, {J_ORB_RMESH}
    li 5, 0x20
    bl {COPY}
    lbz 4, {J_APPLIED}(31)
    cmpwi 4, 0
    beq jol_out
    mr 3, 30
    li 4, 1
    bl jak_orb_set
jol_out:
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_orbs:                           # (r3 1 = Jak 1's, 0 = RC1's) on every SWAPS model of the level
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    std 31, 0x70(1)
    std 30, 0x78(1)
    mr 31, 3
    li 30, 0
jos_loop:
    mr 3, 30
    mr 4, 31
    bl jak_orb_set
    addi 30, 30, 1
    cmpwi 30, {SWAP_COUNT}
    blt jos_loop
    ld 31, 0x70(1)
    ld 30, 0x78(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_orb_set:                        # (r3 the class's row in SWAPS, r4 1 = Jak 1's mesh, 0 = its own)
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x70(1)
    lis 9, {STATE_HA}
    addi 9, 9, {STATE_LO}
    slwi 5, 3, 2
    add 5, 5, 9
    lwz 5, {J_ORB_MODEL}(5)
    cmpwi 5, 0
    beq jos_out
    lwz 5, 0(5)                     # r5 = its mesh header
    cmpwi 4, 0
    bne jos_swap
    mr 6, 3                         # its own: the copy back
    mr 3, 5
    slwi 4, 6, 5
    add 4, 4, 9
    addi 4, 4, {J_ORB_RMESH}
    li 5, 0x20
    bl {COPY}
    b jos_out
jos_swap:
    lwz 10, {J_BASE}(9)             # r10 = the mod's block
    cmpwi 10, 0
    beq jos_out
    lis 8, {GCM_PTR_HA}
    lwz 8, {GCM_PTR_LO}(8)
    lwz 8, 0x4a8(8)                 # r8 = the graphics I/O base
    lis 7, {SWAP_TABLE_HA}          # r7 = its row
    addi 7, 7, {SWAP_TABLE_LO}
    mulli 6, 3, {SWAP_ENTRY}
    add 7, 7, 6
    lwz 6, 8(7)                     # the groups
    stw 6, 0(5)
    li 6, 0
    stw 6, 4(5)
    lis 6, {B_SWAP_GROUPS_HI}
    ori 6, 6, {B_SWAP_GROUPS_LO}
    add 6, 6, 10
    lwz 11, 4(7)
    add 6, 6, 11
    stw 6, 8(5)
    lis 6, {B_SWAP_VB_HI}           # its vertex set
    ori 6, 6, {B_SWAP_VB_LO}
    add 6, 6, 10
    lwz 11, 0xc(7)
    add 6, 6, 11
    subf 6, 8, 6
    stw 6, 0x10(5)
    lis 6, {B_SWAP_IB_HI}           # the model's indices
    ori 6, 6, {B_SWAP_IB_LO}
    add 6, 6, 10
    lwz 11, 0x10(7)
    add 6, 6, 11
    subf 6, 8, 6
    stw 6, 0x14(5)
    lwz 6, 0x14(7)
    sth 6, 0x18(5)
    sth 6, 0x1c(5)
    li 6, 0
    sth 6, 0x1a(5)
jos_out:
    addi 1, 1, 0x70
    ld 0, 0x10(1)
    mtlr 0
    blr
"""

INSTALL_ORB_CODE = """
    lis 3, {B_SWAP_GROUPS_HI}       # the pickups' groups (their entry numbers made the entries' addresses), vertices
    ori 3, 3, {B_SWAP_GROUPS_LO}    # and indices
    add 3, 30, 3
    lis 4, {SWAP_GROUPS_HA}
    addi 4, 4, {SWAP_GROUPS_LO}
    li 5, {SWAP_GROUPS_SIZE}
    bl {COPY}
    lis 4, {B_SWAP_GROUPS_HI}
    ori 4, 4, {B_SWAP_GROUPS_LO}
    add 4, 30, 4
    li 5, {SWAP_GROUP_COUNT}
    mtctr 5
ji_swap_group:
    lwz 5, 0(4)
    mulli 5, 5, 0x24
    add 5, 5, 30
    stw 5, 0(4)
    addi 4, 4, 0x10
    bdnz ji_swap_group
    lis 3, {B_SWAP_VB_HI}
    ori 3, 3, {B_SWAP_VB_LO}
    add 3, 30, 3
    lis 4, {SWAP_VERTS_HA}
    addi 4, 4, {SWAP_VERTS_LO}
    lis 5, {SWAP_VERTS_SIZE_HI}
    ori 5, 5, {SWAP_VERTS_SIZE_LO}
    bl {COPY}
    lis 3, {B_SWAP_IB_HI}
    ori 3, 3, {B_SWAP_IB_LO}
    add 3, 30, 3
    lis 4, {SWAP_INDICES_HA}
    addi 4, 4, {SWAP_INDICES_LO}
    lis 5, {SWAP_INDICES_SIZE_HI}
    ori 5, 5, {SWAP_INDICES_SIZE_LO}
    bl {COPY}
"""
