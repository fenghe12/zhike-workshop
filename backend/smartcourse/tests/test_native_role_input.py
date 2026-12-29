"""Role-input fixtures only; these do not establish any PPT acceptance."""
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from app.native_ppt_runtime import configure_native_roles,require_deeppresenter_generation_models


class OriginalResearch:
    def __init__(self):
        self.model='fixture-research';self.context_window=24576
        self.chat_history=[SimpleNamespace(content=[{'type':'text','text':'original system'}])]
        self.tools=[{'function':{'name':name}}for name in ('read_file','write_file','finalize')]

    async def compact_history(self,**kwargs):return kwargs

    async def loop(self,request,outline_path=None):yield request.instruction


class OriginalDesign(OriginalResearch):pass


class Request:
    def __init__(self):self.instruction='original input'
    def model_copy(self,deep=False):return Request()


class NativeRoleInputChecks(unittest.TestCase):
    def test_research_reads_original_file_and_does_not_take_design_instructions(self):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])as temporary:
            workspace=Path(temporary)/'workspace';workspace.mkdir()
            official=SimpleNamespace(Research=OriginalResearch,Design=OriginalDesign)
            configure_native_roles(official,workspace)
            research=official.Research();design=official.Design();request=Request()
            async def inspect():return [row async for row in research.loop(request)]
            actual=asyncio.run(inspect())
            self.assertIn('course-teaching.md',actual[0]);self.assertEqual(request.instruction,'original input')
            self.assertIn('本角色不制作图片、HTML、PPTX、Manim',actual[0])
            self.assertEqual([t['function']['name']for t in research.tools],['read_file','finalize'])
            self.assertEqual(research.context_window,24576)
            self.assertEqual(design.context_window,24576)
            self.assertEqual(research.__class__.__name__,'Research')
            self.assertEqual(design.__class__.__name__,'Design')
            self.assertEqual(asyncio.run(design.compact_history()),{'keep_head':2,'keep_tail':4})
            record=json.loads((workspace.parent/'native-research-input.json').read_text())
            self.assertEqual(record['completeTeachingInputFile'],str(workspace/'course-teaching.md'))
            self.assertTrue(record['officialResearchLoopRetained'])
            self.assertEqual(record['courseAcceptance'],'not_passed')

    def test_qwen_is_rejected_in_every_generation_role(self):
        roles=('research_agent','design_agent','long_context_model')
        for role in roles:
            config=SimpleNamespace(**{name:SimpleNamespace(model='DeepPresenter-9B')for name in roles})
            require_deeppresenter_generation_models(config)
            getattr(config,role).model='Qwen3.6-35B-A3B'
            with self.assertRaisesRegex(ValueError,'未授权Qwen生成课件'):
                require_deeppresenter_generation_models(config)

    def test_official_example_models_are_not_rejected_as_non_deeppresenter(self):
        config=SimpleNamespace(
            research_agent=SimpleNamespace(model='anthropic/claude-sonnet-4.5'),
            design_agent=SimpleNamespace(model='google/gemini-3-pro-preview'),
            long_context_model=SimpleNamespace(model='glm-4.5'))
        require_deeppresenter_generation_models(config)


if __name__=='__main__':unittest.main()
