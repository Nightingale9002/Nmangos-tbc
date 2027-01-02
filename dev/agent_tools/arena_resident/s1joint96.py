"""Train the three factors of one native decision with the same return."""
from s1feedback94 import replace,attribute

def frames(rr):
    actions={}
    motion={}
    prev={}
    for t,i,x,menu,key,ok,*pos in rr:
        token=t,i
        if pos:
            assert token not in actions and key in menu
            if i in prev:assert t>prev[i] and (t-prev[i])%200==0
            prev[i]=t
            actions[token]=key
        else:
            motion.setdefault(token,[]).append(key)
    for token,codes in motion.items():
        assert token in actions and len(codes)==2
        assert 200<=codes[0]<=208 and 210<=codes[1]<=214
    return actions,motion

def learner(s):
    s=replace(s,'  if 200<=choice<=214 and own:', '  if (t,i) in motion96 and own:')
    s=replace(s,'advance=(x[23]-z[23])*84','advance=progress(view96[t,i],z)')
    return replace(s,'  if abs(val)<1e-6:', '''  if actions96[t,i]>=1010:
   state=feedback94.get((t,i),0)
   if not state:continue
   if state==2:val+=.04
  if abs(val)<1e-6:''')

def worker(s):
    s=replace(s,"detect(text,rr,end)","detect(text,rr,end,interval=200)")
    s=replace(s,'   raw=hit;hit=net',"""   from s1joint96 import frames,attribute
   original.actions96,original.motion96=frames(rr)
   original.view96={(e[0],e[1]):e[2] for e in rr if len(e)>6}
   original.feedback94,stats94=attribute(rr,signals)
   stats94.update(frames=len(original.actions96),joint=len(original.motion96))
   raw=hit;hit=net""")
    return replace(s,"  put(p/'score.json',row)","  if group=='train':row['cast94']=stats94\n  put(p/'score.json',row)")

def adapt96(s):
    s=replace(s,' return code',' from s1joint96 import worker as patch96\n return patch96(code)')
    anchor=' exec(compile(learning.replace'
    insert=' from s1joint96 import learner as l96\n learning=l96(learning)\n'
    return replace(s,' w.rewrite37=rewrite',
                   ' assert g.count('+repr(anchor)+')==1\n g=g.replace('+repr(anchor)+','+repr(insert+anchor)+')\n w.rewrite37=rewrite')
