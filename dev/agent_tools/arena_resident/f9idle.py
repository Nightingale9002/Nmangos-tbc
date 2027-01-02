"""One player's continuous 60s of inactivity. No wall-clock time or inferred spell success."""
import bisect,re
IDLE_MS=60000
EVENT=re.compile(r'^\[MXEVENT\] (\d+) (SPELL_CAST_START|SPELL_CAST_SUCCESS|SWING_DAMAGE|UNIT_DIED) (\d+) (\d+) (\d+) (\d+) ',re.M)
def detect(text,decisions,end,interval=500):
 activity=[[]for _ in range(4)]
 until=[end+1]*4
 for ms,kind,owner,actor,entry,victim in EVENT.findall(text):
  if kind=='UNIT_DIED':
   k=int(victim)-301
   if 0<=k<4:until[k]=min(until[k],int(ms))
  elif actor==owner and entry=='0' and 301<=int(actor)<=304:
   activity[int(actor)-301].append(int(ms))
 for h in activity:h.sort()
 last=[None]*4
 events=[]
 longest=[0]*4
 for e in decisions:
  if len(e)!=8:continue
  t,i,x,menu,choice,ok,px,py=e
  prev=last[i]
  if t>=until[i] or x[4] or 30 in menu or 120 not in menu:
   last[i]=None
   continue
  # Only complete consecutive decision intervals count. A cast packet alone can fail.
  if prev is None or t-prev[0]!=interval or (px-prev[2])**2+(py-prev[3])**2>=1.0:
   start=t;ax,ay=px,py
  else:_,start,ax,ay=prev
  h=activity[i]
  idx=bisect.bisect_right(h,t)-1
  if idx>=0 and h[idx]>start:
   start=t;ax,ay=px,py
  span=t-start
  longest[i]=max(longest[i],span)
  if span>=IDLE_MS:
   events.append([t,i])
   start=t;ax,ay=px,py
  last[i]=(t,start,ax,ay)
 return events,longest
def penalties(marks,amount):
 assert -1<=amount<0
 return [(t,[amount if i==who else 0. for i in range(4)])for t,who in marks]
