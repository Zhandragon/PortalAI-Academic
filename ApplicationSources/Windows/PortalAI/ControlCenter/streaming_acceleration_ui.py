"""Shared immediate-save editor; storage and runtime checks never block Tk."""
from pathlib import Path
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

import streaming_acceleration as policy

# Editors in Settings and Chat must not interleave enable checks with uninstall.
# The manager still owns all process, path, checksum and removal safeguards.
_IO_LOCK = threading.Lock()


def _work(root, jobs, results):
    """Only plain data crosses this boundary; the worker owns no Tk objects."""
    tools = str(Path(root)/'Tools')
    if tools not in sys.path:
        sys.path.insert(0, tools)
    while True:
        job = jobs.get()
        if job is None:
            return
        serial, kind, changes = job
        values = None
        error = None
        with _IO_LOCK:
            try:
                if not root.is_dir():
                    raise OSError('PortalAI drive is unavailable; reconnecting does not reset saved settings.')
                if kind == 'save':
                    if changes.get('enabled'):
                        from manage_streaming_update import status
                        if not status(root)['installed']:
                            raise RuntimeError('Streaming v2 is not installed. Select it in the installer or run Tools/manage_streaming_update.py --install.')
                    values = policy.save(root, changes)
                elif kind == 'remove':
                    from manage_streaming_update import uninstall
                    uninstall(root)
                    values = policy.load(root)
                else:
                    values = policy.load(root)
            except Exception as exc:
                error = str(exc)
                if kind != 'load':
                    try:
                        values = policy.load(root)
                    except Exception:
                        pass
        results.put((serial, kind, values, error))


