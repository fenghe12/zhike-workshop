"""Run every M3 check and retain raw exit status, per-test outcomes and measurements."""
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

runtime=Path(os.environ['SMARTCOURSE_M3_RUNTIME'])
source=Path(__file__).resolve().parents[2]
outcomes={}


class Results:
    def pytest_runtest_logreport(self, report):
        name=report.nodeid.split('::')[-1]
        if report.when=='call' or report.failed:
            test_id=name[5:10].replace('_','-')
            outcomes[test_id]={'status':'PASSED' if report.passed else 'FAILED',
                               'pytestOutcome':report.outcome,'phase':report.when,
                               'durationSec':report.duration}
            if report.failed:
                outcomes[test_id]['error']=str(report.longrepr)


code=int(pytest.main([str(source/'tests/test_m3_dynamic_capture.py'),'-vv','-s',
                      '--basetemp',str(runtime/'tmp/pytest'),'-o',f'cache_dir={runtime}/cache/pytest',
                      '--junitxml',str(runtime/'artifacts/pytest-junit.xml')],plugins=[Results()]))
tests={}
for number in range(1,10):
    test_id=f'T4-{number:02d}'
    metrics=runtime/'results'/f'{test_id}.json'
    tests[test_id]={**outcomes.get(test_id,{'status':'FAILED','error':'No completed pytest result'}),
                    'measurements':json.loads(metrics.read_text()) if metrics.exists() else None}
paths=list((runtime/'artifacts').rglob('*.mp4'))+list((runtime/'artifacts').rglob('*contact_sheet.png'))
artifacts=[{'remotePath':str(p),'bytes':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns} for p in paths if not p.is_symlink()]
modified=['backend/smartcourse/app/slide_track_manifest.py','backend/smartcourse/app/dynamic_slide_capture.py',
          'backend/smartcourse/agents/s5_compose_agent.py','backend/smartcourse/agents/s5_video_composer.py',
          'backend/smartcourse/tests/test_m3_dynamic_capture.py']
modified += [str(p.relative_to(source.parent.parent)) for p in (source/'tools/deterministic_web_recorder').rglob('*') if p.is_file()]
receipt={'schemaVersion':1,'milestone':'M3','status':'FAILED',
         'createdAtUtc':datetime.now(timezone.utc).isoformat(),
         'executionHost':{'ssh':'root@10.70.29.46:30005','hostname':platform.node(),'kernel':platform.platform(),
                          'cpu':subprocess.check_output(['lscpu'],text=True),'persistentMount':subprocess.check_output(['findmnt','-T',str(runtime)],text=True)},
         'gitModifiedFiles':modified,'pytest':{'rawExitCode':code,'passedCount':sum(row['status']=='PASSED' for row in tests.values()),
                                             'testCount':len(tests),'junitXml':str(runtime/'artifacts/pytest-junit.xml')},
         'tests':tests,'artifacts':artifacts,'localSyncStatus':'PENDING','humanVisualReview':'PENDING',
         'blockingReasons':(['pytest tests failed'] if code else [])+['Local artifact synchronization and visual inspection pending'],
         'ffprobeRawFiles':[str(p) for p in (runtime/'artifacts').rglob('*.ffprobe.json')],
         'intervalProtocolNote':'CDP interval uses milliseconds; 30fps is 1000/30ms.'}
receipt['runtimeConfiguration']={
    'pythonExecutable':sys.executable,'pythonBasePrefix':sys.base_prefix,'pythonVersion':sys.version,
    'nodeExecutable':os.environ['SMARTCOURSE_NODE'],
    'nodeVersion':subprocess.check_output([os.environ['SMARTCOURSE_NODE'],'--version'],text=True).strip(),
    'chromiumExecutable':os.environ['SMARTCOURSE_CHROMIUM'],
    'ffmpegExecutable':os.environ['SMARTCOURSE_FFMPEG'],
    'persistentEnvironment':{key:os.environ[key] for key in ['TMPDIR','TEMP','TMP','PLAYWRIGHT_BROWSERS_PATH','npm_config_cache']},
    'dependencyMigration':json.loads((runtime/'dependency-migration.json').read_text())}
for item in artifacts:
    if item['remotePath'].endswith('.mp4'):
        path=Path(item['remotePath'])
        result=subprocess.run([os.environ['SMARTCOURSE_FFPROBE'],'-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,text=True)
        item['ffprobeExitCode']=result.returncode
        if result.returncode:
            item['ffprobeError']=result.stderr
            receipt['blockingReasons'].append('ffprobe failed: '+str(path))
        else:
            raw=path.with_suffix('.ffprobe.json')
            raw.write_text(result.stdout)
            item['ffprobeRaw']=json.loads(result.stdout)
            receipt['ffprobeRawFiles'].append(str(raw))
(runtime/'M3_ACCEPTANCE_RECEIPT.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
print(json.dumps({'receipt':str(runtime/'M3_ACCEPTANCE_RECEIPT.json'),'pytestExitCode':code,'passedCount':receipt['pytest']['passedCount']}))
sys.exit(code)
