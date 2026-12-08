"""Control routing and bounded refresh with synthetic data."""
from pathlib import Path
import queue
import sys
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/p) for p in ('Agent','ControlCenter','Maintenance/Tests')]
import settings_page as settings
import chat_effort_ui as effort
import chat_selection
from test_chat_effort_ui import controls
from ui_extensions import DocumentationPanel
from test_settings_surfaces_tk import LIGHT, INVENTORY, hardware_fixture
from tk_fixture_cleanup import finish_tk_fixture


class LogicHooks(unittest.TestCase):
    def test_newer_hardware_preview_is_not_lost_while_old_probe_runs(self):
        values = {'selection':'auto','backend':'cpu','context_tokens':'4096',
                  'variant_preference':'standard','memory_mode':'auto','weight_edit_profile':'original'}
        p = SimpleNamespace(probing=set(), _probe_pending=set(), _probe_serial={'chat':0},
                            statuses={'chat':Mock()}, section_buttons={'chat':(Mock(),Mock())},
                            results=queue.Queue(), values=lambda _:dict(values), root_dir=ROOT,
                            winfo_exists=lambda:False)
        p.probe = settings.SettingsPage.probe.__get__(p)
        jobs=[]; samples=[]
        def build(root, policy, **_):
            samples.append(policy['context_tokens'])
            return {'model':{'id':'synthetic','context_tokens':policy['context_tokens'],'gpu_layers':0},'backend':{'backend':'cpu'}}
        with patch.object(settings.threading,'Thread',side_effect=lambda **kw:SimpleNamespace(start=lambda:jobs.append(kw['target']))), \
             patch.object(settings,'load_effective_policy',return_value={}), patch.object(settings,'build_plan',side_effect=build), \
             patch('native_streaming.describe',return_value='Synthetic plan'):
            p.probe(); values['context_tokens']='8192'; p.probe(); p.probe()
            self.assertEqual(len(jobs),1)
            jobs[0](); settings.SettingsPage.poll(p)
            self.assertEqual(len(jobs),2)
            jobs[1](); settings.SettingsPage.poll(p)
        self.assertEqual(samples,[4096,8192])
        self.assertFalse(p.probing)
        self.assertIn('8192 tokens',p.statuses['chat'].set.call_args.args[0])

    def test_weight_profile_change_invalidates_cached_effort_preview(self):
        c=controls(); c._choice_signature=None; c._probe_serial=0; c.uncensored=Mock();c._sync_linked_voice=Mock()
        c._module.side_effect=lambda name:chat_selection if name=='chat_selection' else c.policy
        policy={'selection':'auto','variant_preference':'standard','memory_mode':'auto','context_tokens':8192}
        preferences={'chat':'balanced','tools':'balanced'}
        c.sync_saved_choice(policy=policy,preferences=preferences)
        c.refresh_capabilities.reset_mock(); c.capability_data={'selected':{'available':True}}
        c.sync_saved_choice(policy={**policy,'weight_edit_profile':'synthetic-edit'},preferences=preferences)
        c.refresh_capabilities.assert_called_once()
        self.assertIsNone(c.capability_data)

    def test_effort_help_lists_every_current_slider_choice(self):
        c=controls(); c.capability_data={}; c.active_plan=None
        text=c.details_text()
        for name in chat_selection.SIZE_LEVELS:
            self.assertIn(chat_selection.SIZE_LABELS[name], text)


class WidgetHooks(unittest.TestCase):
    def setUp(self):
        self.app=tk.Tk();self.app.geometry('1000x760-10000-10000');self.errors=[]
        self.app.report_callback_exception=lambda *args:self.errors.append(args)
        self.page=None
    def tearDown(self):
        if self.page:self.page.destroy();self.page=None
        finish_tk_fixture(self.app);self.assertEqual(self.errors,[])
    def test_help_refill_draws_once_and_keeps_selection(self):
        panel=DocumentationPanel(self.app,LIGHT);self.app.update()
        with patch.object(panel.listbox,'_draw',wraps=panel.listbox._draw) as draw:
            panel._refill()
        self.assertEqual(draw.call_count,1)
        self.assertEqual(panel.keys[panel.listbox.curselection()[0]],'quick_start')
        panel.show_topic('expert_streaming');self.app.update()
        self.assertEqual(panel.current_topic,'expert_streaming')
        self.assertIn('Qwen4',panel.text.get('1.0','end'))
    @unittest.skipUnless('weight_profile_choices' in vars(settings),'Weight editor is Windows-specific')
    def test_background_profile_catalog_is_used_without_main_thread_storage(self):
        self.page,_=hardware_fixture(self.app)
        with patch.object(settings,'weight_profile_choices',side_effect=AssertionError('Read removable drive on Tk')):
            self.page.refresh_saved(policy=INVENTORY['policy'],profile_choices={'Original weights':'original'})


if __name__=='__main__':unittest.main()
