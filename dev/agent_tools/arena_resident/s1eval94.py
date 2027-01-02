"""Use the frozen paired evaluator on worker 71 with the 94 binary."""
from pathlib import Path
src=Path('s1eval93.py').read_text(encoding='utf8')
for old,new in [
 ('from s1reset_runtime import legacy_build as active_build,BUILD,PIN','from s1reset_runtime import verify94 as active_build,BUILD94 as BUILD,PIN94 as PIN'),
 ('adapt(base.s,BUILD)','adapt(base.s,BUILD,training=False)'),
 ('reset92','reset94'),('70','71'),('Eval93','Eval94')]:
    assert old in src
    src=src.replace(old,new)
exec(compile(src,'evaluator94','exec'))
