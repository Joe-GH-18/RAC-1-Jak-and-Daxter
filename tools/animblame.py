#!/usr/bin/env python3
"""animblame.py [NAME ...]: which of Jak's joints the remaining mesh error of tools/animcheck.py sits on: per slot,
the vertices grouped by the joint that weighs most on them, the worst keyframe's error per group (Jak 1 cm), and
Daxter's joints one by one."""
import os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import animcheck, jakfit, rc1model  # noqa: E402
from mods.jak import assets  # noqa: E402


def main():
    fit = assets.fit()
    ref, dref = animcheck.Reference(fit.jak, "eichar"), animcheck.Reference(fit.dax, "sidekick")
    skel, mesh = animcheck.JakSkeleton(fit), animcheck.Mesh(fit)
    names = fit.jak.joint_names
    owner = mesh.m["j"][np.arange(len(mesh.p)), mesh.m["w"].argmax(1)]
    for label, data, times in animcheck.slots():
        if sys.argv[1:] and not any(a in label for a in sys.argv[1:]):
            continue
        per, dax = {}, {}
        for i, fr in enumerate(rc1model.decode(data)):
            if times[i] is None:
                continue
            anim, t = times[i]
            f = t * ref.speed(anim) * 60
            wr, wm = ref.pose(anim, f), animcheck.mod_pose(skel, fr)
            ve = np.linalg.norm(mesh.mod(wm) - fit.place(mesh.reference(wr)), axis=1) / fit.scale
            for j in np.unique(owner):
                e = ve[owner == j].max()
                if e > per.get(j, (0,))[0]:
                    per[j] = (e, i)
            dname = jakfit.sidekick_name(anim, fit.dax.animations)
            dw = dref.pose(dname, min(t * dref.speed(dname) * 60, dref.count(dname) - 1))
            seat = wr[names.index(jakfit.DAXTER_SEAT)][:3, 3]
            for k, nm in enumerate(dref.names[2:], 2):
                part = fit.dax_part_of.get(nm)
                if part is None:
                    continue
                want = fit.place(seat + dw[k][:3, 3])
                rest = fit.place(fit.dax_t(fit.dax_st_pos[nm]))
                got = wm[part][:3, :3] @ (fit.bind_q[part].T @ (rest - fit.bind[part])) + wm[part][:3, 3]
                e = np.linalg.norm(got - want) / fit.scale
                if e > dax.get(nm, (0,))[0]:
                    dax[nm] = (e, i)
        top = sorted(per.items(), key=lambda kv: -kv[1][0])
        print(f"{label}: " + ", ".join(f"{names[j]} {100 * e:.0f}" for j, (e, i) in top[:8]) +
              "  | under 2 cm: " + ", ".join(names[j] for j, (e, i) in top if e < 0.02)[:200])
        dtop = sorted(dax.items(), key=lambda kv: -kv[1][0])
        print("   daxter: " + ", ".join(f"{nm} {100 * e:.0f}" for nm, (e, i) in dtop[:8]))


if __name__ == "__main__":
    main()
