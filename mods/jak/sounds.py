"""Jak's sounds (the user's choice, 2026-12-13: "Jak's grunts"): his effort sounds from Jak 1 on his moves, in place
of Ratchet's voice while Jak is on.

The sounds are Jak 1's own, from SBK/COMMON.SBK of the player's disc image (jakdata.sbk). That file is a 989snd
bank ('SBlk' version 1, little-endian), RC1's are its descendant, Sony's SCREAM ('klBS' version 5, big-endian), so
the build puts the chosen sounds into a bank of RC1's format (bank()): every grain kept with its wait (both count in
1/240 s), tones with their volume, centre note and fine as they are (both libraries pitch the same way, RC1 repo
tools/bank2wav.py), the random choice (989snd type 25 {choices, last, grains each}) as SCREAM's 0x30 {choices,
grains each, 0, choices - 1, 0, -1...}, the ADPCM samples copied. Both layouts are in NOTES.md (Jak's sounds);
the file comes out of the disc through OpenGOAL's extractor. Nothing of either game is in the patch: the bank is made
at build time.

In the game (SOUND_CODE):
  * jak_sound_frame (each frame Jak is on, from jak_moves_post) loads the bank once (BANK_LOAD_FROM_MEM; the
    library relocates it in place, so never twice; the handle stays valid across levels), plays the sound of a
    move jak_start began (MOVE_SOUNDS), and jump-double when the game's double jump (state 0xe) begins.
  * jak_anim_sound replaces the game's play of an animation's sound trigger on the hero (0x8c130): while Jak is on
    Ratchet's voice there (VOICE) is muted or Jak's sound plays instead.
"""
import struct

from .. import game

# Jak 1's sounds the mod plays, by their names in COMMON.SBK: our sound k is the k-th
SOUNDS = ("jump-double", "jump-long", "spin-kick", "punch", "uppercut", "flop-down", "flop-land", "oof",
          "jak-deatha")
S = {name: k for k, name in enumerate(SOUNDS)}
NONE = 0xFF

# A move's sound as it begins (jak_start; moves.py MOVE_*). Jak 1 plays them from its art's effect frames at the
# moves' starts: spin-kick (also in the air), punch, uppercut, flop-down / flop-land, jump-long for the high jumps
MOVE_SOUNDS = {1: "spin-kick", 2: "spin-kick", 4: "jump-long", 5: "punch", 6: "uppercut", 7: "flop-down",
               8: "flop-land", 10: "jump-long"}

# Ratchet's model sound definitions that are his voice (spectra of level 3's bank, 2026-12-13: harmonic, falling
# pitch) and what Jak does there: 39 in the hit animations (16, 39..41) -> oof; 60 in the death (69) -> jak-deatha;
# 53, 54, 55 his attack efforts (slots 25, 43, 48, 103) -> nothing (Jak's own attacks bring his)
VOICE = {39: "oof", 60: "jak-deatha", 53: None, 54: None, 55: None}
VOICE_DEFS = 64                     # Ratchet's model has 64 definitions

BANK_LOAD_FROM_MEM = 0x60AE8C       # (r3 bank image, 16-aligned, writable) -> handle, 0 on failure
ANIM_SOUND_SITE = 0x8C130           # bl PLAY_MODEL_SOUND for an animation's sound trigger (r3 definition, r5 moby)
DOUBLE_JUMP_STATE = 0xE
VOLUME = 0x800                      # definition +0xc (Ratchet's own are 0x266..0x800)

# State block words (mods/game.py STATE)
J_SND_BANK, J_SND_STATE, J_SND_PEND = 0x8D4, 0x8D8, 0x8DC   # handle (-1 failed), the hero's last state, move + 1

DEFS_SIZE = 0x20 * len(SOUNDS)


def _sbk(data):
    """COMMON.SBK -> (names, sounds [(volume, [(type, wait, 32 bytes)])], sample chunk)."""
    count = struct.unpack_from("<I", data, 0x14)[0]
    names = [data[0x18 + 20 * k:0x18 + 20 * k + 16].split(b"\0")[0].decode() for k in range(count)]
    at = 0x18 + 20 * count
    at = data.index(b"SBlk", at) - 0x18                     # the file attributes {3, 2, block, size, samples, size}
    kind, chunks, block_off, block_size, sample_off, sample_size = struct.unpack_from("<6I", data, at)
    assert (kind, chunks) == (3, 2), "COMMON.SBK: not a 989snd bank as expected"
    block = data[at + block_off:at + block_off + block_size]
    assert block[:4] == b"SBlk" and struct.unpack_from("<I", block, 4)[0] == 1
    n = struct.unpack_from("<H", block, 0x16)[0]
    assert n == count
    first_sound, first_grain = struct.unpack_from("<II", block, 0x1C)
    sounds = []
    for k in range(n):
        vol, _group, _pan, grains, _limit, _flags, _pad, first = struct.unpack_from("<bbhbbBBI", block, first_sound + 12 * k)
        out = []
        for g in range(grains):
            p = first_grain + first + 0x28 * g
            typ, wait = struct.unpack_from("<Ii", block, p)
            out.append((typ, wait, block[p + 8:p + 0x28]))
        sounds.append((vol, out))
    return names, sounds, data[at + sample_off:at + sample_off + sample_size]


