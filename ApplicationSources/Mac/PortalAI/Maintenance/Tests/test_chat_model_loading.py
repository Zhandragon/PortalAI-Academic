"""Six model positions and last-action-wins synchronization through real Tk controls."""
import copy
import json
from pathlib import Path
import queue
import sys
import tempfile
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'ControlCenter'),str(ROOT/'Maintenance/Tests')]
import chat_selection
import chat_effort_ui
import settings_page
from native_streaming import MODE_LABELS
from test_settings_surfaces_tk import LIGHT
from tk_fixture_cleanup import finish_tk_fixture


class ModelLoadingControls(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.models=[]
        self.glm=next(m['id'] for m in json.loads((ROOT/'Agent/streaming_models.json').read_text())['models'] if m['id'].startswith('glm53'))
        for identifier in ('qwen1.7-q8','qwen4-q4','qwen27-standard-q4','qwen36-moe-q3','qwen4-moe-standard-q4','qwen4-moe-abliterated-q4',self.glm):
            path=self.root/(identifier+'.gguf');path.write_bytes(b'fixture model')
            self.models.append({'id':identifier,'path':path.name,'label':identifier,'bytes':path.stat().st_size,
                                'installed':True,'variant':'abliterated' if 'abliterated' in identifier else 'standard'})
        self.policy={'selection':'qwen4-q4','variant_preference':'standard','backend':'auto','memory_mode':'auto',
                     'context_tokens':8192,'models':self.models}
        try:self.app=tk.Tk()
        except tk.TclError as exc:raise unittest.SkipTest(str(exc))
        self.app.withdraw();self.addCleanup(lambda:finish_tk_fixture(self.app))
        self.saves=[]
        def save(root,changes):self.policy.update(copy.deepcopy(changes));self.saves.append(copy.deepcopy(changes))
        self.save=save
        def load(root):return copy.deepcopy(self.policy)
        self.load=load
        patches=[patch.object(settings_page,'inventory',return_value={'models':self.models}),
                 patch.object(settings_page,'load_effective_policy',side_effect=load),
                 patch.object(settings_page,'save_personal',side_effect=save),
                 patch.object(settings_page,'require_user'),patch.object(settings_page,'can_user',return_value=True),
                 patch('account_permissions.require_user'),
                 patch.object(chat_effort_ui.ChatEffortControls,'refresh_capabilities')]
        for p in patches:p.start();self.addCleanup(p.stop)
        prefs=SimpleNamespace(load_preferences=lambda root,**kw:{'chat':chat_selection.tier_for_model(self.policy['selection']) or 'balanced','tools':'balanced'},save_preferences=Mock())
        modules={'runtime_policy':SimpleNamespace(load_effective_policy=load),'effort_policy':prefs,
                 'model_preferences':SimpleNamespace(save=save),'chat_selection':chat_selection}
        p=patch.object(chat_effort_ui.ChatEffortControls,'_module',side_effect=lambda name:modules[name]);p.start();self.addCleanup(p.stop)
        colors={**LIGHT,'cyan':LIGHT['accent'],'gold':LIGHT['gold_mid']}
        self.panel=SimpleNamespace(root=self.root,app=self.app,COL=colors,busy=False,settings={},ev=queue.Queue(),
                                   _notice=Mock(),_confirm=Mock(),store=SimpleNamespace(save_settings=Mock()))
        self.controls_host=tk.Frame(self.app,bg=colors['panel'])
        self.chat=chat_effort_ui.ChatEffortControls(self.panel,self.controls_host)
        self.settings=settings_page.SettingsPage(self.app,self.root,colors)
        self.settings.probe=Mock()
        self.settings.on_save=lambda:self.chat.sync_saved_choice(prompt_slow=True)
        self.chat.on_choice_saved=self.settings.sync_chat_choice
        self.chat.capability_data={'profiles':{level:{'available':True,'can_apply':True} for level in chat_selection.SIZE_LEVELS}}

    def test_qwen4_settings_and_slider_follow_latest_model_and_variant(self):
        self.settings.variables['selection'].set('qwen4-moe-standard-q4')
        self.settings._chat_choice_selected('selection')
        self.assertEqual(self.chat.size_profile,'qwen4')
        self.assertEqual(self.chat.scale.get(),chat_selection.SIZE_LEVELS.index('qwen4'))
        self.chat._changed('1')
        self.assertEqual(self.settings.values('chat')['selection'],'qwen4-q4')
        self.chat.capability_data={'profiles':{'qwen4':{'available':True,'can_apply':True}}}
        self.chat._changed(str(chat_selection.SIZE_LEVELS.index('qwen4')))
        self.assertEqual(self.settings.values('chat')['selection'],'qwen4-moe-standard-q4')
        if not (ROOT/'Agent/academic_policy.py').is_file():
            self.chat.uncensored.set(True);self.chat._variant_changed()
            self.assertEqual(self.settings.values('chat')['selection'],'qwen4-moe-abliterated-q4')
            self.settings.variables['variant_preference'].set('standard')
            self.settings._chat_choice_selected('variant_preference')
            self.assertFalse(self.chat.uncensored.get())
            self.assertEqual(self.policy['selection'],'qwen4-moe-standard-q4')

    def select_loading(self, owner, mode):
        combo=owner.memory_combo if owner is self.chat else owner.selectors['memory_mode']
        combo._loading_label.set(MODE_LABELS[mode]);combo.event_generate('<<ComboboxSelected>>')
        self.app.update_idletasks()

    def test_slider_reaches_glm_and_settings_tracks_exact_model(self):
        self.assertEqual(float(self.chat.scale.cget('to')),len(chat_selection.SIZE_LEVELS)-1)
        self.chat._changed(str(chat_selection.SIZE_LEVELS.index('glm')))
        self.assertEqual(self.policy['selection'],self.glm)
        self.assertEqual(self.chat.size_profile,'glm');self.assertEqual(self.chat.profile,'deep')
        self.assertEqual(self.chat.uncensored.get(),'abliterated' in self.glm)
        self.assertEqual(self.settings.values('chat')['selection'],self.policy['selection'])

    def test_settings_model_moves_slider_and_new_slider_action_wins(self):
        self.settings.variables['selection'].set(self.glm)
        self.settings._chat_choice_selected('selection')
        self.assertEqual(self.chat.scale.get(),chat_selection.SIZE_LEVELS.index('glm'))
        self.chat.capability_data={'profiles':{'moe':{'available':True,'can_apply':True}}}
        self.chat._changed('3')
        self.assertEqual(self.policy['selection'],'qwen36-moe-q3')
        self.assertEqual(self.settings.values('chat')['selection'],'qwen36-moe-q3')
        self.assertFalse(self.chat.uncensored.get())

    def test_loading_is_immediate_in_both_tabs_and_latest_action_wins(self):
        self.select_loading(self.settings,'stream')
        self.assertEqual(self.policy['memory_mode'],'stream');self.assertEqual(self.chat.memory_mode.get(),'stream')
        self.select_loading(self.chat,'resident')
        self.assertEqual(self.policy['memory_mode'],'resident')
        self.assertEqual(self.settings.variables['memory_mode'].get(),'resident')
        self.assertNotIn('memory_mode',self.settings._dirty)
        self.select_loading(self.settings,'auto')
        self.assertEqual(self.chat.memory_mode.get(),'auto')

    def test_older_loading_draft_cannot_overwrite_new_chat_choice(self):
        self.settings.variables['memory_mode'].set('offload')
        self.settings.variables['context_tokens'].set('4096')
        self.assertIn('memory_mode',self.settings._dirty)
        self.select_loading(self.chat,'resident')
        self.assertEqual(self.settings.values('chat')['memory_mode'],'resident')
        self.assertEqual(self.settings.values('chat')['context_tokens'],'4096')
        self.assertNotIn('memory_mode',self.settings._dirty)

    def test_busy_chat_cannot_change_loading(self):
        self.panel.busy=True
        self.select_loading(self.chat,'stream')
        self.assertEqual(self.policy['memory_mode'],'auto');self.assertEqual(self.chat.memory_mode.get(),'auto')

    def test_slow_glm_requires_explicit_warning_acceptance(self):
        self.chat.capability_data={'profiles':{'glm':{'available':True,'can_apply':False,'locked':True,'warning':'Very slow'}}}
        self.chat._changed(str(chat_selection.SIZE_LEVELS.index('glm')))
        self.assertEqual(self.policy['selection'],'qwen4-q4')
        self.panel._confirm.assert_called_once()
        self.panel._confirm.call_args.args[2]()
        self.assertEqual(self.policy['selection'],self.glm)
        self.assertTrue(self.chat.session_unlocked)

    def test_warning_cannot_overwrite_a_newer_settings_selection(self):
        self.chat.capability_data={'profiles':{'glm':{'available':True,'can_apply':False,'locked':True,'warning':'Very slow'}}}
        self.chat._changed(str(chat_selection.SIZE_LEVELS.index('glm')));accept=self.panel._confirm.call_args.args[2]
        self.settings.variables['selection'].set('qwen1.7-q8');self.settings._chat_choice_selected('selection')
        accept()
        self.assertEqual(self.policy['selection'],'qwen1.7-q8')

    def receive_selected(self, plan):
        self.chat.receive_capabilities({'serial':self.chat._probe_serial,
            'result':{'selected':plan,'profiles':{self.chat.size_profile:plan}}})

    def test_settings_slow_choice_offers_session_confirmation(self):
        self.settings.variables['selection'].set(self.glm)
        self.settings._chat_choice_selected('selection')
        self.receive_selected({'available':True,'can_apply':False,'locked':True,'warning':'Slow drive reads'})
        self.assertEqual(self.panel._confirm.call_args.kwargs['yes_text'],'Allow for this session')
        self.assertFalse(self.chat.session_unlocked)
        self.panel._confirm.call_args.args[2]()
        self.assertTrue(self.chat.session_unlocked)
        self.assertTrue(self.chat.admit_request())

    def test_send_requires_allowing_saved_slow_choice_after_restart(self):
        self.policy['selection']=self.glm;self.chat.sync_saved_choice()
        self.receive_selected({'available':True,'can_apply':False,'locked':True,'warning':'Slow'})
        self.panel._confirm.assert_not_called()
        self.assertFalse(self.chat.admit_request())
        self.panel._confirm.assert_called_once()

    def test_obsolete_settings_confirmation_cannot_unlock_newer_choice(self):
        self.settings.variables['selection'].set(self.glm);self.settings._chat_choice_selected('selection')
        self.receive_selected({'available':True,'can_apply':False,'locked':True})
        allow=self.panel._confirm.call_args.args[2]
        self.settings.variables['selection'].set('qwen4-q4');self.settings._chat_choice_selected('selection')
        allow();self.assertFalse(self.chat.session_unlocked)

    def test_unavailable_route_stays_blocked_even_after_session_unlock(self):
        self.chat.session_unlocked=True
        self.receive_selected({'available':False,'can_apply':False,'reason':'Insufficient memory'})
        self.assertFalse(self.chat.admit_request())
        self.assertIn('Insufficient memory',self.panel._notice.call_args.args[1])

    def test_controls_fit_default_and_narrow_composer_without_clipping(self):
        self.app.deiconify()
        from ui_extensions import ResponsiveFlow
        from elegant_native_ui import ElegantButton
        self.controls_host.pack(fill='x')
        actions=ResponsiveFlow(self.controls_host,bg=self.panel.COL['panel'],hgap=5,vgap=4)
        for caption in ('Hands-free','Mic','Hold','Stop','Send'):
            actions.add(ElegantButton(actions,text=caption,bg=self.panel.COL['panel2'],fg=self.panel.COL['text']))
        self.chat.mount(actions)
        self.policy['selection']=self.glm;self.chat.sync_saved_choice()
        self.receive_selected({'available':True,'can_apply':False,'locked':True,
                               'model':{'id':self.glm,'memory_route':'expert-cache'}})
        self.chat.label.configure(text='GLM 5.3 Flash · locked · TTS Qwen')
        self.chat._queue_layout()
        for width in (866,960,440,866):
            self.app.geometry(f'{width}x230+10000+10000')
            self.app.update_idletasks();self.app.update()
            for flow in (self.chat.widget,actions):
                for child in flow._items:
                    self.assertGreaterEqual(child.winfo_width(),child.winfo_reqwidth())
                    self.assertLessEqual(child.winfo_x()+child.winfo_width(),flow.winfo_width())
                    self.assertLessEqual(child.winfo_y()+child.winfo_height(),flow.winfo_height())
            if width >= 866:
                self.assertEqual(self.chat.widget.winfo_y(),self.chat.memory_widget.winfo_y())
                self.assertGreaterEqual(self.chat.memory_widget.winfo_x(),self.chat.widget.winfo_width()+12)
                self.assertGreaterEqual(actions.winfo_y(),self.chat.widget.winfo_height())
                self.assertLessEqual(actions.winfo_y()+actions.winfo_height(),70)
            else:
                self.assertGreater(self.chat.memory_widget.winfo_y(),self.chat.widget.winfo_y())
            self.assertGreaterEqual(self.chat.memory_caption.winfo_width(),self.chat.memory_caption.winfo_reqwidth())
            self.assertEqual(int(str(self.chat.memory_caption.cget('wraplength'))),0)
            self.assertEqual(int(str(self.chat.memory_status.cget('wraplength'))),0)
        actions.grid_remove()  # Existing Compact Mode hides this native row.
        self.app.geometry('900x230+10000+10000')
        self.app.update_idletasks();self.app.update()
        self.assertFalse(actions.winfo_ismapped())
        actions.grid()
        self.app.update_idletasks();self.app.update()
        self.assertTrue(actions.winfo_ismapped())


if __name__=='__main__':unittest.main()
