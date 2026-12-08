"""Cross-task protocol regressions using synthetic state and no UI effects."""
import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'Agent'), str(ROOT/'ControlCenter'), str(Path(__file__).parent)]
import native_chat as chat
from tool_schema import validate
from tool_protocol import correction_message, ToolArgumentStream
from test_chat_handoff import panel
try:
    import chat_tool_menu as menu
except ImportError:
    menu = None


def call(name, args, identifier='synthetic'):
    return {'id': identifier, 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(args)}}


class GeneralProtocolTests(unittest.TestCase):
    def test_format_repair_is_independent_of_media_or_shell_routing(self):
        for names in (['read_file'], ['science'], ['web'], ['media_tool']):
            text = correction_message(names)['content']
            self.assertNotIn('autoedit', text.lower())
            self.assertNotIn('ai_tools.py', text)
            self.assertIn('not executed', text)

    def test_depth_bound_applies_inside_unconstrained_arguments(self):
        nested = 0
        for _ in range(40):
            nested = {'child': nested}
        with self.assertRaisesRegex(ValueError, 'nesting'):
            validate({'input': nested}, {'type': 'object', 'properties': {'input': True}})
        with self.assertRaisesRegex(chat.InvalidToolArguments, 'nesting'):
            chat.validate_tool_batch([call('science', {'operation': 'help', 'input': nested})])

    def test_extreme_json_nesting_is_a_validation_error_not_parser_crash(self):
        row = call('science', {})
        row['function']['arguments'] = '{"input":' + '[' * 1200 + '0' + ']' * 1200 + '}'
        with self.assertRaises(chat.InvalidToolArguments):
            chat.validate_tool_batch([row])

    def test_stream_depth_limit_preserves_long_string_arguments(self):
        guard = ToolArgumentStream()
        guard.feed(json.dumps({'content': 'ordinary source text\n' * 4000}))
        self.assertTrue(guard.complete)
        with self.assertRaisesRegex(ValueError, 'nesting'):
            ToolArgumentStream().feed('{"input":' + '[' * 40)

    def test_unconstrained_values_still_require_finite_json(self):
        for value in ({'input': float('inf')}, {'input': [float('nan')]}):
            with self.assertRaises(ValueError):
                validate(value, {'type': 'object'})


@unittest.skipIf(menu is None, 'Progressive desktop menu is Windows-specific')
class ObservedMenuTests(unittest.TestCase):
    def schema(self, name, observation):
        p = panel()
        p.tool_runtime.root = p.root
        p._tool_selection = menu.Selection()
        p._tool_selection.sync(p)
        p._tool_selection.names = (name,)
        original = copy.deepcopy(chat.TOOLS)
        with patch('portal_navigation.observed', return_value=observation), \
             patch('desktop_control.desktop', return_value=SimpleNamespace(observation=observation)):
            rows = menu.request_menu(p, chat.TOOLS)
        self.assertEqual(chat.TOOLS, original)
        return next(r['function']['parameters'] for r in rows if r['function']['name'] == name)

    def test_portal_refresh_needs_no_prior_token(self):
        schema = self.schema('portal_ui', {'observation': 'fresh', 'pages': ['Chat'], 'buttons': ['Utilities']})
        validate({'action': 'state'}, schema)
        validate({'action': 'navigate', 'page': 'Chat', 'observation': 'fresh'}, schema)
        for args in ({'action': 'navigate', 'page': 'Chat'},
                     {'action': 'navigate', 'page': 'Chat', 'observation': 'stale'},
                     {'action': 'navigate', 'page': 'invented', 'observation': 'fresh'}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                validate(args, schema)

    def test_desktop_refresh_and_inventory_remain_available(self):
        schema = self.schema('computer', {'token': 'fresh', 'window': 123,
                             'backend': 'open-computer-use', 'targets': {'Save [7]': '7'}})
        for args in ({'action': 'windows'}, {'action': 'status'},
                     {'action': 'state', 'window': 456},
                     {'action': 'state', 'window': 123, 'offset': 12},
                     {'action': 'elements', 'window': 123}):
            with self.subTest(args=args):
                validate(args, schema)
        valid = {'action': 'invoke', 'window': 123, 'target': 'Save [7]', 'observation': 'fresh'}
        validate(valid, schema)
        for change in ({'observation': 'old'}, {'target': 'invented'}, {'window': 456}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate({**valid, **change}, schema)
        for missing in ('window', 'observation', 'target'):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                validate({k: v for k, v in valid.items() if k != missing}, schema)
        for action in ('click', 'double_click', 'move', 'drag', 'scroll', 'click_element'):
            with self.subTest(action=action), self.assertRaises(ValueError):
                validate({**valid, 'action': action}, schema)

    def test_first_observation_still_precedes_any_input(self):
        schema = self.schema('computer', None)
        validate({'action': 'windows'}, schema)
        with self.assertRaises(ValueError):
            validate({'action': 'invoke', 'window': 123, 'target': 'Save [7]', 'observation': 'invented'}, schema)

    def test_desktop_continuation_is_host_control_not_an_invented_user_message(self):
        p = panel()
        p.session['messages'][0]['content'] = 'Inspect the application window and report its title.'
        p._last_context_meta = {'budget': 8192}
        responses = [('', '', [call('portal_ui', {'action': 'state'})]),
                     ('I will inspect the window.', '', []), ('The title is Fixture.', '', [])]
        seen = []
        def reply(api):
            seen.append(copy.deepcopy(api))
            return responses.pop(0)
        with patch.object(p, 'stream_completion', side_effect=reply):
            p.agent_worker('synthetic')
        notice = seen[-1][-1]
        self.assertIn('host continuation control', notice['content'])
        self.assertEqual(notice['role'], 'system')
        self.assertEqual(sum(r['role'] == 'user' for r in p.session['messages']), 1)
        p.tool_runtime.execute.assert_called_once()


if __name__ == '__main__':
    unittest.main()
