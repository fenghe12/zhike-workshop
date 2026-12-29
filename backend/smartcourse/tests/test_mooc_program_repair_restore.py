"""Explicit restoration-integrity fixtures; never actual teaching acceptance."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from app.mooc_animation import restore_recorded_program_edit


class ProgramRepairRestorationChecks(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.root=Path(self.temporary.name)
        self.run=self.root/'localized-repair-requests/runs/run-1'
        self.run.mkdir(parents=True)
        self.gateway=SimpleNamespace(settings=SimpleNamespace(gateway_model='explicit-software-fixture-model'))
        self.prompt='Explicit software fixture request, not actual teaching'
        self.options={'max_output_tokens':7000,'image_paths':[]}
        self.candidate={'replacements':[{'before':'fixture-original','after':'fixture-revised'}]}
        self.result={'program':'explicit software fixture output'}
        self.write(self.run/'input.json',{'prompt':self.prompt,'options':self.options})
        self.write(self.run/'validation.json',{'passed':True,'model':self.gateway.settings.gateway_model,'attempts':1})
        self.write(self.run/'attempt-1-candidate.json',self.candidate)
        self.write(self.run/'attempt-1/attempt-1.json',{'rawText':json.dumps(self.candidate),'model':self.gateway.settings.gateway_model})
        self.write(self.root/'after-repair.json',self.result)

    def tearDown(self):self.temporary.cleanup()

    def write(self,path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(value))

    def restore(self,prompt=None,options=None):
        return restore_recorded_program_edit(prompt or self.prompt,options or self.options,
            lambda value:self.result if value==self.candidate else None,self.gateway,self.root)

    def test_exact_request_and_genuine_record_restore_the_original_candidate(self):
        candidate,source=self.restore()
        self.assertEqual(candidate,self.candidate)
        self.assertEqual(source,self.run/'attempt-1-candidate.json')

    def test_changed_teaching_or_feedback_does_not_restore_old_program_edits(self):
        self.assertIsNone(self.restore(prompt=self.prompt+' changed actual teaching or feedback'))

    def test_candidate_must_equal_original_model_reply(self):
        self.write(self.run/'attempt-1/attempt-1.json',{'rawText':'{}','model':self.gateway.settings.gateway_model})
        self.assertIsNone(self.restore())

    def test_different_recorded_model_or_actual_after_revision_prevents_reuse(self):
        self.gateway.settings.gateway_model='different-explicit-fixture-model'
        self.assertIsNone(self.restore())
        self.gateway.settings.gateway_model='explicit-software-fixture-model'
        self.write(self.root/'after-repair.json',{'program':'different fixture version'})
        self.assertIsNone(self.restore())

    def test_unverified_image_inputs_force_new_inspection(self):
        self.assertIsNone(self.restore(options={**self.options,'image_paths':['changed-fixture-image.png']}))
