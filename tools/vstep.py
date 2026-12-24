#!/usr/bin/env python3
"""vstep.py BUTTON[+BUTTON] ... : presses through tools/vpad.py's virtual pad (RPCS3's own dialogs too), then a
screenshot of the game window to build/shot.png. "wait:S" pauses."""
import os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ingame
for arg in sys.argv[1:]:
    if arg.startswith("wait:"):
        time.sleep(float(arg[5:]))
    else:
        ingame.press(*arg.split("+"))
        time.sleep(0.6)
win = ingame.window()
if win:
    subprocess.run(["import", "-window", win, "-resize", "640x360", os.path.join(ingame.ROOT, "build", "shot.png")])
