import sys,struct,time,math
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import live
H=0x969ce0; S=0x1606320
GOLD=[(177.1,227.4,50.0),(262.5,124.6,34.1),(278.6,394.5,88.9)]
def crates():
    beg=live.u32(0xa390a0); end=live.u32(0xa390a4); d=live.read(beg,end-beg+0x100); out=[]
    for o in range(0,len(d),0x100):
        if d[o+0x20]!=1 or struct.unpack_from('>H',d,o+0xa6)[0]!=0x1f4: continue
        out.append((beg+o, struct.unpack_from('>3f',d,o+0x10)))
    return out
def kick(m,p,dist,kind):
    live.write(S+0x5c0, struct.pack('>2I',kind,600 if kind else 0))
    for k in range(8): live.write(S+0x600+0x20*k+0x14, struct.pack('>I',0))
    live.write(H+0x80, struct.pack('>3f', p[0]-dist, p[1], p[2]+0.1)); mm=live.u32(H+0x2080)
    live.write(H+0x98, struct.pack('>f',0.0)); live.write(mm+0x48, struct.pack('>f',0.0)); time.sleep(1.2)
    st=live.u32(H+0x2084); z=struct.unpack('>f', live.read(H+0x88,4))[0]
    live.peek(f"w {S+0x3c0:x} 00000080", f"w {S+0x3c4:x} 00000001"); time.sleep(0.1)
    live.peek(f"w {S+0x3c0:x} 00000000", f"w {S+0x3c4:x} 00000000"); time.sleep(0.6)
    return live.read(m+0x20,1)!=b'\x01', st, round(z-p[2],2)
hp=struct.unpack('>3f', live.read(H+0x80,12))
cs=sorted(crates(), key=lambda c: math.dist(c[1],hp))
cs=[c for c in cs if min(math.dist(c[1],g) for g in GOLD)>12 and all(math.dist(c[1],q)>2.2 for mm,q in cs if mm!=c[0])]
plan=[(float(a.split(':')[0]), int(a.split(':')[1])) for a in sys.argv[1:]]
for (dist,kind),(m,p) in zip(plan,cs):
    broke,st,dz=kick(m,p,dist,kind)
    print(f"{'red' if kind==3 else 'plain'} at {dist}: {'broke' if broke else 'stands'} (crate {hex(m)}, his state {st}, height vs crate {dz})")
live.write(S+0x5c0, struct.pack('>2I',0,0))
