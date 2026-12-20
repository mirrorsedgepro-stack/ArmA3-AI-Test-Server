"""Collision scene of a group of buildings: every object of the city file (load.py) in a box, turned and placed as the game does.
World axes x east, y north, z up. Model axes x right, y up, z front."""
import sys,glob,math,re,json
import numpy as np
from scipy.spatial import ConvexHull
from scipy import ndimage
from odol import load
import cfgs
from load import d
G=0.25;R=0.28
FILES={}
for q in glob.glob('x/**/*.p3d',recursive=True): FILES.setdefault(q.lower().split('/')[-1],[]).append(q)
CACHE={}
def path(n):
    m=n.lower() if n.endswith('.p3d') else (cfgs.get(n,'model') or '').strip('"').lower().replace('\\','/')
    if m and not m.endswith('.p3d'): m+='.p3d'
    f=FILES.get(m.split('/')[-1],[])
    return f[0] if f else None
def model(n):
    if n in CACHE: return CACHE[n]
    p=path(n); r=None
    if p:
        try:
            L=load(p,('geometry','roadway','memory','paths'))['lods']; g=L.get('geometry'); C=[]
            if g and g['v']:
                V=np.array(g['v']); dv=set()
                for s,(fs,vs) in g['sel'].items():
                    if re.match(r'(door|gate|vrata|dvere|hangar)',s): dv|=set(vs)
                for s,(fs,vs) in g['sel'].items():
                    if s.startswith('component') and len(vs)>=4:
                        P=V[list(vs)]
                        try: H=ConvexHull(P)
                        except Exception:
                            try: H=ConvexHull(P,qhull_options='QJ')
                            except Exception: continue
                        C.append((P,H.equations,sum(v in dv for v in vs)>len(vs)/2))
            T=[]
            if L.get('roadway'):
                W=np.array(L['roadway']['v'])
                for f in L['roadway']['faces']:
                    for i in range(1,len(f)-1): T.append(W[[f[0],f[i],f[i+1]]])
            V=np.array(g['v']) if g and g['v'] else np.zeros((1,3))
            rad=float(np.linalg.norm(V,axis=1).max())
            if T: rad=max(rad,float(np.linalg.norm(np.concatenate(T),axis=1).max()))
            r=dict(C=C,T=T,L=L,rad=rad,V=V)
        except Exception as e: print('model',n,repr(e),file=sys.stderr)
    elif not re.search("rocks_f|plants_f|vegetation",n): print("no file",n,file=sys.stderr)
    CACHE[n]=r; return r
def rot(r):
    f=np.array(r[4:7],float); f/=np.linalg.norm(f); u=np.array(r[7:10],float); u-=f*(u@f); u/=np.linalg.norm(u)
    return np.stack([np.cross(f,u),u,f],1)      # columns: model x (right), y (up), z (front) in world
class Scene:
    def __init__(s,x0,x1,y0,y1,z0,z1,rows,ground=None,opendoors=()):
        s.lo=np.array([x0,y0,z0]); s.n=np.array([int((b-a)/G)+1 for a,b in((x0,x1),(y0,y1),(z0,z1))]); n=s.n
        s.ax=[s.lo[i]+G*np.arange(n[i]) for i in range(3)]
        s.solid=np.zeros(n,bool); s.raw=np.zeros(n,bool); s.fl=np.zeros(n,bool); s.used=[]
        c=(s.lo+s.lo+G*n)/2; h=G*n/2
        for k,r in rows:
            m=model(d[3][r[0]] if isinstance(r[0],int) else r[0])
            if not m: continue
            p=np.array(r[1:4]); sc=r[11] if len(r)>11 else 1
            if (np.abs(p-c)>h+m['rad']*sc).any(): continue
            M=rot(r)*sc; hit=False
            for P,E,dr in m['C']:
                if dr and k in opendoors: continue
                W=P@M.T+p
                if (W.max(0)<s.lo).any() or (W.min(0)>s.lo+G*n).any(): continue
                N=E[:,:3]@(M/sc).T; D=E[:,3]*sc-N@p
                a=np.clip(np.floor((W.min(0)-[R,R,0]-s.lo)/G).astype(int),0,n); b=np.clip(np.ceil((W.max(0)+[R,R,0]-s.lo)/G).astype(int)+1,0,n)
                if (a>=b).any(): continue
                hit=True
                X,Y,Z=np.meshgrid(*[s.ax[i][a[i]:b[i]] for i in range(3)],indexing='ij')
                q=np.tensordot(N,np.stack([X,Y,Z]),1)+D[:,None,None,None]
                s.solid[a[0]:b[0],a[1]:b[1],a[2]:b[2]]|=(q<=(R*np.hypot(N[:,0],N[:,1])+G/2*np.abs(N[:,2]))[:,None,None,None]).all(0)
                s.raw[a[0]:b[0],a[1]:b[1],a[2]:b[2]]|=(q<=0.02).all(0)
            for t in m['T']:
                s.tri(t@M.T+p)
            if hit: s.used.append(k)
        if ground is not None: s.fl[:,:,int(round((ground-z0)/G))]=True
    def tri(s,t):
        A,B,C=t; N=np.cross(B-A,C-A); l=np.linalg.norm(N)
        if l<1e-6 or abs(N[2])/l<0.5: return
        i0=np.clip(np.floor((t.min(0)-s.lo)/G).astype(int),0,s.n-1); i1=np.clip(np.ceil((t.max(0)-s.lo)/G).astype(int)+1,0,s.n)
        if (i0[:2]>=i1[:2]).any(): return
        X,Y=np.meshgrid(s.ax[0][i0[0]:i1[0]],s.ax[1][i0[1]:i1[1]],indexing='ij')
        dd=(B[0]-A[0])*(C[1]-A[1])-(C[0]-A[0])*(B[1]-A[1])
        u=((X-A[0])*(C[1]-A[1])-(C[0]-A[0])*(Y-A[1]))/dd; v=((B[0]-A[0])*(Y-A[1])-(X-A[0])*(B[1]-A[1]))/dd
        zi=np.round((A[2]+u*(B[2]-A[2])+v*(C[2]-A[2])-s.lo[2])/G).astype(int)
        I,J=np.nonzero((u>=-.02)&(v>=-.02)&(u+v<=1.02)&(zi>=0)&(zi<s.n[2])); s.fl[i0[0]+I,i0[1]+J,zi[I,J]]=True
    def free(s):
        S=s.solid; bad=np.zeros_like(S)
        for k in range(2,7): bad[:,:,:-k]|=S[:,:,k:]
        return s.fl&~bad
    def flood(s,seed):
        fr=s.free(); st=np.zeros((3,3,5),bool); st[1,1,:]=1; st[0,1,:]=st[2,1,:]=st[1,0,:]=st[1,2,:]=True
        cur=seed&fr
        while True:
            new=(ndimage.binary_dilation(cur,structure=st)&fr)|cur
            if new.sum()==cur.sum(): return cur
            cur=new
    def roof(s): 
        a=np.cumsum(s.raw[:,:,::-1],2)[:,:,::-1]>0; o=np.zeros_like(a); o[:,:,:-6]=a[:,:,6:]; return o
def rowsall(): return list(enumerate(d[6]))
def places(k,r):
    m=model(d[3][r[0]] if isinstance(r[0],int) else r[0]); pl=m['L'].get('paths'); 
    return [(s,np.array(pl['v'][vs[0]])@rot(r).T+np.array(r[1:4])) for s,(fs,vs) in (pl['sel'].items() if pl else ()) if re.match(r'(pos|in)\d+$',s) and len(vs)]
