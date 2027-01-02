"""Use the frozen paired evaluator on worker 71 with the 94 binary."""
from pathlib import Path
import os
version=os.getenv("S1_EVAL_BUILD","94")
if version not in ("94","96"):raise ValueError(version)
src=Path('s1eval93.py').read_text(encoding='utf8')
for old,new in [
 ('from s1reset_runtime import legacy_build as active_build,BUILD,PIN',f'from s1reset_runtime import verify{version} as active_build,BUILD{version} as BUILD,PIN{version} as PIN'),
 ('adapt(base.s,BUILD)','adapt(base.s,BUILD,training=False)'),
 ('reset92','reset'+version),('70','71'),('Eval93','Eval'+version)]:
    assert old in src
    src=src.replace(old,new)
exec(compile(src,'evaluator94','exec'))
