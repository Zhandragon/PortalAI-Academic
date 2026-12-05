"""Real Tk tour navigation with synthetic pages; no accounts or live installation."""
import ast
import gc
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'ControlCenter'),str(Path(__file__).parent)]
from app_tour import AppTour,STEPS
from account_ui import _Dialog
from test_account_presentation_tk import LIGHT
from tk_fixture_cleanup import finish_tk_fixture


class TourResponsiveness(unittest.TestCase):
    def setUp(self):
        try:self.app=tk.Tk()
        except tk.TclError as exc:raise unittest.SkipTest(str(exc))
        self.app.geometry('1000x780-10000-10000')
        self.host=tk.Frame(self.app);self.host.pack(fill='both',expand=True)
        self.app._portalai_account_host=self.host
        for i in range(120):tk.Label(self.host,text=f'Synthetic background field {i}').grid(row=i//6,column=i%6)
        self.app.update()
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.selected='settings';self.visited=[]
        def navigate(page):self.visited.append(page);self.selected=page
        self.tour=AppTour(self.app,Path(self.tmp.name),lambda:LIGHT,navigate,lambda:self.selected)
        self.tour.remember=Mock()

    def tearDown(self):
        if self.tour.dialog is not None and not self.tour.dialog.closed:self.tour.close()
        remaining=finish_tk_fixture(self.app)
        self.tour=None;self.host=None;self.app=None;gc.collect()
        self.assertEqual(remaining,0)

    def test_all_steps_reuse_one_surface_without_screen_capture(self):
        with patch('account_presentation.snapshot_host',side_effect=AssertionError('Tour captured the screen')), \
             patch('account_ui._Dialog',wraps=_Dialog) as dialog:
            self.tour.start();self.app.update();first=self.tour.dialog
            ticks=[]
            for _ in STEPS[1:]:
                self.app.after_idle(lambda:ticks.append(True))
                self.tour.move(1);self.app.update()
                self.assertIs(self.tour.dialog,first)
                self.assertIsNone(first.surface.backdrop)
            self.assertEqual(len(ticks),len(STEPS)-1)
            self.assertEqual(dialog.call_count,1)
            self.tour.move(-1);self.app.update()
            self.assertEqual(self.tour.index,len(STEPS)-2)
            self.tour.close();self.app.update()
            self.assertEqual(self.selected,'settings')
            self.assertFalse(self.app._portalai_tour_active)
            self.assertIsNone(self.app._portalai_modal_guard.surface)

    def test_background_clicks_remain_blocked_and_remapped_widgets_reuse_guard(self):
        self.tour.start();self.app.update();guard=self.app._portalai_modal_guard
        self.assertFalse(guard.allowed(str(self.host)))
        self.assertTrue(guard.allowed(str(self.tour.dialog.surface.card)))
        before=set(guard.paths)
        guard.install(str(self.app));self.assertEqual(guard.paths,before)
        widget=tk.Button(self.tour.dialog.body,text='newly mapped');widget.pack();self.app.update()
        self.assertIn(guard.tag,widget.bindtags());self.assertIn(guard.tail,widget.bindtags())

    def test_launcher_label_accepts_the_slow_confirmation_anchor(self):
        tree=ast.parse((ROOT/'ControlCenter/PortableAI_GUI.py').read_text(encoding='utf-8'))
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='label'
                  and [arg.arg for arg in n.args.args]==['parent','text','size','fg','bold'])
        env={'tk':tk,'portal_display_font':lambda _: 'Arial','ui_font':lambda _: 'Arial','COLORS':LIGHT}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'launcher-label','exec'),env)
        widget=env['label'](self.host,'Allow the selected model?',anchor='nw',justify='left')
        self.assertEqual(widget.cget('anchor'),'nw')
        self.assertEqual(widget.cget('text'),'Allow the selected model?')

if __name__=='__main__':unittest.main()
