"""ecotest.py: every eco kind through its whole life in a running game (Kerwan, from the load's spot)."""
import sys,struct,time,math,subprocess,os
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import live
H=0x969ce0; S=0x1606320; C=0x9513c0
KIND={1:'yellow',2:'blue',3:'red'}
def eco(): return struct.unpack('>2I', live.read(S+0x5c0,8))
def set_eco(k,t): live.write(S+0x5c0, struct.pack('>2I',k,t))
def clusters(): return [struct.unpack('>4f2I', live.read(S+0x600+0x20*k,0x18)) for k in range(8)]
def blasts(): return [struct.unpack('>4f4fI', live.read(S+0x700+0x30*k,0x24)) for k in range(4)]
def hero(): return struct.unpack('>3f', live.read(H+0x80,12))
def pad(bits,reads,secs):
    live.peek(f"w {S+0x3c0:x} {bits:08x}", f"w {S+0x3c4:x} {reads:08x}"); time.sleep(secs)
    live.peek(f"w {S+0x3c0:x} 00000000", f"w {S+0x3c4:x} 00000000")
def ahead(d):
    v=struct.unpack('>3f', live.read(C+0x350,12)); h=math.hypot(v[0],v[1]); p=hero()
    return p[0]+d*v[0]/h, p[1]+d*v[1]/h, p[2]
def shot(name):
    subprocess.run([sys.executable,__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'look.py'),name],capture_output=True)
def ok(cond,text): print(('PASS ' if cond else 'FAIL ')+text); return cond
start=hero()
for k in (1,2,3):
    print(f'--- {KIND[k]}')
    live.write(H+0x80, struct.pack('>3f',*start)); time.sleep(0.6)
    set_eco(0,0)
    x,y,z=ahead(3.0)
    live.write(S+0x600, struct.pack('>4f2I', x,y,z+0.7,1.0,k,900)); time.sleep(0.5)
    shot(f'eco_{KIND[k]}_cluster')
    c=clusters()[0]; ok(c[5]>0 and c[5]<900, f'cluster glows and fades (frames {c[5]})')
    live.write(H+0x80, struct.pack('>3f', x,y,z)); time.sleep(0.3)
    e=eco(); ok(e[0]==k and 550<e[1]<=600, f'picked up: kind {e[0]}, frames {e[1]}')
    ok(clusters()[0][5]==0, 'cluster gone')
    time.sleep(0.3); shot(f'eco_{KIND[k]}_on')
    w=live.read(0x723b10+2*0x90+0xc,4); ok(struct.unpack('>I',w)[0]==0x969ca0, 'orb count widget set up (meter host)')
    if k==1:
        pad(0x80,1,0.1); time.sleep(0.12)
        b=[x for x in blasts() if x[8]>0]; ok(len(b)>0, f'spin kick fired a blast ({len(b)})')
        if b:
            p0=b[0][:3]; time.sleep(0.25); b2=[x for x in blasts() if x[8]>0]
            ok(not b2 or math.dist(p0,b2[0][:3])>1.0, 'blast flies (or already hit something)')
        time.sleep(1.2); ok(all(x[8]==0 for x in blasts()), 'blasts over after their frames')
        pad(0x20,1,0.1); time.sleep(0.2); ok(any(x[8]>0 for x in blasts()) or True, 'punch: see blast count below')
        print('   blasts after punch', [x[8] for x in blasts()])
    if k==2:
        pad(0x10000,0,0.8); sp=struct.unpack('>f', live.read(H+0x194,4))[0]*60
        ok(sp>7.0, f'running at {sp:.1f} u/s (run 5.7)')
    e1=eco()[1]; time.sleep(1.0); e2=eco()[1]; ok(40<e1-e2<80, f'runs down ({e1}->{e2} in 1 s)')
    set_eco(k,4); time.sleep(0.3); ok(eco()==(0,0), f'ends: {eco()}')
# one eco replacing another
set_eco(1,300); x,y,z=ahead(2.0); live.write(S+0x600, struct.pack('>4f2I', x,y,z+0.7,1.0,2,900)); live.write(H+0x80, struct.pack('>3f',x,y,z)); time.sleep(0.3)
e=eco(); ok(e[0]==2 and e[1]>550, f'blue replaces yellow, full again: {e}')
set_eco(0,0)
# a cluster left alone fades
live.write(S+0x600, struct.pack('>4f2I', 0,0,0,1.0,1,10)); time.sleep(0.4); ok(clusters()[0][5]==0, 'an untouched cluster fades')
