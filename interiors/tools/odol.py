"""Minimal reader for Arma 3 binarized models (ODOL): geometry, floors, paths, memory points."""
import struct,sys
NAMES={1e13:'geometry',4e13:'geoPhysX',1e15:'memory',2e15:'landcontact',3e15:'roadway',4e15:'paths',5e15:'hitpoints',6e15:'viewgeo',7e15:'firegeo'}
def lodname(r):
    for k,v in NAMES.items():
        if abs(r-k)<k*1e-4: return v
    return 'r%g'%r
def lzo(src,i,outlen):
    out=bytearray(); t=src[i]
    def lit(n):
        nonlocal i
        out.extend(src[i:i+n]); i+=n
    def ext(base):
        nonlocal i
        n=base
        while src[i]==0: n+=255; i+=1
        n+=src[i]; i+=1
        return n
    def copy(dist,n):
        p=len(out)-dist
        if p<0: raise ValueError('lzo dist')
        if dist>=n: out.extend(out[p:p+n])
        else:
            for k in range(n): out.append(out[p+k])
    state=0
    if t>17:
        i+=1; n=t-17; lit(n); state=4 if n>=4 else n
    while True:
        t=src[i]; i+=1
        if t<16:
            if state==0:
                n=ext(15)+3 if t==0 else t+3
                lit(n); state=4; continue
            b=src[i]; i+=1
            if state==4: copy((b<<2)+(t>>2)+2049,3)
            else: copy((b<<2)+(t>>2)+1,2)
            state=t&3
        elif t>=64:
            b=src[i]; i+=1
            copy((b<<3)+((t>>2)&7)+1,(t>>5)+1); state=t&3
        elif t>=32:
            n=t&31; n=(ext(31) if n==0 else n)+2
            v=src[i]|src[i+1]<<8; i+=2
            copy((v>>2)+1,n); state=v&3
        else:
            h=(t&8)<<11; n=t&7; n=(ext(7) if n==0 else n)+2
            v=src[i]|src[i+1]<<8; i+=2
            d=h+(v>>2)
            if d==0: break
            copy(d+16384,n); state=v&3
        lit(state)
    if len(out)!=outlen: raise ValueError('lzo len %d %d'%(len(out),outlen))
    return bytes(out),i
class R:
    def __init__(s,b,v,p=0): s.b=b;s.v=v;s.p=p
    def f(s,fmt):
        r=struct.unpack_from('<'+fmt,s.b,s.p); s.p+=struct.calcsize('<'+fmt); return r if len(r)>1 else r[0]
    def z(s):
        e=s.b.index(b'\0',s.p); r=s.b[s.p:e].decode('latin1'); s.p=e+1; return r
    def comp(s,n):
        if n==0: return b''
        if s.f('B')==0: r=s.b[s.p:s.p+n]; s.p+=n; return r
        r,s.p=lzo(s.b,s.p,n); return r
    def arr(s,c,size): 
        n=s.f('I'); d=s.comp(n*size); return struct.unpack('<%d%s'%(len(d)//struct.calcsize(c),c),d)
    def vi(s): return s.arr('i',4) if s.v>=69 else s.arr('H',2)
    def cond(s,size):
        n=s.f('I')
        if s.f('B'): s.p+=size if n else 0
        else: s.comp(n*size)
def material(r):
    r.z(); v=r.f('I'); r.p+=4*24+4+16
    if v==3: r.p+=1
    if v>=6: r.z()
    if v>=4: r.p+=8
    ns=r.f('I') if v>6 else 1; nt=r.f('I') if v>8 else ns
    def st():
        if v>=5: r.f('I')
        r.z()
        if v>=8: r.f('I')
        if v>=11: r.f('B')
    for _ in range(ns): st()
    r.p+=52*nt
    if v>=10: st()
def lod(b,v,start):
    r=R(b,v,start); L={}
    L['proxies']=[]
    for _ in range(r.f('I')):
        n=r.z(); m=r.f('12f'); r.p+=16; L['proxies'].append((n,m))      # name, 3x3 turn (row vectors) + place: world = v @ turn + place
    n=r.f('I'); r.p+=4*n
    for _ in range(r.f('I')): n=r.f('I'); r.p+=4*n
    nv=r.f('I'); r.f('f'); r.f('II'); L['min']=r.f('3f'); L['max']=r.f('3f'); r.f('3f'); r.f('f')
    L['tex']=[r.z() for _ in range(r.f('I'))]
    for _ in range(r.f('I')): material(r)
    r.vi(); r.vi()
    nf=r.f('I'); r.f('I'); r.f('H'); F=[]
    for _ in range(nf):
        k=r.f('B'); F.append(r.f('%di'%k if v>=69 else '%dH'%k))
    L['faces']=F
    for _ in range(r.f('I')):
        r.p+=20; r.f('h'); r.f('I'); 
        if r.f('i')==-1: r.z()
        if v>=36:
            n=r.f('I'); r.p+=4*n
            if v>=67 and r.f('I')>=1: r.p+=44
    S={}
    for _ in range(r.f('I')):
        nm=r.z().lower(); fs=r.vi(); r.f('I'); r.f('B'); r.arr('I',4); vs=r.vi(); n=r.f('I'); r.comp(n); S[nm]=(fs,vs)
    L['sel']=S
    L['props']=dict((r.z(),r.z()) for _ in range(r.f('I')))
    for _ in range(r.f('I')): r.f('f'); n=r.f('I'); r.p+=12*n
    r.f('III'); r.f('B'); r.f('I')
    r.cond(4)
    def uv(): r.p+=16; r.cond(4)
    uv(); 
    for _ in range(r.f('I')-1): uv()
    n=r.f('I'); d=r.comp(12*n); L['v']=list(struct.iter_unpack('<3f',d))
    assert n==nv,(n,nv)
    return L
def load(path,want=None):
    b=open(path,'rb').read(); assert b[:4]==b'ODOL',b[:4]
    v=struct.unpack_from('<I',b,4)[0]; r=R(b,v,8)
    if v>=59: r.f('I')
    if v>=58: r.z()
    n=r.f('I'); res=[r.f('f') for _ in range(n)]
    # address table: n starts, n ends; found by scan instead of reading the model info and animation blocks
    for p in range(r.p,min(len(b)-8*n,r.p+400000)):
        s0=struct.unpack_from('<I',b,p)[0]
        if not p+9*n<=s0<len(b): continue
        S=struct.unpack_from('<%dI'%n,b,p); E=struct.unpack_from('<%dI'%n,b,p+4*n)
        if all(p+8*n<=x<y<=len(b) for x,y in zip(S,E)) and set(E)-{max(E)}<=set(S): break
    else: raise ValueError('no table')
    out={'version':v,'res':res,'lods':{}}
    for i,(a,x) in enumerate(zip(res,S)):
        nm=lodname(a)
        if want is None or nm in want or (i==0 and 'visual' in want): out['lods']['visual' if i==0 else nm]=lod(b,v,x)
    return out
if __name__=='__main__':
    for p in sys.argv[1:]:
        m=load(p); print(p,m['version'],[lodname(x) for x in m['res']])
        for k,L in m['lods'].items(): print(' ',k,len(L['v']),len(L['faces']),[round(x,1) for x in L['min']+L['max']],len(L['sel']),L['props'])
