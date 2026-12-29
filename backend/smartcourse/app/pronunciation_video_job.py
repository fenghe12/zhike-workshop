"""Persistent local media revision worker; wait for free single-card capacity."""
import json,os,subprocess,sys,time
from pathlib import Path
from .compute_lease import pronunciation_compute_lease


def main(path):
    path=Path(path);job=json.loads(path.read_text())
    def state(value,**fields):
        job.update(state=value,**fields)
        pending=path.with_suffix('.pending');pending.write_text(json.dumps(job,ensure_ascii=False,indent=2));pending.replace(path)
    try:
        uuid=os.environ['SMARTCOURSE_PRONUNCIATION_GPU_UUID']
        def available():
            rows=subprocess.check_output(['nvidia-smi','--query-gpu=uuid,memory.total,memory.free','--format=csv,noheader,nounits'],text=True)
            selected=[(int(row.split(',')[1]),int(row.split(',')[2])) for row in rows.splitlines() if row.split(',')[0].strip()==uuid]
            if len(selected)!=1:raise RuntimeError('Declared GPU is not available on this host')
            return selected[0]
        while True:
            persisted=json.loads((Path(job['dataRoot'])/'state.json').read_text()).get('tasks',{}).get(job['taskId'])
            if persisted is None or persisted.get('status')=='cancelled':
                state('CANCELLED',reason='Owning task was cancelled or removed');return
            total,free=available();required=total-1024
            if free<required:
                state('WAITING_GPU',freeMiB=free,requiredMiB=required,workerPid=os.getpid(),policy='Idle card with at most 1GiB driver reservation')
                time.sleep(10);continue
            with pronunciation_compute_lease(os.environ['SMARTCOURSE_M1_RUNTIME'],'cuda'):
                total,free=available()
                if free<total-1024:continue
                state('RUNNING',workerPid=os.getpid())
                from .config import Settings
                from .server import SmartCourseApplication
                settings=Settings(data_root=Path(job['dataRoot']),artifact_root=Path(job['artifactRoot']),workspace_root=Path(job['workspaceRoot']),
                    gateway_url='',gateway_model='',gateway_token='',host='127.0.0.1',port=0)
                app=SmartCourseApplication(settings,start_background_services=False)
                app._execute(job['taskId'],job['startStage'])
                result=app.get_task(job['taskId'])
                if result['status']!='completed':raise RuntimeError('Local media revision did not complete: '+str(result.get('error')))
                state('COMPLETED');return
    except Exception as error:
        state('FAILED',error=str(error));raise


if __name__=='__main__':main(sys.argv[1])
