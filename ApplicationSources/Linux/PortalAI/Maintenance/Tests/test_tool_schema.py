"""Generic argument schemas, atomic rejection and bounded correction admission."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'ControlCenter'),str(Path(__file__).parent)]
import native_chat as chat
from tool_schema import validate,check_schema
from test_tool_protocol_recovery import fixture,call,PRINTED


class ToolSchemaTests(unittest.TestCase):
    def test_all_registered_schemas_are_supported(self):
        for row in chat.TOOLS:
            with self.subTest(tool=row['function']['name']):check_schema(row['function']['parameters'])

    def test_dynamic_discovery_schema_accepts_names_and_rejects_duplicates(self):
        from tool_schema import validate_calls
        schema={'type':'array','uniqueItems':True}
        validate([True,1],schema)
        for duplicate in ([1,1.0],[{'x':[1]},{'x':[1.0]}]):
            with self.assertRaisesRegex(ValueError,'unique'):validate(duplicate,schema)
        try:from chat_tool_menu import discovery
        except ImportError:return  # Unix uses its complete compact menu.
        menu=[discovery(chat.TOOLS)]
        check_schema(menu[0]['function']['parameters'])
        validate_calls([(None,'tool_help',{'tools':['read_file']})],menu)
        with self.assertRaisesRegex(ValueError,'unique'):
            validate_calls([(None,'tool_help',{'tools':['read_file','read_file']})],menu)

    def test_malformed_envelope_can_be_corrected_but_examples_are_inert(self):
        from tool_protocol import classify_tool_format_failure
        malformed='<tool_call>{"name":"shell","arguments":{"command":}}</tool_call>'
        self.assertEqual(classify_tool_format_failure(malformed,tool_names=['shell'],request='Inspect the folder.'),'malformed-tool-envelope')
        self.assertIsNone(classify_tool_format_failure(malformed,tool_names=['shell'],request='Explain this tool-call syntax; do not execute it.'))
        self.assertIsNone(classify_tool_format_failure('An example: '+malformed,tool_names=['shell']))

    def test_type_required_enum_bounds_and_unknown_fields(self):
        schema={'type':'object','properties':{'mode':{'type':'string','enum':['draft','preview']},
            'count':{'type':'integer','minimum':1,'maximum':3},'items':{'type':'array','items':{'type':'string'},'maxItems':2}},
            'required':['mode','count'],'additionalProperties':False}
        validate({'mode':'draft','count':2,'items':['a']},schema)
        for bad in ({'mode':'send','count':2},{'mode':'draft','count':'2'},
                    {'mode':'draft','count':True},{'mode':'draft','count':4},
                    {'count':2},{'mode':'draft','count':2,'invented':1},
                    {'mode':'draft','count':2,'items':['a','b','c']}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):validate(bad,schema)

    def test_duplicate_keys_nonfinite_and_nonobject_are_rejected(self):
        for raw in ('{"command":"a","command":"b"}','{"x":1e999}','{"x":NaN}','[]'):
            c=call('id','unused');c['function']['arguments']=raw
            with self.subTest(raw=raw),self.assertRaises(chat.InvalidToolArguments):chat.validate_tool_batch([c])

    def test_whole_batch_is_withheld_then_only_fresh_valid_call_executes(self):
        p=fixture();bad=call('bad','unused');bad['function']['arguments']=json.dumps({'command':12})
        good=call('fresh','fresh fixture action')
        with patch.object(p,'stream_completion',side_effect=[('','',[call('old','must not run'),bad]),('','',[good]),('Done.','',[])]) as stream:
            p.agent_worker('synthetic')
        p.tool_runtime.execute.assert_called_once_with('shell',{'command':'fresh fixture action'})
        self.assertIn('expected string',stream.call_args_list[1].args[0][-1]['content'])
        self.assertFalse(any(c.get('id')=='old' for row in p.session['messages'] for c in row.get('tool_calls',[])))

    def test_correction_reuses_reserves_without_dropping_input(self):
        p=fixture();p._reply_without_tools=False;p._last_context_meta={'budget':4096,'output_reserve':2048,'checkpoint_reserve':400,
            'session_id':p.session.get('id')};original=copy.deepcopy(p.session['messages']);seen=[];state={'used':False}
        def generate(api):
            seen.append((copy.deepcopy(api),copy.deepcopy(getattr(p,'_completion_overrides',None))))
            return ('','',[call('fresh','new fixture command')]) if len(seen)>1 else (PRINTED,'',[])
        with patch.object(p,'stream_completion',side_effect=generate):
            result=p._completion_with_tool_repair(original,4096,'Make the requested change.',state)
        self.assertTrue(result[-1]);self.assertEqual(seen[1][0][:-1],original)
        self.assertFalse(seen[1][1]['chat_template_kwargs']['enable_thinking'])
        self.assertLessEqual(state['format_budget']['output_tokens'],2048)
        self.assertEqual(state['format_budget']['checkpoint_reserve_reused'],400)
        self.assertEqual(p.session['messages'],original)
        p.tool_runtime.execute.assert_not_called()

    def test_repeat_and_id_collision_remain_hard_failures(self):
        with self.assertRaises(chat.InvalidToolBatch):chat.validate_tool_batch([call('same','a'),call('same','b')])
        with self.assertRaises(chat.InvalidToolBatch):chat.validate_tool_batch([call('one','a'),call('two','a')])

if __name__=='__main__':unittest.main()
