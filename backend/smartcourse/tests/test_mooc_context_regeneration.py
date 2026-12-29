"""Controller-flow fixtures only; mocked approvals never count as course QA."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.mooc_courses import MoocCourses


class ActualContextRegenerationControlChecks(unittest.TestCase):
    def _run_fixture(self,changed_definition):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            root=Path(temporary)
            old_context={'glossary':[{'term':'fixture feature','definition':'original fixture definition'}],'planRevision':1}
            context=copy.deepcopy(old_context)
            if changed_definition:context['glossary'][0]['definition']='clarified fixture definition'
            else:context['planRevision']=2
            spec={'id':'L01','title':'Explicit controller fixture','objective':'Explicit fixture objective',
                  'requirements':'Explicit fixture requirement','examples':[],'minutes':15,'introduces':[],'uses':[],'dependsOn':[]}
            state={'id':'mooc_controller_fixture','revision':1,'plan':{'lessons':[spec]},'sources':[],
                   'lessons':[{'id':'L01','taskId':'task_fixture_old','content':{'fixture':True},'status':'completed'}]}
            tasks={'task_fixture_old':{'id':'task_fixture_old','status':'completed','inputs':{'moocContext':old_context}},
                   'task_fixture_new':{'id':'task_fixture_new','status':'content_ready','inputs':{'moocContext':copy.deepcopy(old_context)}}}
            folders={identifier:root/identifier for identifier in tasks}
            for folder in folders.values():
                file=folder/'s1/mooc/narrative.json';file.parent.mkdir(parents=True)
                file.write_text(json.dumps({'revision':0,'pages':[],'fixtureNotActualTeaching':True}))
            original=copy.deepcopy(tasks['task_fixture_old']);original_bytes=(folders['task_fixture_old']/'s1/mooc/narrative.json').read_bytes()
            controller=object.__new__(MoocCourses)
            controller.course=lambda course_id,owner:state
            def update(course_id,operation):operation(state);return state
            controller.update=update
            controller.folder=lambda course_id:root/'course'
            executed=[]
            def mutate(identifier,operation):operation(tasks[identifier],{})
            def execute(identifier,**options):executed.append((identifier,options['start_stage']));return tasks[identifier]
            controller.app=SimpleNamespace(settings=SimpleNamespace(data_root=root/'data'),
                studio=SimpleNamespace(root=lambda identifier:folders[identifier]),get_task=lambda identifier:tasks[identifier],
                mutate_task=mutate,execute_task=execute)
            with patch('app.mooc_courses.require_lecture_acceptance'),\
                 patch('app.mooc_courses.lesson_context',return_value=context),\
                 patch('app.mooc_dependencies.compare_references',return_value={'unchanged':True,'comparisons':[]}),\
                 patch('app.mooc_revision.clone_task',return_value=(tasks['task_fixture_new'],folders['task_fixture_new']))as clone,\
                 patch('app.mooc_history.lecture_content_record',return_value={'fixture':True}):
                controller._work(state['id'],'explicit-fixture-owner','content')
            self.assertEqual(tasks['task_fixture_old'],original)
            self.assertEqual((folders['task_fixture_old']/'s1/mooc/narrative.json').read_bytes(),original_bytes)
            self.assertEqual(state['status'],'content_ready')
            return state,executed,clone.call_count

    def test_new_shared_definition_rechecks_content_even_when_prior_references_are_unchanged(self):
        state,executed,clones=self._run_fixture(True)
        self.assertEqual(clones,1)
        self.assertEqual(executed,[('task_fixture_new',1)])
        self.assertEqual(state['lessons'][0]['taskId'],'task_fixture_new')

    def test_only_revision_metadata_does_not_regenerate_identical_teaching(self):
        state,executed,clones=self._run_fixture(False)
        self.assertEqual(clones,0)
        self.assertEqual(executed,[])
        self.assertEqual(state['lessons'][0]['taskId'],'task_fixture_old')
