import ast
import json
from pathlib import Path
import queue
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/p) for p in ('Agent','ControlCenter')]
import native_chat


class ReferenceRegressions(unittest.TestCase):
    def test_science_unix_runtime_selection_reaches_missing_asset_diagnostic(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);runtime=SimpleNamespace(root=root,_account_role=lambda:'admin')
            for platform in ('linux','darwin'):
                with self.subTest(platform=platform), patch.object(native_chat,'os',SimpleNamespace(name='posix')), \
                     patch.object(sys,'platform',platform),patch.object(native_chat,'bootstrap_python',return_value=root/'python'):
                    result=json.loads(native_chat.ToolRuntime.science(runtime,'help'))
                self.assertFalse(result['success'])
                self.assertIn('science tool missing',result['error'])

    def legacy_function(self,name,env):
        tree=ast.parse((ROOT/'ControlCenter/portable_chat.py').read_text(encoding='utf-8'))
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'legacy-chat-fixture','exec'),env)
        return env[name]

    def test_legacy_worker_reports_error_as_data_without_any_tk_calls(self):
        events=queue.SimpleQueue()
        def unavailable(*args,**kwargs):raise RuntimeError('synthetic connection failure')
        env=dict(events=events,post_json=unavailable,api='http://synthetic.invalid',model='fixture',
                 messages=[],tools=[],funcs={},json=json)
        self.legacy_function('agent_turn',env)()
        rows=[]
        while not events.empty():rows.append(events.get_nowait())
        self.assertEqual(rows[0],('status','Thinking…'))
        self.assertEqual(rows[1],('message','Error',"RuntimeError('synthetic connection failure')"))
        self.assertEqual(rows[-1],('idle','Qwen · fixture'))

    def test_legacy_double_submit_retains_the_new_draft(self):
        prompt=Mock();env=dict(busy=[True],prompt=prompt)
        self.assertEqual(self.legacy_function('submit',env)(),'break')
        prompt.get.assert_not_called();prompt.delete.assert_not_called()


if __name__=='__main__':unittest.main()