def _adpcm(samples, offset):
    """A sample's ADPCM frames from offset to its end flag (989snd tones give no size)."""
    end = offset
    while end + 16 <= len(samples):
        flags = samples[end + 1]
        end += 16
        if flags & 1:
            break
    return samples[offset:end]


def _tone_tail():
    # +0x18..+0x5f of an RC1 tone record: the same in every tone of RC1's banks (all 382 of level 1's)
    words = (0, 0x3F800000, 0x3F800000, 0xA, 0x34, 0, 0, 0x3F800000, 0, 0x3F800000, 0x3F800000, 0x3F800000, 0, 1,
             0x3F800000, 0, 0, 0)
    return struct.pack(">18I", *words)


def bank(sbk):
    """RC1's bank (the file: 8 words, then the block, then the samples) of SOUNDS from Jak 1's COMMON.SBK."""
    names, sounds, samples = _sbk(sbk)
    picked = [sounds[names.index(name)] for name in SOUNDS]
    tail = _tone_tail()
    out_samples, placed = bytearray(), {}
    records, grains, heads = bytearray(), bytearray(), []
    for vol, gl in picked:
        heads.append((vol, len(gl), len(grains)))
        for typ, wait, d in gl:
            if typ == 1:                    # tone {priority, volume, note, fine, pan, map, ..., ADSR, flags, VAG}
                offset = struct.unpack_from("<I", d, 0x10)[0]
                if offset not in placed:
                    adpcm = _adpcm(samples, offset)
                    placed[offset] = (len(out_samples), len(adpcm))
                    out_samples += adpcm + bytes(-len(adpcm) % 16)
                at, size = placed[offset]
                pan = struct.unpack_from("<h", d, 4)[0]
                rec = struct.pack(">BBBBhBB", d[0], d[1], d[2], d[3], pan, d[6], d[7])
                rec += bytes([d[8], d[9]]) + struct.pack(">HHH", 0x80FF, 0xDFE0, 0xC301) + struct.pack(">II", at, size)
                kind, data = 1, rec + tail
            elif typ == 25:                 # pick one of the next d[0] choices, d[2] grains each
                choices, each = d[0], max(1, d[2])
                kind, data = 0x30, bytes([choices, each, 0, choices - 1, 0]) + b"\xff" * 16 + bytes(3)
            else:
                raise ValueError(f"COMMON.SBK: grain type {typ} in a sound of SOUNDS")
            grains += struct.pack(">II", kind << 24 | len(records), max(0, wait))
            records += data + bytes(-len(data) % 8)
    count = len(SOUNDS)
    first_sound = 0x40
    first_grain = first_sound + 12 * count
    first_grain += -first_grain % 16
    grain_data = first_grain + len(grains)
    grain_data += -grain_data % 16
    block = bytearray(grain_data + len(records))
    block[0:4] = b"klBS"
    struct.pack_into(">IIIIHHHH", block, 4, 5, 0x4A414B, 0, 0, 0, count, len(grains) // 8, len(placed))
    struct.pack_into(">IIIIIIIII", block, 0x1C, first_sound, first_grain, 0x5040, len(out_samples), len(out_samples),
                     0, grain_data, 0, 0)
    for k, (vol, n, first) in enumerate(heads):
        struct.pack_into(">bBHBBHI", block, first_sound + 12 * k, vol, 0, 0, n, 0, 0, first)
    block[first_grain:first_grain + len(grains)] = grains
    block[grain_data:] = records
    block += bytes(-len(block) % 16)
    sample_off = 0x20 + len(block)
    head = struct.pack(">8I", 3, 2, 0x20, len(block), sample_off, len(out_samples), 0, 0)
    return head + bytes(block) + bytes(out_samples)


def definitions():
    """Our sound definitions in Ratchet's format (+4 range 64, +0xc volume, +0x18 2, +0x1a the bank's sound,
    +0x1c the bank's handle, written when it is loaded)."""
    return b"".join(struct.pack(">IfIIIIHHI", 0, 64.0, 0, VOLUME, 0, 0, 2, k, 0) for k in range(len(SOUNDS)))


def blob(sbk):
    """What the build embeds (rw2): our definitions, then the bank (16-aligned)."""
    defs = definitions()
    return defs + bytes(-len(defs) % 16) + bank(sbk)


def pool():
    moves = bytearray([NONE] * 16)
    for move, name in MOVE_SOUNDS.items():
        moves[move] = S[name]
    voice = bytearray([NONE] * VOICE_DEFS)          # NONE the game's own, 0xfe nothing, else ours
    for d, name in VOICE.items():
        voice[d] = 0xFE if name is None else S[name]
    return dict(SOUND_MOVES=bytes(moves), SOUND_VOICE=bytes(voice))


SOUND_CODE = """
jak_sound_frame:                    # each frame Jak is on (jak_moves_post): r31 state, r30 hero, r29 pool
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    lwz 3, {J_SND_BANK}(31)         # the bank: loaded once
    cmpwi 3, 0
    bne jsf_known
    lis 3, {JSND_HA}
    addi 3, 3, {JSND_LO}
    addi 3, 3, {JSND_BANK_OFF}
    bl {BANK_LOAD_FROM_MEM}
    cmpwi 3, 0
    bne jsf_loaded
    li 3, -1
jsf_loaded:
    stw 3, {J_SND_BANK}(31)
    lis 4, {JSND_HA}                # every definition plays from it
    addi 4, 4, {JSND_LO}
    li 5, {SOUND_COUNT}
    mtctr 5
jsf_handles:
    stw 3, 0x1c(4)
    addi 4, 4, 0x20
    bdnz jsf_handles
jsf_known:
    lwz 4, 0x2084(30)               # the game's double jump begins: jump-double
    lwz 5, {J_SND_STATE}(31)
    stw 4, {J_SND_STATE}(31)
    cmpw 4, 5
    beq jsf_move
    cmpwi 4, {DOUBLE_JUMP_STATE}
    bne jsf_move
    li 3, {S_JUMP_DOUBLE}
    bl jak_sound
jsf_move:
    lwz 4, {J_SND_PEND}(31)         # a move began (jak_start): its sound
    cmpwi 4, 0
    beq jsf_out
    li 3, 0
    stw 3, {J_SND_PEND}(31)
    addi 4, 4, -1
    cmplwi 4, 16
    bge jsf_out
    addi 5, 29, {P_SOUND_MOVES}
    lbzx 3, 5, 4
    cmpwi 3, {NONE}
    beq jsf_out
    bl jak_sound
jsf_out:
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_sound:                          # (r3 our sound) played on Jak (one-shot, following him)
    mflr 0
    std 0, 0x10(1)
    stdu 1, -0x80(1)
    std 31, 0x70(1)
    lis 4, {STATE_HA}
    addi 4, 4, {STATE_LO}
    lwz 4, {J_SND_BANK}(4)
    cmpwi 4, 0
    ble jsd_out                     # (not loaded, or it failed)
    cmplwi 3, {SOUND_COUNT}
    bge jsd_out
    lis 31, {HERO_HA}
    addi 31, 31, {HERO_LO}
    lwz 31, 0x2080(31)
    cmpwi 31, 0
    beq jsd_out
    lis 4, {JSND_HA}
    addi 4, 4, {JSND_LO}
    slwi 3, 3, 5
    add 3, 3, 4
    li 4, 0
    mr 5, 31
    li 6, 0
    li 7, 0x400
    bl {PLAY_SOUND_DEF}
    cmpwi 3, 0
    blt jsd_out
    addi 4, 3, 1                    # the voice follows him (as the game's play-model-sound does)
    mulli 4, 4, 0x70
    lis 5, {VOICES_HA}
    addi 5, 5, {VOICES_LO}
    add 5, 5, 4
    stw 31, 0x18(5)
jsd_out:
    ld 31, 0x70(1)
    addi 1, 1, 0x80
    ld 0, 0x10(1)
    mtlr 0
    blr

jak_anim_sound:                     # replaces bl PLAY_MODEL_SOUND at ANIM_SOUND_SITE (r3 definition, r4 flags, r5 moby):
    lis 6, {STATE_HA}               # an animation's sound trigger. With Jak on, on the hero, Ratchet's voice
    addi 6, 6, {STATE_LO}           # (SOUND_VOICE) is muted or becomes Jak's
    lbz 7, {J_APPLIED}(6)
    cmpwi 7, 0
    beq jas_game
    lis 7, {HERO_HA}
    addi 7, 7, {HERO_LO}
    lbz 8, {HERO_KIND}(7)
    cmpwi 8, 0
    bne jas_game
    lwz 8, 0x2080(7)
    cmpw 8, 5
    bne jas_game
    cmplwi 3, {VOICE_DEFS}
    bge jas_game
    lis 8, {POOL_HA}
    addi 8, 8, {POOL_LO}
    addi 8, 8, {P_SOUND_VOICE}
    lbzx 8, 8, 3
    cmpwi 8, {NONE}
    beq jas_game
    cmpwi 8, 0xFE
    beqlr
    mr 3, 8
    b jak_sound
jas_game:
    b {PLAY_MODEL_SOUND}
"""


def fields(addr):
    return {**game.pair("JSND", addr), "JSND_BANK_OFF": DEFS_SIZE + (-DEFS_SIZE % 16), "SOUND_COUNT": len(SOUNDS),
            "S_JUMP_DOUBLE": S["jump-double"], "NONE": NONE, "VOICE_DEFS": VOICE_DEFS,
            "BANK_LOAD_FROM_MEM": BANK_LOAD_FROM_MEM, "DOUBLE_JUMP_STATE": DOUBLE_JUMP_STATE,
            "J_SND_BANK": J_SND_BANK, "J_SND_STATE": J_SND_STATE, "J_SND_PEND": J_SND_PEND}
