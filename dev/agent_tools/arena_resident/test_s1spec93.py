import unittest,tempfile
from collections import Counter
from pathlib import Path
from s1spec93 import plan,bind,evaluate_seats,MAPS
from s1weights93 import save,restore,load_one
from s1quota93 import migrate,next_job,settle
ids='1.3 2.4 2.8 3.5 4.12 5.3 5.5 7.11 7.8 8.9 9.13 11.7'.split()
reg={'profiles':{k:{'class_id':int(k.split('.')[0])} for k in ids}}
class Tests(unittest.TestCase):
 def test_balance(self):
  for n in range(24):
   rows=plan(reg,n)
   self.assertEqual(len(rows),36)
   teams=Counter()
   for a,b in zip(rows,plan(reg,n,True)):
    self.assertNotEqual(a['seed'],b['seed'])
    self.assertEqual(dict(a,seed=b['seed']),b)
    self.assertEqual(a['swaps'],[False,True])
    teams.update(tuple(sorted(t))for t in bind(reg,a).values())
   self.assertEqual(Counter(teams.values()),{1:54,2:9})
   for mid in MAPS:
    for side in ('left_specs','right_specs'):
     self.assertEqual(Counter(k for a in rows if a['map_id']==mid for k in a[side]),Counter({k:2 for k in ids}))
 def test_replacement(self):
  s=migrate(dict(version=123,epoch=2,done=[],ahead=[],progress={},pending=[],quarantined=[]))
  seen=set()
  for j in range(37):
   b,i,row,seed,num=next_job(s,{},reg,lambda *_:False)
   self.assertFalse(seen.intersection(range(seed,seed+num)))
   seen.update(range(seed,seed+num))
   k=f'{b}-{i}'
   q=s['spec93']
   q['attempts'][k]=q['attempts'].get(k,0)+num
   if j==1:self.assertEqual(num,1)
   settle(s,[dict(epoch=b,index=i,row=row)]*(num-int(j==0)))
  self.assertEqual(s['spec93']['completed'],32)
  self.assertEqual(s['epoch'],1)
 def test_specialty(self):
  from s1spec93 import specialty
  seeds=set()
  for spec in ids:
   rows=specialty(reg,spec)
   self.assertEqual(len(rows),864)
   self.assertEqual(Counter(x['map_id'] for x in rows),{mid:288 for mid in MAPS})
   for row in rows:
    self.assertEqual(row['left_specs'][0],spec)
    self.assertNotIn(row['seed'],seeds)
    seeds.add(row['seed'])
    self.assertEqual(row['swaps'],[False,True])
    both=row['left_specs']+row['right_specs']
    classes=[reg['profiles'][k]['class_id']for k in both]
    self.assertEqual(len(set(classes)),len(set(both)))
    self.assertNotEqual(classes[0],classes[1])
    self.assertNotEqual(classes[2],classes[3])
 def test_weights(self):
  model=dict(catalog='c',profiles={k:{'123':[i]} for i,k in enumerate(ids)},trained={k:0 for k in ids},version=1)
  with tempfile.TemporaryDirectory() as tmp:
   d=save(Path(tmp),model)
   self.assertEqual(restore(d),model)
   (d/'1.3.json').write_bytes((d/'2.4.json').read_bytes())
   with self.assertRaises(ValueError):load_one(d,'1.3')
  candidate=dict(model,profiles={k:{'123':[100]}for k in ids})
  row=dict(left_specs=ids[:2],right_specs=[ids[0],ids[3]])
  seats=evaluate_seats(row,model,candidate,ids[0])
  self.assertEqual([x['123'][0] for x in seats],[100,1,0,3])
if __name__=='__main__':unittest.main()
