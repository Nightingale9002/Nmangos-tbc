"""Separate reset92 evaluation, using the original frozen holdout and settlement rules."""
from pathlib import Path
import sys
from s1reset_runtime import BUILD, PIN, active_build

def prepare(worker):
    filename = 's1benchmark68.py' if worker else 's1benchlatest68.py'
    code = Path(filename).read_text(encoding='utf8')
    def edit(old, new):
        nonlocal code
        if code.count(old) != 1:
            raise RuntimeError('unexpected evaluation adapter: '+old)
        code = code.replace(old,new)
    if worker:
        edit('s=base.s', 'from s1reset_runtime import adapt\ns=adapt(base.s,BUILD)')
    else:
        edit('plan,old=proof.weights(p)', 'proof.BINARY=PIN\nplan,old=proof.weights(p)')
        edit('benchmark-v1-{v}-vs-700-live', 'benchmark-v1-{v}-vs-700-reset92')
        edit("'s1benchmark68.py'", "'s1eval92.py'")
        edit("ident=f'Bench", "ident=f'Reset92Bench")
    return compile(code,filename,'exec')

if __name__=='__main__':
    if not __debug__ or active_build()!=(BUILD,PIN):
        raise RuntimeError('requires verified reset92 installation')
    if sys.argv[1:]==['--check']:
        prepare(True)
        prepare(False)
        print('verified evaluation adapters')
    else:
        exec(prepare('--benchmark' in sys.argv))
