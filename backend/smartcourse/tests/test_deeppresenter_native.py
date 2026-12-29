"""Official-wrapper software fixtures; no actual course or model acceptance."""
import json
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pptx import Presentation
from app.deeppresenter_native import generate_native,managed_model


class NativeDeepPresenterTests(unittest.TestCase):
    def test_api_mode_does_not_start_a_previously_configured_local_model(self):
        with patch.dict(os.environ,{'SMARTCOURSE_DEEPPRESENTER_MODEL_MODE':'api',
                'SMARTCOURSE_LOCAL_DEEPPRESENTER_COMMAND':'old local configuration must not be evaluated'}), \
             patch('app.deeppresenter_native.subprocess.Popen')as start, \
             patch('app.deeppresenter_native.subprocess.run')as remote:
            with managed_model():pass
            start.assert_not_called()
            remote.assert_not_called()

    def test_legacy_deeppresenter_name_uses_the_same_verified_native_entry(self):
        from app.deeppresenter_course import generate_course
        with patch('app.deeppresenter_native.generate_native',return_value={'fixture':True})as native:
            result=generate_course('fixture',Path('/persistent/fixture.pptx'),pages=10,
                audience='fixture',minutes=15,language='zh-CN',generator='deeppresenter')
        native.assert_called_once()
        self.assertEqual(result,{'fixture':True})

    def test_direct_model_fixed_layout_engine_is_refused_before_writing_any_deck(self):
        from app.deeppresenter_course import generate_course
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            destination=Path(temporary)/'explicit-fixture.pptx'
            with patch('app.course_agent.CourseStructureAgent.from_topic')as direct:
                with self.assertRaisesRegex(ValueError,'只使用DeepPresenter'):
                    generate_course('explicit software fixture',destination,pages=10,
                        audience='fixture',minutes=15,language='zh-CN',generator='qwen')
                direct.assert_not_called()
            self.assertFalse(destination.exists())

    def _official_wrapper_fixture(self,root,pages,reference=None):
        from contextlib import nullcontext
        import subprocess
        python=root/'fixture-python';python.write_text('fixture executable, never actually invoked')
        config=root/'fixture-config.json';config.write_text('{}')
        output=root/'course.pptx';requests=[]
        def run(command,**options):
            self.assertIn('app.native_ppt_runtime',command)
            request_path=Path(command[command.index('--request')+1]);request=json.loads(request_path.read_text())
            requests.append(request)
            deck=Presentation()
            for number in range(request['pages']):
                slide=deck.slides.add_slide(deck.slide_layouts[6])
                slide.shapes.add_textbox(0,0,1000000,1000000).text='Explicit software fixture '+str(number+1)
            deck.save(output)
            (request_path.parent/'native-result.json').write_text(json.dumps({
                'generator':'official-deeppresenter-agentloop','engine':'explicit-software-fixture',
                'inspectionDirectory':str(root/'fixture-inspections'),'fixtureNotActualCourseAcceptance':True}))
            return subprocess.CompletedProcess(command,0)
        env={'SMARTCOURSE_NATIVE_PPT_PYTHON':str(python),'SMARTCOURSE_NATIVE_PPT_CONFIG':str(config)}
        with patch.dict(os.environ,env),patch('app.deeppresenter_native.managed_model',return_value=nullcontext()), \
             patch('app.deeppresenter_native.subprocess.run',side_effect=run)as invoke, \
             patch('app.native_ppt_inspections.require_current_inspections')as inspections, \
             patch('app.gateway.ResponsesGateway.respond_json')as direct_model:
            result=generate_native('Software fixture',output,pages=pages,audience='fixture',minutes=1,
                language='zh-CN',source_material=reference)
            generate_native('Software fixture',output,pages=pages,audience='fixture',minutes=1,
                language='zh-CN',source_material=reference)
            self.assertEqual(invoke.call_count,1);direct_model.assert_not_called()
            inspections.assert_called_once_with(str(root/'fixture-inspections'),pages)
        self.assertEqual(len(Presentation(output).slides),pages)
        self.assertEqual(result['generator'],'official-deeppresenter-agentloop')
        self.assertEqual(requests[0]['pages'],pages)
        return requests[0]

    def test_reference_lesson_count_does_not_change_requested_page_count(self):
        reference={'pages':[{'title':'First reference'},{'title':'Second reference'}]}
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as folder:
            request=self._official_wrapper_fixture(Path(folder),1,reference)
            self.assertEqual(request['source_material'],reference)

    def test_official_runtime_and_required_inspection_gate_are_reused_only_for_identical_request(self):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as folder:
            self._official_wrapper_fixture(Path(folder),2)

    def test_missing_official_environment_refuses_to_use_direct_model_template(self):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as folder, \
             patch.dict(os.environ,{'SMARTCOURSE_NATIVE_PPT_PYTHON':'','SMARTCOURSE_NATIVE_PPT_CONFIG':''}), \
             patch('app.gateway.ResponsesGateway.respond_json')as model:
            with self.assertRaisesRegex(RuntimeError,'官方运行环境'):
                generate_native('Fixture',Path(folder)/'course.pptx',pages=1,audience='fixture',minutes=1,language='zh-CN')
            model.assert_not_called()

    def test_owned_model_is_stopped_when_generation_raises(self):
        import subprocess
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as folder, \
             patch.dict(os.environ,{'SMARTCOURSE_LOCAL_DEEPPRESENTER_COMMAND':'',
                 'SMARTCOURSE_DATA_ROOT':folder,'SMARTCOURSE_REMOTE_DEEPPRESENTER_CONTROL':'/persistent/model_control.py',
                 'SMARTCOURSE_REMOTE_PYTHON':'/persistent/python'}), \
             patch('app.remote_media._connection',return_value=([],22,'worker')), \
             patch('app.deeppresenter_native.subprocess.run',return_value=subprocess.CompletedProcess([],0,'','')) as invoke:
            with self.assertRaisesRegex(ValueError,'generation failed'):
                with managed_model():raise ValueError('generation failed')
            self.assertEqual(invoke.call_count,2)
            self.assertTrue(invoke.call_args_list[0].args[0][-1].endswith(' start'))
            self.assertTrue(invoke.call_args_list[1].args[0][-1].endswith(' stop'))

    def test_local_owned_model_is_stopped_after_failure(self):
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as folder:
            env={'SMARTCOURSE_LOCAL_DEEPPRESENTER_COMMAND':json.dumps(['/persistent/model-server']),
                 'SMARTCOURSE_LOCAL_DEEPPRESENTER_LOG':str(Path(folder)/'server.log'),
                 'SMARTCOURSE_DATA_ROOT':folder}
            child=MagicMock();child.pid=98765;child.poll.return_value=None
            opener=MagicMock();opener.open.return_value=io.BytesIO(b'{"status":"ok"}')
            with patch.dict(os.environ,env), patch('app.deeppresenter_native.socket.create_connection',side_effect=OSError), \
                 patch('app.deeppresenter_native.urllib.request.build_opener',return_value=opener), \
                 patch('app.deeppresenter_native.subprocess.Popen',return_value=child), \
                 patch('app.deeppresenter_native._verify_model_process')as verify:
                with self.assertRaisesRegex(ValueError,'generation failed'):
                    with managed_model():raise ValueError('generation failed')
            verify.assert_called_once()
            self.assertIs(verify.call_args.args[0],child)
            child.terminate.assert_called_once()
            child.wait.assert_called_once()

    def test_same_executable_with_different_arguments_is_not_an_owned_command_match(self):
        from types import SimpleNamespace
        from app.deeppresenter_native import _verify_model_process
        with patch('app.deeppresenter_native.Path.read_bytes',return_value=b'/persistent/model-server\0--other-model\0'), \
             patch('app.deeppresenter_native.subprocess.check_output')as process_inspection:
            with self.assertRaisesRegex(RuntimeError,'进程不一致'):
                _verify_model_process(SimpleNamespace(pid=98765),['/persistent/model-server','--expected-model'],io.BytesIO())
            process_inspection.assert_not_called()


if __name__=='__main__':unittest.main()
