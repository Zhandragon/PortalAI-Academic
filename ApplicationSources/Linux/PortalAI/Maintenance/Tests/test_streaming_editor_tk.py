"""Real controls with slow synthetic I/O; never touch an installed runtime."""
from pathlib import Path
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/p) for p in ('Agent', 'ControlCenter', 'Tools')]
import streaming_acceleration as policy
import streaming_acceleration_ui as ui
import manage_streaming_update as manager
from tk_fixture_cleanup import finish_tk_fixture


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class StreamingEditorTests(unittest.TestCase):
    def setUp(self):
        self.app = tk.Tk(); self.app.geometry('800x600-10000-10000')
        self.errors = []
        self.app.report_callback_exception = lambda *args: self.errors.append(args)
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.windows = []

    def tearDown(self):
        for window in self.windows:
            editor = getattr(window, '_portalai_streaming_editor', None)
            if window.winfo_exists(): window.destroy()
            if editor:
                editor.worker.join(3)
                self.assertFalse(editor.worker.is_alive())
        self.windows.clear()
        finish_tk_fixture(self.app)
        self.temp.cleanup()
        self.assertEqual(self.errors, [])

    def open(self):
        window = ui.open_settings(self.app, self.root)
        window.geometry('690x510-10000-10000')
        self.windows.append(window)
        return window

    def wait(self, condition, seconds=3):
        deadline = time.monotonic()+seconds
        while not condition() and time.monotonic()<deadline:
            self.app.update(); time.sleep(.005)
        self.assertTrue(condition(), 'Synthetic UI operation did not finish')

    def control(self, window, text):
        return next(w for w in descendants(window) if isinstance(w, (ttk.Button, ttk.Checkbutton)) and w.cget('text') == text)

    def test_open_and_refresh_do_not_wait_for_storage(self):
        original = policy.load
        def slow(root):
            time.sleep(.25)
            return original(root)
        with patch.object(policy, 'load', side_effect=slow):
            start = time.monotonic(); window = self.open()
            self.assertLess(time.monotonic()-start, .15)
            editor = window._portalai_streaming_editor
            self.wait(lambda: editor.ready)
            ticks = []
            editor.next_poll = 0
            self.app.after(15, lambda: ticks.append(True))
            self.wait(lambda: bool(ticks), seconds=.15)
            window.destroy(); editor.worker.join(2)

    def test_every_storage_operation_runs_off_tk_and_both_views_refresh(self):
        original_load, original_save = policy.load, policy.save
        main = threading.get_ident()
        def load(root):
            self.assertNotEqual(threading.get_ident(), main)
            return original_load(root)
        def save(root, changes):
            self.assertNotEqual(threading.get_ident(), main)
            return original_save(root, changes)
        with patch.object(policy, 'load', side_effect=load), patch.object(policy, 'save', side_effect=save), \
             patch.object(manager, 'status', return_value={'installed': True}):
            first, second = self.open(), self.open()
            a, b = first._portalai_streaming_editor, second._portalai_streaming_editor
            self.wait(lambda: a.ready and b.ready)
            self.control(first, 'Enable streaming v2 (experimental)').invoke()
            self.wait(lambda: not a.pending)
            b.next_poll = 0
            self.wait(lambda: b.variables['enabled'].get())
            self.control(second, 'Use previous engine').invoke()
            self.wait(lambda: not b.pending)
            a.next_poll = 0
            self.wait(lambda: not a.variables['enabled'].get())

    def test_uninstall_is_background_and_preserves_manager_guards(self):
        window = self.open(); editor = window._portalai_streaming_editor
        self.wait(lambda: editor.ready)
        threads = []
        def remove(root):
            threads.append(threading.get_ident()); time.sleep(.25)
            raise RuntimeError('Stop the running model first')
        with patch.object(ui.messagebox, 'askyesno', return_value=True), \
             patch.object(ui.messagebox, 'showerror') as error, patch.object(manager, 'uninstall', side_effect=remove):
            start = time.monotonic(); self.control(window, 'Uninstall v2').invoke()
            self.assertLess(time.monotonic()-start, .1)
            self.wait(lambda: error.called)
            self.assertNotEqual(threads, [threading.get_ident()])
            self.assertIn('Stop the running model', error.call_args.args[1])

    def test_failed_enable_restores_saved_choice_and_does_not_save(self):
        window = self.open(); editor = window._portalai_streaming_editor
        self.wait(lambda: editor.ready)
        with patch.object(manager, 'status', return_value={'installed': False}), \
             patch.object(policy, 'save') as save, patch.object(ui.messagebox, 'showerror') as error:
            self.control(window, 'Enable streaming v2 (experimental)').invoke()
            self.wait(lambda: error.called)
            save.assert_not_called()
            self.assertFalse(editor.variables['enabled'].get())

    def test_old_poll_cannot_revert_a_queued_user_change(self):
        window = self.open(); editor = window._portalai_streaming_editor
        self.wait(lambda: editor.ready)
        entered, release = threading.Event(), threading.Event()
        original = policy.load
        def load(root):
            snapshot = original(root)
            if not entered.is_set():
                entered.set(); release.wait(2)
            return snapshot
        with patch.object(policy, 'load', side_effect=load), patch.object(manager, 'status', return_value={'installed': True}):
            editor.next_poll = 0
            self.wait(entered.is_set)
            self.control(window, 'Enable streaming v2 (experimental)').invoke()
            release.set()
            self.wait(lambda: not editor.pending)
            self.assertTrue(editor.variables['enabled'].get())
        self.assertTrue(original(self.root)['enabled'])

    def test_close_cancels_callbacks_without_waiting_for_drive(self):
        entered, release = threading.Event(), threading.Event()
        def load(_):
            entered.set(); release.wait(2); return dict(policy.DEFAULTS)
        with patch.object(policy, 'load', side_effect=load):
            window = self.open(); editor = window._portalai_streaming_editor
            self.wait(entered.is_set)
            start = time.monotonic(); window.destroy()
            self.assertLess(time.monotonic()-start, .1)
            release.set(); editor.worker.join(2)
            self.app.update()
            self.assertIsNone(editor.timer)

    def test_missing_drive_does_not_replace_choices_with_defaults(self):
        policy.save(self.root, {'cpu_share': .5})
        window = self.open(); editor = window._portalai_streaming_editor
        self.wait(lambda: editor.ready)
        with patch.object(ui.Path, 'is_dir', return_value=False):
            editor.next_poll = 0
            self.wait(lambda: not editor.ready)
            self.assertEqual(editor.variables['cpu_share'].get(), '0.5')
            self.assertIn('drive is unavailable', editor.note.get())
        editor.next_poll = 0
        self.wait(lambda: editor.ready)
        self.assertEqual(editor.variables['cpu_share'].get(), '0.5')


if __name__ == '__main__': unittest.main()
