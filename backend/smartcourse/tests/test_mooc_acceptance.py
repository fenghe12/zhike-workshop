"""Acceptance guards using explicit non-course file fixtures."""
import copy
import os
import tempfile
import unittest
from pathlib import Path

from app.mooc_acceptance import (AcceptanceError, check_record, duration_check,
    pending_report, require_checks, sync_check)


class AcceptanceGuardTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.path = Path(self.directory.name)/'explicit-fixture.txt'
        self.path.write_text('Explicit checker fixture. This is not real course acceptance.')

    def tearDown(self):
        self.directory.cleanup()

    def test_missing_pending_and_blocked_checks_never_pass(self):
        for status in ['pending', 'running', 'failed', 'blocked', 'pending_human']:
            report = pending_report('fixture', 1)
            report['checks']['Q07']['status'] = status
            with self.subTest(status=status), self.assertRaises(AcceptanceError):
                require_checks(report, ['Q07'], 'fixture review')

    def test_successful_process_and_file_presence_do_not_replace_review(self):
        report = pending_report('fixture', 1)
        report.update(processExitCode=0, status='completed', files=[str(self.path)])
        with self.assertRaises(AcceptanceError):require_checks(report, ['Q07'], 'fixture review')

    def test_old_revision_and_missing_inspected_file_are_rejected(self):
        report = pending_report('fixture', 1)
        report['checks']['Q07'] = check_record('Q07', 'passed', method='explicit fixture inspector', artifacts=[self.path])
        with self.assertRaises(AcceptanceError):require_checks(report, ['Q07'], 'fixture review', revision=2)
        self.path.unlink()
        with self.assertRaises(AcceptanceError):require_checks(report, ['Q07'], 'fixture review', revision=1)

    def test_changed_file_cannot_reuse_a_passed_review(self):
        report=pending_report('fixture',1)
        report['checks']['Q07']=check_record('Q07','passed',method='explicit fixture inspector',artifacts=[self.path])
        require_checks(report,['Q07'],'fixture review',revision=1)
        self.path.write_text('modified explicit fixture artifact')
        with self.assertRaises(AcceptanceError):require_checks(report,['Q07'],'fixture review',revision=1)

    def test_short_audio_long_video_and_duration_mismatch_fail(self):
        self.assertFalse(duration_check(27.28, 27.266667)['passed'])
        self.assertFalse(duration_check(900, 1100)['passed'])
        self.assertFalse(duration_check(900, 900.5)['passed'])
        self.assertTrue(duration_check(900, 900.033333)['passed'])
        for value in [float('nan'), float('inf'), True]:
            with self.assertRaises(ValueError):duration_check(value, 900)

    def test_model_cannot_claim_human_acceptance(self):
        with self.assertRaises(ValueError):
            check_record('Q21', 'passed', method='model judgement', artifacts=[self.path],
                         reviewer={'kind': 'model', 'name': 'fixture-model', 'recordedAt': 'fixture-time'})

    def test_sync_uses_independent_final_video_measurements_and_all_lectures(self):
        points = [{'id': f'point-{i}', 'lessonId': f'L{min(i,8):02d}', 'audioSeconds': float(i),
            'visualSeconds': i+.2, 'measurementSource': 'final_video_independent',
            'selectionRecordedAt': 'explicit-fixture-selection', 'audioLocation': 'fixture audio sample',
            'frameLocation': 'fixture decoded video frame'} for i in range(1,11)]
        expected = [f'L{i:02d}' for i in range(1,9)]
        self.assertTrue(sync_check(points, expected_lessons=expected)['passed'])
        altered = copy.deepcopy(points);altered[0]['measurementSource'] = 'planned_renderer_time'
        self.assertFalse(sync_check(altered, expected_lessons=expected)['passed'])
        altered = copy.deepcopy(points);altered[0]['visualSeconds'] = 1.31
        self.assertFalse(sync_check(altered, expected_lessons=expected)['passed'])
        self.assertFalse(sync_check(points[:-1], expected_lessons=expected)['passed'])


if __name__ == '__main__':unittest.main()