class _Editor:
    def __init__(self, parent, root):
        self.window = window = tk.Toplevel(parent)
        window._portalai_streaming_editor = self
        window.title('PortalAI streaming acceleration'); window.geometry('690x510')
        self.variables = {}; self.controls = []
        self.ready = False; self.closed = False; self.timer = None
        self.pending = {}; self.serial = 0; self.last_edit = 0
        self.next_poll = 0; self._enabled = None; self.saved = dict(policy.DEFAULTS)
        self.jobs = queue.Queue(); self.results = queue.SimpleQueue()
        self.worker = threading.Thread(target=_work, args=(Path(root), self.jobs, self.results),
                                       name='PortalAIStreamingSettings', daemon=True)
        body = ttk.Frame(window, padding=18); body.pack(fill='both', expand=True)
        ttk.Label(body, text='Independent streaming v2 · Experimental', font=('Segoe UI', 13, 'bold')).pack(anchor='w')
        ttk.Label(body, wraplength=650, text='Installed alongside the previous engine. Limited Windows checks passed; broad hardware acceptance and speed gains remain unverified. Changes save immediately and apply on the next model launch. Disabling restores the previous engine; model files stay unchanged.').pack(fill='x', pady=(8, 10))
        for key, label in (
            ('enabled', 'Enable streaming v2 (experimental)'),
            ('adaptive_cache', 'Adaptive GPU allocation and managed RAM expert cache'),
            ('async_transfers', 'Asynchronous transfers and bounded read-ahead'),
            ('separate_prefill', 'Use a separate, memory-budgeted prompt-processing strategy'),
            ('mtp', 'Use GLM MTP with target verification when memory permits')):
            var = self.variables[key] = tk.BooleanVar(window, value=self.saved[key])
            control = ttk.Checkbutton(body, text=label, variable=var, command=lambda k=key: self.change(k))
            control.pack(anchor='w', pady=3); self.controls.append(control)
        for key, label, choices in (
            ('cpu_share', 'CPU share of uncached experts', ('0', '0.125', '0.25', '0.5', '1')),
            ('prefetch', 'Maximum read-ahead experts', ('0', '1', '2', '4', '8')),
            ('ram_cache_mib', 'RAM cache cap in MiB (0 = automatic)', ('0', '512', '1024', '2048', '4096', '8192', '16384', '32768', '65536'))):
            row = ttk.Frame(body); row.pack(fill='x', pady=4)
            ttk.Label(row, text=label).pack(side='left')
            var = self.variables[key] = tk.StringVar(window, value=str(self.saved[key]))
            combo = ttk.Combobox(row, textvariable=var, values=choices, state='readonly', width=14)
            combo.pack(side='right'); combo.bind('<<ComboboxSelected>>', lambda _e, k=key: self.change(k))
            self.controls.append(combo)
        self.note = tk.StringVar(window, value='Reading saved settings…')
        ttk.Label(body, textvariable=self.note, wraplength=650).pack(fill='x', pady=10)
        previous = ttk.Button(body, text='Use previous engine', command=self.previous)
        previous.pack(side='left', anchor='s'); self.controls.append(previous)
        remove = ttk.Button(body, text='Uninstall v2', command=self.remove)
        remove.pack(side='left', anchor='s', padx=10); self.controls.append(remove)
        ttk.Button(body, text='Close', command=window.destroy).pack(side='right', anchor='s')
        window.bind('<Destroy>', self._destroy, add='+')
        self._set_controls(False)
        self.worker.start()
        self._pump()

    def _set_controls(self, enabled):
        if enabled == self._enabled:
            return
        self._enabled = enabled
        for control in self.controls:
            control.configure(state=('readonly' if isinstance(control, ttk.Combobox) else 'normal') if enabled else 'disabled')

    def _apply(self, values):
        self.saved = values
        for key, var in self.variables.items():
            value = values[key] if isinstance(var, tk.BooleanVar) else str(values[key])
            if var.get() != value:
                var.set(value)

    def _submit(self, kind, changes=None):
        self.serial += 1
        if kind != 'load':
            self.last_edit = self.serial
            self._set_controls(False)
        self.pending[self.serial] = kind
        self.jobs.put((self.serial, kind, changes))
        self.next_poll = time.monotonic()+.75

    def change(self, key):
        if not self.ready or any(kind != 'load' for kind in self.pending.values()):
            return
        try:
            value = self.variables[key].get()
            if key in ('prefetch', 'ram_cache_mib'): value = int(value)
            if key == 'cpu_share': value = float(value)
        except (ValueError, tk.TclError) as exc:
            self._apply(self.saved)
            messagebox.showerror('Streaming acceleration', str(exc), parent=self.window)
            return
        self.note.set('Saving settings…')
        self._submit('save', {key: value})

    def previous(self):
        self.variables['enabled'].set(False)
        self.change('enabled')

    def remove(self):
        if not messagebox.askyesno('Uninstall streaming v2', 'Remove only the v2 runtime? Model files, settings and the previous engine will remain.', parent=self.window):
            return
        self.note.set('Checking the running model and verified extension files…')
        self._submit('remove')

    def _pump(self):
        self.timer = None
        if self.closed:
            return
        while True:
            try:
                serial, kind, values, error = self.results.get_nowait()
            except queue.Empty:
                break
            self.pending.pop(serial, None)
            # A poll begun before an intentional edit cannot overwrite that edit.
            if serial < self.last_edit:
                continue
            if values is not None:
                self.ready = True
                self._apply(values)
            elif error:
                self.ready = False
            if error:
                self.note.set('Could not update settings: '+error)
                if kind != 'load':
                    messagebox.showerror('Streaming acceleration', error, parent=self.window)
                    if self.closed:
                        return
            elif kind == 'save':
                self.note.set('Saved. Existing inference is unchanged; the next model launch uses these choices.')
            elif kind == 'remove':
                self.note.set('Streaming v2 uninstalled. The previous engine remains available.')
            else:
                self.note.set('Settings synchronized. Memory limits remain enforced; CPU sharing and MTP can be slower on some hardware.')
        self._set_controls(self.ready and not any(kind != 'load' for kind in self.pending.values()))
        if not self.pending and time.monotonic() >= self.next_poll:
            self._submit('load')
        self.timer = self.window.after(50 if self.pending else 200, self._pump)

    def _destroy(self, event):
        if event.widget is not self.window or self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        # Accepted edits finish in order. Do not wait on a removable drive in Tk.
        self.jobs.put(None)


def open_settings(parent, root):
    return _Editor(parent, root).window
