"""File-version and syntax fixtures only, never actual media acceptance."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from app.mooc_animation import capture_render_artifact_versions,render_checkpoint_matches,validate_program


class RenderRecordControlChecks(unittest.TestCase):
    def test_changed_runtime_invalidates_reuse_even_when_video_and_program_are_identical(self):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            root=Path(temporary);program='class TeachingScene(CourseScene):\n    pass'
            scene={'program':program,'assets':{}}
            files={'source':'teaching_scene.py','runtimeSource':'teaching_runtime.py','scene':'scene.json','timing':'timing.json',
                   'renderedTiming':'rendered-timing.json','video':'explicit-non-media-fixture.bin','keyframe':'explicit-frame-fixture.txt'}
            result={name:str(root/value)for name,value in files.items()}
            for path in result.values():Path(path).write_text('Explicit non-media file fixture')
            Path(result['source']).write_text(program);Path(result['scene']).write_text(json.dumps(scene))
            (root/'theme.json').write_text('{}')
            result['frames']=[{'image':result['keyframe'],'time':0}]
            result['artifactVersions']=capture_render_artifact_versions(result)
            self.assertTrue(render_checkpoint_matches(result,scene))
            Path(result['runtimeSource']).write_text('Changed runtime; same video bytes')
            self.assertFalse(render_checkpoint_matches(result,scene))

    def test_syntax_errors_are_reported_to_the_existing_local_revision_protocol(self):
        with self.assertRaisesRegex(ValueError,'语法错误'):
            validate_program('class TeachingScene(CourseScene):\n    def construct(self\n')
