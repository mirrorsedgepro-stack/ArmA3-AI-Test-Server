"""class -> {doors, door actions, ladders, model, vis} from the derapped configs."""
import re,glob,json
from collections import defaultdict
def parse(t):
    root={};st=[root];names=[]
    for line in t.splitlines():
        s=line.strip()
        m=re.match(r'class (\w+)(?:: (\w+))?( \{|;)?',s)
        if m and s.startswith('class '):
            if s.endswith('{'):
                d={'__base':m.group(2)}; st[-1].setdefault('@'+m.group(1).lower(),d); 
                st.append(d)
            continue
        if s.startswith('};') : 
            if len(st)>1: st.pop()
            continue
        m=re.match(r'(\w+)(\[\])? \+?= (.*);$',s)
        if m: st[-1][m.group(1).lower()]=m.group(3)
    return root
C={}
for f in glob.glob('cfg/*.cpp'):
    r=parse(open(f,errors='replace').read())
    for k,d in r.get('@cfgvehicles',{}).items():
        if k[0]=='@' and len(d)>1: C[k[1:]]={'file':f,'d':d}
def get(c,key,depth=0):
    e=C.get(c.lower())
    if not e or depth>12: return None
    if key in e['d']: return e['d'][key]
    b=e['d']['__base']; return get(b,key,depth+1) if b else None
def info(c):
    ua=get(c,'@useractions') or {}
    acts=[k[1:] for k in ua if k.startswith('@')]
    return dict(cls=c,model=(get(c,'model') or '').strip('"').lower().replace('\\','/').lstrip('/'),doors=get(c,'numberofdoors'),windows=get(c,'numberofwindows'),
      opens=sum(1 for a in acts if re.match(r'opendoor',a)),acts=len(acts),ladders=(get(c,'ladders') or '{}'),scope=get(c,'scope'),name=get(c,'displayname'),sub=get(c,'editorsubcategory'),dlc=get(c,'dlc'),file=e(c))
def e(c): return C[c.lower()]['file'] if c.lower() in C else None
bymodel=defaultdict(list)
for c in C:
    m=get(c,'model')
    if m: 
        m=m.strip('"').lower().replace('\\','/').lstrip('/')
        if not m.endswith('.p3d'): m+='.p3d'
        bymodel[m].append(c)
if __name__=='__main__':
    from load import d
    import collections
    print(len(C))
    cnt=collections.Counter((d[3][r[0]],r[10]%10) for r in d[6])
    for (n,k),v in sorted(cnt.items(),key=lambda x:(x[0][1],x[0][0])):
        cl=bymodel.get(n.lower(),[]) if n.endswith('.p3d') else [n.lower()]
        if n.endswith('.p3d'):
            if not re.search(r'warehouse_0|sawmill|scf_01|multist|shop_c|wip|u_house|guard|gh_main|addon_0|dpp_01_small|unfinished|shed|shelter',n): continue
        elif 'lamp' in n.lower(): continue
        for c in cl:
            i=info(c); print(v,'SIMPLE' if k==0 else 'full',c,'doors',i['doors'],'open-actions',i['opens'],'acts',i['acts'],'ladders',i['ladders'][:60],'scope',i['scope'])
