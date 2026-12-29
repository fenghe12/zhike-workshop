import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.gateway import COMPACT_JSON_GBNF, GatewayError, GatewayJSONError, ResponsesGateway, extract_json


class GatewayRetryTests(unittest.TestCase):
    def test_changing_frames_follow_complete_text_context_without_losing_images_or_memory(self):
        from app.teaching_memory import use_memory,apply_current_memory
        url='http://127.0.0.1:17813/v1/chat/completions'
        gateway=ResponsesGateway(SimpleNamespace(gateway_url=url,gateway_model='Qwen3.6-fixture',gateway_token='fixture-token'))
        prefix='Complete source conditions and 中文 teaching context.\n';specific='Actual frames with all object and action states.'
        images=['https://example.invalid/before.png','https://example.invalid/after.png'];captured=[]
        def reply(req,**kwargs):
            captured.append(json.loads(req.data));return io.BytesIO(b'{"choices":[{"message":{"content":"{}"}}]}')
        with use_memory({'enabled':True,'style':'Preserve all original source conditions.'},'S5'):
            expected=apply_current_memory(prefix+specific)
            with patch.dict(os.environ,{'SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL':url}),patch('app.gateway.request.urlopen',side_effect=reply):
                gateway.respond_json(prefix+specific,context_prefix_characters=len(prefix),context_images_in_prefix=False,
                    image_urls=images,response_schema={'type':'object'})
        messages=captured[0]['messages'];self.assertEqual(messages[0]['content'],prefix)
        self.assertEqual(messages[0]['content']+messages[1]['content'][0]['text'],expected)
        self.assertEqual([item['image_url']['url']for item in messages[1]['content'][1:]],images)
        self.assertEqual(captured[0]['response_format']['schema'],{'type':'object'})

    def test_verified_context_boundary_keeps_all_text_memory_images_and_schema(self):
        from app.teaching_memory import use_memory,apply_current_memory
        url='http://127.0.0.1:17813/v1/chat/completions'
        gateway=ResponsesGateway(SimpleNamespace(gateway_url=url,gateway_model='Qwen3.6-fixture',gateway_token='fixture-token'))
        prefix='Complete original context with 中文 and spaces.\n';feedback='Repair the actual wrong field only.'
        schema={'type':'object','required':['ok']};captured=[]
        def reply(req,**kwargs):
            captured.append(json.loads(req.data));return io.BytesIO(b'{"choices":[{"message":{"content":"{\\"ok\\":true}"}}]}')
        with use_memory({'enabled':True,'style':'Keep every original teaching requirement.'},'S1'):
            expected=apply_current_memory(prefix+feedback)
            with patch.dict(os.environ,{'SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL':url}),patch('app.gateway.request.urlopen',side_effect=reply):
                gateway.respond_json(prefix+feedback,context_prefix_characters=len(prefix),
                    image_urls=['https://example.invalid/fixture.png'],response_schema=schema)
        messages=captured[0]['messages']
        self.assertEqual([m['role']for m in messages],['user','user'])
        self.assertEqual(messages[0]['content'][0]['text'],prefix)
        self.assertEqual(messages[0]['content'][0]['text']+messages[1]['content'],expected)
        self.assertEqual(messages[0]['content'][1]['image_url']['url'],'https://example.invalid/fixture.png')
        self.assertEqual(captured[0]['response_format']['schema'],schema)
        self.assertTrue(captured[0]['cache_prompt'])

    def test_unverified_endpoint_retains_one_complete_message(self):
        url='http://127.0.0.1:17814/v1/chat/completions'
        gateway=ResponsesGateway(SimpleNamespace(gateway_url=url,gateway_model='Qwen3.6-fixture',gateway_token='fixture-token'));captured=[]
        def reply(req,**kwargs):
            captured.append(json.loads(req.data));return io.BytesIO(b'{"choices":[{"message":{"content":"{}"}}]}')
        with patch.dict(os.environ,{'SMARTCOURSE_LLAMA_CONTEXT_MESSAGES_URL':'http://127.0.0.1:17813/v1/chat/completions'}),patch('app.gateway.request.urlopen',side_effect=reply):
            gateway.respond_json('Complete context. Actual repair.',context_prefix_characters=18)
        self.assertEqual(captured[0]['messages'],[{'role':'user','content':'Complete context. Actual repair.'}])

    def test_compact_decoder_is_opt_in_and_never_replaces_a_real_field_schema(self):
        url='http://127.0.0.1:17813/v1/chat/completions'
        gateway=ResponsesGateway(SimpleNamespace(gateway_url=url,gateway_model='Qwen3.6-fixture',gateway_token='fixture-token'))
        payload={'choices':[{'message':{'content':'{"text":"a b\\nc"}'},'finish_reason':'stop'}]};captured=[]
        def reply(req,**kwargs):
            captured.append(json.loads(req.data));return io.BytesIO(json.dumps(payload).encode())
        with patch.dict(os.environ,{'SMARTCOURSE_LLAMA_COMPACT_JSON_URL':url}),patch('app.gateway.request.urlopen',side_effect=reply):
            self.assertEqual(gateway.respond_json('Explicit fixture JSON')['text'],'a b\nc')
            gateway.respond_json('Explicit field-schema fixture',response_schema={'type':'object','required':['text']})
        self.assertEqual(captured[0]['grammar'],COMPACT_JSON_GBNF)
        self.assertNotIn('response_format',captured[0])
        self.assertEqual(captured[1]['response_format']['schema']['required'],['text'])
        self.assertNotIn('grammar',captured[1])

    def test_changing_the_provider_endpoint_keeps_its_original_json_handling(self):
        gateway=ResponsesGateway(SimpleNamespace(gateway_url='http://127.0.0.1:17814/v1/chat/completions',
            gateway_model='Qwen3.6-fixture',gateway_token='fixture-token'));captured=[]
        def reply(req,**kwargs):
            captured.append(json.loads(req.data));return io.BytesIO(json.dumps({'choices':[{'message':{'content':'{}'}}]}).encode())
        with patch.dict(os.environ,{'SMARTCOURSE_LLAMA_COMPACT_JSON_URL':'http://127.0.0.1:17813/v1/chat/completions'}),patch('app.gateway.request.urlopen',side_effect=reply):
            gateway.respond_json('Explicit different-endpoint fixture')
        self.assertIn('response_format',captured[0]);self.assertNotIn('grammar',captured[0])

    def test_local_json_requests_enable_server_grammar_and_keep_explicit_schema(self):
        gateway=ResponsesGateway(SimpleNamespace(gateway_url='http://127.0.0.1:17814/v1/chat/completions',
            gateway_model='fixture-model',gateway_token='fixture-token'))
        payload={'choices':[{'message':{'content':'{"ok":true}'},'finish_reason':'stop'}]}
        captured=[]
        def reply(req,**kwargs):
            captured.append(json.loads(req.data));return io.BytesIO(json.dumps(payload).encode())
        with patch('app.gateway.request.urlopen',side_effect=reply):
            gateway.respond_json('Return JSON')
            gateway.respond_json('Return JSON',response_schema={'type':'object','required':['ok']})
        self.assertEqual(captured[0]['response_format'],{'type':'json_object','schema':{}})
        self.assertEqual(captured[1]['response_format']['schema']['required'],['ok'])

    def gateway(self):
        return ResponsesGateway(SimpleNamespace(gateway_url='http://model.local/v1/chat/completions',
            gateway_model='fixture-model', gateway_token='private-fixture-token'))

    def test_incomplete_and_invalid_json_retry_without_accepting_partial_content(self):
        for invalid in ['{"pages":[{"page_id":1}', '{"pages":[1,]}', 'No JSON returned']:
            with self.subTest(invalid=invalid):
                gateway = self.gateway()
                gateway.respond = Mock(side_effect=[invalid, '{"pages":[1,2]}'])
                self.assertEqual(gateway.respond_json('Return both pages'), {'pages':[1,2]})
                self.assertEqual(gateway.respond.call_count, 2)
                self.assertIn('Return both pages', gateway.respond.call_args.args[0])
                self.assertIn('complete', gateway.respond.call_args.args[0])

    def test_only_three_json_retries_and_last_raw_response_is_retained(self):
        gateway = self.gateway()
        gateway.respond = Mock(return_value='{"pages":[')
        with self.assertRaises(GatewayJSONError) as caught:
            gateway.respond_json('Return pages')
        self.assertEqual(gateway.respond.call_count, 4)
        self.assertEqual(caught.exception.attempts, 4)
        self.assertEqual(caught.exception.raw_text, '{"pages":[')

    def test_page_owner_can_disable_nested_json_retries(self):
        gateway = self.gateway()
        gateway.respond = Mock(return_value='{"pages":[')
        with self.assertRaises(GatewayJSONError):
            gateway.respond_json('Return page', json_retries=0)
        self.assertEqual(gateway.respond.call_count, 1)

    def test_transport_failure_is_not_repeated_by_json_validation(self):
        gateway = self.gateway()
        gateway.respond = Mock(side_effect=GatewayError('transport exhausted its retries'))
        with self.assertRaisesRegex(GatewayError, 'transport exhausted'):
            gateway.respond_json('Return page')
        self.assertEqual(gateway.respond.call_count, 1)

    def test_original_response_and_finish_reason_are_saved_privately(self):
        gateway = self.gateway()
        payloads = [
            {'choices':[{'message':{'content':'{"pages":['}, 'finish_reason':'length'}]},
            {'choices':[{'message':{'content':'{"pages":[1]}'}, 'finish_reason':'stop'}]},
        ]
        replies = [io.BytesIO(json.dumps(value).encode()) for value in payloads]
        with tempfile.TemporaryDirectory() as directory, patch('app.gateway.request.urlopen', side_effect=replies):
            root = Path(directory)/'responses'
            self.assertEqual(gateway.respond_json('Return page', json_record_dir=root), {'pages':[1]})
            first = json.loads((root/'attempt-1.json').read_text())
            self.assertEqual(first['rawText'], '{"pages":[')
            self.assertEqual(first['finishReasons'], ['length'])
            self.assertIn('不完整', first['parseError'])
            second = json.loads((root/'attempt-2.json').read_text())
            self.assertEqual(second['finishReasons'], ['stop'])
            self.assertNotIn('parseError', second)
            self.assertEqual(stat.S_IMODE((root/'attempt-1.json').stat().st_mode), 0o600)
            self.assertNotIn('private-fixture-token', (root/'attempt-1.json').read_text())

    def test_quoted_brackets_and_embedded_json_are_parsed(self):
        self.assertEqual(extract_json('Result: {"text":"[quoted] }", "pages":[1]} End'),
                         {'text':'[quoted] }', 'pages':[1]})


if __name__ == '__main__':
    unittest.main()
