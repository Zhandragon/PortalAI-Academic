"""One labeled loading selector backed by the same portable policy in both tabs."""
import tkinter as tk
from native_streaming import MODE_LABELS


def memory_selector(skin, parent, mode):
    display = tk.StringVar(parent, value=MODE_LABELS[mode.get()])
    combo = skin.combo(parent, display, list(MODE_LABELS.values()))
    combo.configure(width=19)
    reverse = {label: key for key, label in MODE_LABELS.items()}
    combo.bind('<<ComboboxSelected>>', lambda _e: mode.set(reverse[display.get()]), add='+')
    trace = mode.trace_add('write', lambda *_: display.set(MODE_LABELS[mode.get()]))
    combo.bind('<Destroy>', lambda e: mode.trace_remove('write', trace) if e.widget is combo else None, add='+')
    combo._loading_label = display
    return combo
