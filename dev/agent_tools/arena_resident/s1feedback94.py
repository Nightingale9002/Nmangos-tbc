"""Attribute native player casts. No reward for packet submission."""
from collections import Counter

def attribute(rr,lines):
    requests={}
    counts=Counter()
    for e in rr:
        t,i,_,_,action=e[:5]
        if len(e)>6 and action>=1010:
            sid=action//10-100
            assert sid not in (2154,7267,6603)
            requests[t,i,sid]=e
            counts['request']+=1
    status={}
    started={}
    recent={}
    for line in lines:
        if not line.startswith('[MXEVENT] '):continue
        v=line.split()
        if v[3]!=v[4] or v[5]!='0':continue
        t,i,sid=int(v[1]),int(v[3])-301,int(v[9])
        typ=v[2]
        key=i,sid
        if typ=='SPELL_CAST_START':
            if (t,i,sid) in requests:
                started[key]=(t,t+int(v[12])+500)
                counts['start']+=1
        elif typ=='SPELL_CAST_SUCCESS':
            begin,until=started.pop(key,(t,t))
            if (t,i,sid) in requests:begin=t
            e=requests.get((begin,i,sid))
            recent.pop(key,None)
            if e is None or t>until:continue
            if e[4]%10<4 and int(v[7]) in range(301,305):
                expected=[i,i^1,2 if i<2 else 0,3 if i<2 else 1][e[4]%4]
                if int(v[7])!=301+expected:continue
            status[begin,i]=1
            recent[key]=(begin,t+5000,v[7])
        elif typ=='SPELL_DAMAGE' and int(v[10])>0 and key in recent:
            begin,until,target=recent[key]
            if t<=until and target in ('0',v[7]):status[begin,i]=2
    counts.update(success=len(status),direct_damage=sum(v==2 for v in status.values()))
    return status,dict(counts)

def replace(s,a,b):
    if s.count(a)!=1:raise RuntimeError(a)
    return s.replace(a,b)

def learner(s):
    return replace(s,'  if abs(val)<1e-6:', '''  if len(e)>6 and choice>=1010:
   state=feedback94.get((t,i),0)
   if not state:continue
   if state==2:val+=.04
  if abs(val)<1e-6:''')

def worker(s):
    s=replace(s,'   raw=hit;hit=net',"""   from s1feedback94 import attribute
   original.feedback94,stats94=attribute(rr,signals)
   raw=hit;hit=net""")
    return replace(s,"  put(p/'score.json',row)","  if group=='train':row['cast94']=stats94\n  put(p/'score.json',row)")

def adapt94(s):
    s=replace(s,' return code',' from s1feedback94 import worker as patch94\n return patch94(code)')
    anchor=' exec(compile(learning.replace'
    insert=' from s1feedback94 import learner as l94\n learning=l94(learning)\n'
    return replace(s,' w.rewrite37=rewrite',
                   ' assert g.count('+repr(anchor)+')==1\n g=g.replace('+repr(anchor)+','+repr(insert+anchor)+')\n w.rewrite37=rewrite')
