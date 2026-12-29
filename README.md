# Jak and Daxter in Ratchet & Clank 1 HD

A mod that puts Jak, with Daxter on his shoulder, in Ratchet's place in the first Ratchet & Clank
in its PS3 HD version (**NPEA00385**) on RPCS3.

**This is source code. There is no ready patch file:** you build the mod yourself, from your own
discs. No game data is in this repository.

[Video](https://www.youtube.com/watch?v=DFLJ8i9sl7s)

| ![Jak on Kerwan, with bolts as Precursor orbs](docs/images/jak-kerwan.jpg) | ![Jak among Ratchet's enemies](docs/images/jak-hall.jpg) |
|---|---|
| Jak on Kerwan, with bolts as Precursor orbs | Jak among Ratchet's enemies |

## What it does

- Jak's model, textures and animations replace Ratchet's, and Daxter rides along. Ratchet's weapons
  and gadgets still work.
- Jak moves as in his own game: his speed, jumps and gravity, and the moves below.
- Bolts look like Precursor orbs and gold bolts like power cells.
- Some crates leave eco. Yellow: spin kick and punch fire a blast. Blue: he runs faster, orbs fly to
  him and crates near him break. Red: his hits are stronger.
- His own effort sounds play on his moves.

| Buttons | |
|---|---|
| L1 + R1 (or L2 + R2) held, then Select | Switch between Ratchet and Jak; the choice is kept in the save |
| Circle, with the wrench in hand | Spin kick, also in the air |
| Square | Punch |
| Square, crouched | Uppercut |
| Square, in the air | Dive |
| R1, running | Roll |
| Cross, during the roll | Roll jump |

## What you need

- **Ratchet & Clank 1 HD** (NPEA00385, or the European Trilogy disc): the decrypted executable
  (RPCS3: Utilities > Decrypt PS3 Binaries on `USRDIR/EBOOT.BIN`), with the game's folder
  `rc1/ps3data` next to it, as it is in `USRDIR`.
- A disc image (.iso) of your own **Jak and Daxter: The Precursor Legacy for the PS2**. The mod was
  made with the PAL disc (SCES-50361); others have not been tried.
- **OpenGOAL v0.3.9**, whose extractor reads that disc:
  [`opengoal-linux-v0.3.9.tar.gz`](https://github.com/open-goal/jak-project/releases/tag/v0.3.9).
  Put its file `extractor` at `opengoal/bin/extractor` and its folder `data` at `opengoal/data` in
  this folder.
- Linux and Python 3. Other systems have not been tried.

## Building

```
python -m venv .venv
.venv/bin/pip install -r requirements.txt
RC1_ELF=/path/to/USRDIR/EBOOT.elf JAK_ISO=/path/to/jak.iso .venv/bin/python build.py
```

That writes `build/EBOOT.elf`; it takes a few minutes. With `--install` it is also copied to
`EBOOT_JAK.elf` in RPCS3's folder of the game (`~/.config/rpcs3/dev_hdd0/game/NPEA00385/USRDIR`, or
the path in the variable `RPCS3_EBOOT`), next to the game's own `EBOOT.BIN`, which stays as it is.
Start `EBOOT_JAK.elf` with File > Boot SELF/ELF. `build.py --help` lists the options.

**Do not share what you build.** `build/`, the built executable and a patch file made with
`--export` contain data from your discs.

## Limits

- Made and tested on RPCS3 under Linux. It has not been tested on a console.
- The mod is built alone, not together with the author's other mods.
- The game crashed once in testing, and the cause was not found.

## Credits

The [OpenGOAL](https://github.com/open-goal/jak-project) team: their extractor reads the Jak 1 disc,
and their decompiled source was the reference for Jak's movement and the file formats. The mod does
not run on OpenGOAL.

Jak and Daxter and Ratchet & Clank are trademarks of Sony Interactive Entertainment; this project is
not affiliated with Sony, Naughty Dog or Insomniac Games.
