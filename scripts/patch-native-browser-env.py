"""Preserve persistent paths in the official converter's browser subprocess."""
import argparse
import json
from datetime import datetime,timezone
from pathlib import Path
import subprocess

parser=argparse.ArgumentParser()
parser.add_argument('--root',type=Path,required=True)
args=parser.parse_args();root=args.root.resolve()
mount=subprocess.check_output(['findmnt','-n','-o','SOURCE,FSTYPE','-T',str(root)],text=True).strip()
if not root.is_dir()or '/dev/sda'not in mount or 'ext4'not in mount:
    raise RuntimeError('The confirmed persistent school mount is unavailable')
source=(root/'repos/PPTAgent/deeppresenter/html2pptx/html2pptx.js').resolve()
if not source.is_relative_to(root):raise RuntimeError('The converter is outside the persistent project')
before='const launchOptions = { env: { TMPDIR: tmpDir }, timeout: TIMEOUT_MS };'
after='const launchOptions = { env: { ...process.env, TMPDIR: tmpDir }, timeout: TIMEOUT_MS };'
text=source.read_text();changed=False
reports=root/'reports/mooc-20261125';backup=reports/'runtime-versions/html2pptx-before-browser-env.js'
backup.parent.mkdir(parents=True,exist_ok=True)
if text.count(before)==1:
    if not backup.exists():backup.write_bytes(source.read_bytes())
    staging=source.with_suffix('.pending');staging.write_text(text.replace(before,after,1));staging.replace(source)
    changed=True
elif text.count(after)!=1:
    raise RuntimeError('The actual official converter differs; inspect it before applying this targeted change')
if source.read_text().count(after)!=1:raise RuntimeError('Actual converter environment inheritance was not updated')
record={'recordedAt':datetime.now(timezone.utc).isoformat(),'source':str(source),'originalBackup':str(backup),
    'actualBefore':before,'actualAfter':after,'changed':changed,
    'scope':'browser_subprocess_environment_only_official_generation_and_layout_logic_unchanged',
    'courseAcceptance':'not_passed'}
(reports/'native-browser-environment-change.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
print(json.dumps({'browserEnvironmentUpdated':True,'changed':changed,'courseAcceptance':'not_passed'}))
