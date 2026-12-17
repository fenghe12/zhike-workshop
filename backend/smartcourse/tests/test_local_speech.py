"""Execution policy and original-output checks; no course acceptance fixtures."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.local_speech import LocalSpeechSession, needs_cpu_speech


class LocalSpeechChecks(unittest.TestCase):
    def test_low_memory_uses_original_cpu_model_and_worker_does_not_recurse(self):
        torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True,
            mem_get_info=lambda: (2000*1024*1024, 49140*1024*1024)))
        with patch.dict(os.environ, {'SMARTCOURSE_COSYVOICE_EXECUTION': 'auto'}), patch.dict('sys.modules', {'torch': torch}):
            self.assertTrue(needs_cpu_speech())
        with patch.dict(os.environ, {'SMARTCOURSE_COSYVOICE_EXECUTION': 'in_process'}):
            self.assertFalse(needs_cpu_speech())

    def test_actual_audio_and_original_sentence_times_are_copied_without_conversion(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);reference=root/'reference.wav';reference.write_bytes(b'voice fixture')
            with patch.dict(os.environ, {'SMARTCOURSE_ROOT': str(root), 'SMARTCOURSE_COSYVOICE_MODEL': str(root/'model')}):
                session=LocalSpeechSession(reference);session.root.mkdir(parents=True)
                source=session.root/'outputs/actual/output.wav';source.parent.mkdir(parents=True)
                source.write_bytes(b'actual generated PCM fixture')
                timing={'source':'cosyvoice3_generated_pcm','inputText':'完整讲稿','totalSamples':12000}
                source.with_suffix('.timing.json').write_text(json.dumps(timing))
                session.process=SimpleNamespace(pid=42)
                output=root/'output.wav'
                with patch('app.local_speech.exchange', return_value={'ok':True,'duration':.5,'output':str(source)}):
                    self.assertEqual(session.synthesize('完整讲稿',output,'zh'),.5)
                self.assertEqual(output.read_bytes(),source.read_bytes())
                self.assertEqual(json.loads(output.with_suffix('.timing.json').read_text()),timing)
                reference.write_bytes(b'changed reference')
                with self.assertRaises(ValueError):session.synthesize('完整讲稿',output,'zh')

    def test_worker_closes_with_its_own_protocol_without_signalling_other_processes(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);reference=root/'reference.wav';reference.write_bytes(b'voice fixture')
            with patch.dict(os.environ, {'SMARTCOURSE_ROOT':str(root)}):session=LocalSpeechSession(reference)
            from unittest.mock import Mock
            session.process=Mock();session.process.poll.return_value=None
            process=session.process
            with patch('app.local_speech.exchange',return_value={'ok':True})as call:session.close()
            self.assertEqual(call.call_args.args[1],{'action':'close'});process.wait.assert_called_once_with(timeout=30)
