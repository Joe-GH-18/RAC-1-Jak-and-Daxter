"""Renders of the fit (SPEC 4: renders before the game): bind pose, Ratchet's animations and Jak's own on the
refitted skeleton, after a round trip through the RC1 animation encoder. -> build/fit_*.png"""
import sys, os, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import rc1model, jakfit
from render import render, sheet

fit = jakfit.Fit()
jm, dm = fit.jak_mesh(), fit.daxter_mesh()
sk = types.SimpleNamespace(n=fit.rsk.n, parent=fit.parent, offset=fit.offset, bind=fit.bind)

def skin(m, world):
    p = m['p_rc1']; out = np.zeros_like(p); w = m['weights'] / 255.0
    for k in range(4):
        b = m['bones'][:, k]; M = world[b]
        out += w[:, k:k+1] * (np.einsum('nij,nj->ni', M[:, :3, :3], p - sk.bind[b]) + M[:, :3, 3])
    return out

bj = jakfit.bake(fit.jak, jm); bd = jakfit.bake(fit.dax, dm)
print('groups', len(bj), len(bd))
def meshes(pj, pd):
    out = []
    for faces, t, _ in bj:
        out.append((ry(pj), jm['f'][faces], (jm['uv'], t)))
    for faces, t, _ in bd:
        out.append((ry(pd), dm['f'][faces], (dm['uv'], t)))
    return out
def ry(q): return np.stack([-q[:, 1], q[:, 2], q[:, 0]], -1)

def frame_world(fr, scale_ratchet):
    f = dict(fr)
    tr = {}
    for b, t in f['trans'].items():
        t = t / 1024.0
        tr[b] = t * fit.trans_scale[b] if scale_ratchet else t
    f['trans'] = tr
    return rc1model.pose(sk, f, transpose=True)

out = sys.argv[1] if len(sys.argv) > 1 else 'build/fit'
ident = {'q': np.tile([0, 0, 0, 1.0], (sk.n, 1)), 'scale': {}, 'trans': {}}
W = rc1model.pose(sk, ident, transpose=True)
imgs = [render(meshes(skin(jm, W), skin(dm, W)), 320, a, 0.1, label=f'bind {l}') for a, l in ((0, 'front'), (np.pi/2, 'side'), (np.pi*0.8, 'back 3/4'))]
for idx, fr, label in ((0, 0, 'R idle'), (7, 10, 'R jump'), (0x13, 6, 'R wrench'), (0x14, 0, 'R hyperstrike'), (2, 20, 'R anim 2')):
    a = rc1model.animation_bytes(1, idx); frs = rc1model.decode(a); f = frs[min(fr, len(frs)-1)]
    W = frame_world(f, True)
    imgs.append(render(meshes(skin(jm, W), skin(dm, W)), 320, np.pi*0.3, 0.1, label=f'{label} {idx:#x} f{fr}'))
names = sys.argv[2].split(',') if len(sys.argv) > 2 else ['eichar-attack-from-stance', 'eichar-duck-roll', 'eichar-wheel-flip', 'eichar-attack-uppercut', 'eichar-attack-punch', 'eichar-flop-down', 'eichar-attack-from-jump', 'eichar-run']
for nm in names:
    frames = fit.jak_frames(nm)
    data = jakfit.encode_animation(frames, 0.5, 0xff)
    dec = rc1model.decode(data)
    for k in (len(dec)//3, 2*len(dec)//3):
        W = frame_world(dec[k], False)
        imgs.append(render(meshes(skin(jm, W), skin(dm, W)), 320, np.pi*0.3, 0.1, label=f'{nm[7:]} {k}/{len(dec)}'))
sheet(imgs, 5).save(out + '.png'); print('wrote', out + '.png', 'scale', round(fit.scale, 3), 'verts', len(jm['p']), len(dm['p']), 'faces', len(jm['f']), len(dm['f']))
