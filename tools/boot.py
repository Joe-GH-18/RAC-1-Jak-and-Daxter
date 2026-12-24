#!/usr/bin/env python3
"""boot.py: install build/EBOOT.elf where rpcs3_eboot.path says (an ELF of its own; the game's EBOOT.BIN is not
touched), restart RPCS3 under tools/trace.py with tools/vpad.py as the pad, and load the newest save (title: Start,
the menu: Down + Cross = Load Game, never New Game; RPCS3's save list: Cross; "Load this data?": Cross).
Exits 0 once frames run in the level. The saves are backed up first (tools/ingame.py)."""
import os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ingame

ROOT = ingame.ROOT


def shot(name="shot.png"):
    win = ingame.window()
    if win:
        subprocess.run(["import", "-window", win, "-resize", "640x360", os.path.join(ROOT, "build", name)])


def mean_brightness():
    from PIL import Image
    shot()
    im = Image.open(os.path.join(ROOT, "build", "shot.png")).convert("L")
    return sum(im.getdata()) / (im.width * im.height)


def main():
    if "--load" in sys.argv:            # RPCS3 is running at the title already
        return load()
    target = open(os.path.join(ROOT, "rpcs3_eboot.path")).readline().strip()
    shutil.copyfile(os.path.join(ROOT, "build", "EBOOT.elf"), target)
    ingame.say(f"installed to {target}")
    ingame.back_up_saves()
    ingame.restart(os.path.join(ROOT, "build", "trace.log"))
    load()


def load():
    for k in range(120):                # the intro movies until the title ("Press Start", build/ingame/title.png)
        if ingame.screen() == "title":
            break
        if k and k % 15 == 0:
            ingame.press("start")
        time.sleep(1)
    else:
        sys.exit("no title screen")
    time.sleep(1)
    ingame.press("start")
    time.sleep(2.5)
    ingame.press("down")                # the title menu: Load Game
    time.sleep(0.8)
    ingame.press("cross")
    time.sleep(3)
    ingame.press("cross")               # RPCS3's save list: the newest
    time.sleep(3)
    ingame.press("cross")               # Load this data? Yes
    for _ in range(90):
        if ingame.in_level():
            for _ in range(60):         # the landing scene: until he can be moved (state 0)
                if ingame.peek(0x969CE0 + 0x2084) == 0:
                    break
                time.sleep(0.5)
            ingame.say("in the level")
            time.sleep(1)
            shot()
            return
        time.sleep(1)
    shot()
    sys.exit("not in a level (build/shot.png)")


if __name__ == "__main__":
    main()
