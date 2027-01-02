from pathlib import Path
from f9files import js,sha
from f9league42 import digest

def snapshot(root,name):
 d=root/name
 assert d.parent==root and name.isalnum()
 if name.startswith('U90'):
  assert js(d/'sealed.json')==dict(sealed=True)
 else:
  assert js(d/'closed.json')==dict(offline=True,reset=True)
 state=js(d/'state.json')
 bank=js(d/state['model'])
 assert digest(bank)==state['sha']==js(d/'accepted.json')['sha'] and bank['catalog']==digest(js(root/'registry.json'))
 return bank
