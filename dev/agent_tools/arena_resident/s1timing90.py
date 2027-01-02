from s1central90 import p,js,head,prev
import json
state=js(head)
ds=sorted([(js(f)['start'],f.parent)for f in p.glob('S90*/dispatch.json') if js(f)['start']>=state['started']])
all_rows=[];finish=0
for _,d in ds[:2]:
 schedule=js(d/'dispatch.json')
 assert (d/'retired.json').is_file(),d
 retired=js(d/'retired.json')
 assert retired['scope']==None and retired['pairs']==16
 rows=[js(d/f'result-{i}.json') for i in range(16)]
 assert len({a['pid']for a in rows})==1 and len({a['batch']for a in rows})==1
 b=prev.r/('pvp-cross-'+str(schedule['worker']))/rows[0]['batch']
 assert len(list(b.glob('fight*')))==34
 assert js(b/'exit.json')['online']==[] and js(b/'exit.json')['exit']==0
 assert js(d/'closed.json')==dict(offline=True,reset=True)
 finish=max(finish,schedule['start']+retired['elapsed'])
 all_rows.extend(rows)
 print(schedule['worker'],rows[0]['pid'],len(set(a['source']for a in rows)),'policies','elapsed',round(retired['elapsed'],2),'active',round(rows[-1]['completed']-rows[0]['start'],2))
committed=set()
name=state['last']
while name!=state['origin']:
 x=js(p/name/'accepted.json')
 committed.update(a['run'] for a in x['jobs']);name=x['parent']
done=sum(a['run']in committed for a in all_rows)*2
pending=sum(a['run']in {i['run']for i in state['pending']} for a in all_rows)*2
wall=finish-state['started']
print('seconds',round(wall,2),'sampled',len(all_rows)*2,'committed',done,'pending',pending,'seconds/sampled',round(wall/64,3),'seconds/retained',round(wall/(done+pending),3))