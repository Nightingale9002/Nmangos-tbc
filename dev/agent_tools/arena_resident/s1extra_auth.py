from pathlib import Path
import configparser, pymysql, msvcrt
import os
worker=int(os.environ['S1_WORKER'])
assert 64<=worker<=69
home=Path(__file__).resolve().parent/f'pvp-cross-{worker}'
def auth63():
 cfg=configparser.ConfigParser(interpolation=None)
 assert cfg.read(Path.home()/f'.nm-s1-401-worker{worker}-db.ini',encoding='utf8')
 a=cfg['client']
 assert (a['host'],int(a['port']),a['user'])==('127.0.0.1',3306,f'nmr{worker}_r1')
 return a
def db63():
 a=auth63()
 db=pymysql.connect(host=a['host'],port=3306,user=a['user'],password=a['password'],database=f'nmx{worker}_actors',charset='utf8mb4')
 with db.cursor() as c:
  c.execute('select database(),current_user()')
  assert c.fetchone()==(f'nmx{worker}_actors',f'nmr{worker}_r1@127.0.0.1')
 return db
def exclusive():
 h=(home/f'run{worker}.lock').open('a+b')
 h.seek(0)
 msvcrt.locking(h.fileno(),msvcrt.LK_NBLCK,1)
 assert not any((home/'box').iterdir())
 with db63()as db,db.cursor()as c:
  c.execute('select guid,name,online from characters order by guid')
  assert c.fetchall()==tuple((301+i,'Zev'+chr(97+i),0)for i in range(4))
 return h
