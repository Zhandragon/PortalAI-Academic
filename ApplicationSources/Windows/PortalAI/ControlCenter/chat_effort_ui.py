"""Compact chat effort controls; model switching is delegated to the lifecycle API."""
from __future__ import annotations

import importlib
from pathlib import Path
import sys
import threading
import time
import tkinter as tk

from elegant_native_ui import ElegantButton
from chat_selection import SIZE_LEVELS, SIZE_LABELS, size_for_model, effort_for_size
from native_streaming import MODES, MODE_HELP

LEVELS = ('fast', 'balanced', 'deep')


def requires_vision(session):
    """Images still in the uncompressed chat context cannot become silent text."""
    session = session or {}
    cursor = max(0, int((session.get('context_state') or {}).get('cursor') or 0))
    for message in (session.get('messages') or [])[cursor:]:
        if message.get('role') != 'user':
            continue
        content = message.get('content')
        if isinstance(content, list) and any(isinstance(row, dict) and row.get('type') == 'image_url' for row in content):
            return True
        for attachment in message.get('attachments') or []:
            if (str(attachment.get('mime') or '').startswith('image/') or
                Path(str(attachment.get('path') or '')).suffix.lower() in
                    ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff')):
                return True
    return False


def model_label(model):
    if isinstance(model, dict):
        model = model.get('id') or model.get('path') or model.get('model') or ''
    value = str(model or '')
    low = value.lower()
    if 'qwen4-moe' in low or 'qwen4-35b' in low:
        return 'Qwen4 35B-A3B Abliterated' if 'abliterated' in low or 'uncensored' in low else 'Qwen4 35B-A3B Standard'
    if 'glm53' in low or 'glm-5.3' in low:
        return 'GLM 5.3 Flash Abliterated' if 'abliterated' in low else 'GLM 5.3 Flash Standard'
    if 'qwen36-moe' in low or 'qwen3.6-35b' in low:
        return 'Qwen MoE 35B-A3B'
    if 'swift27' in low or 'swift-1.5' in low:
        return 'Swift 1.5 27B Coding'
    if 'qwen-vl2' in low or 'qwen3vl-2b' in low or 'qwen3-vl-2b' in low:
        return '2B Vision Abliterated' if 'abliterated' in low else '2B Vision'
    if 'qwen-vl4' in low or 'qwen3vl-4b' in low or 'qwen3-vl-4b' in low:
        return '4B Vision Abliterated' if 'abliterated' in low else '4B Vision'
    if '27' in low:
        if 'abliterated' in low or low in {'qwen27-q4', 'qwen27-q5'}:
            return '27B Abliterated'
        if 'standard' in low or 'qwen3.8-27b-q4_k_m.gguf' in low:
            return '27B Standard'
        return '27B'
    if '1.7' in low:
        return '1.7B Abliterated' if 'abliterated' in low else '1.7B'
    if 'qwen4' in low or 'qwen3-4b' in low or 'qwen3.8-4b' in low:
        return '4B Abliterated' if 'abliterated' in low else '4B'
    return Path(value).name if value else 'hardware auto'


def completion_options(result):
    """Allow only inference budget/template settings, never tools or messages."""
    data = result.get('completion_options') or {}
    output = {}
    if data.get('max_tokens') is not None:
        output['max_tokens'] = max(32, min(32768, int(data['max_tokens'])))
    if isinstance(data.get('chat_template_kwargs'), dict):
        thinking = data['chat_template_kwargs'].get('enable_thinking')
        if isinstance(thinking, bool):
            output['chat_template_kwargs'] = {'enable_thinking': thinking}
            reasoning = data['chat_template_kwargs'].get('reasoning_effort')
            if thinking and reasoning in ('low', 'medium', 'xhigh'):
                output['chat_template_kwargs']['reasoning_effort'] = reasoning
    return output


class ChatEffortControls:
    def __init__(self, panel, parent):
        self.panel = panel
        try:
            preferences = self._module('effort_policy').load_preferences(panel.root)
        except Exception:
            preferences = {}
        selected = preferences.get('chat', 'balanced')
        self.profile = str(selected).lower()
        if self.profile not in LEVELS:
            self.profile = 'balanced'
        self.tools_profile = str(preferences.get('tools', 'balanced')).lower()
        if self.tools_profile not in LEVELS:
            self.tools_profile = 'balanced'
        self.active_tools_profile = self.tools_profile
        self.session_unlocked = False
        self.active_options = {}
        self.active_plan = None
        self.capability_data = None
        self._probe_serial = 0
        self._details = None
        self.on_choice_saved = None
        self._choice_signature = None
        self._saved_memory_mode = 'auto'
        self._automatic_model = None
        self.size_profile = self.profile
        self._choice_notice_pending = False
        colors = panel.COL
        from ui_extensions import ResponsiveFlow
        self.widget = ResponsiveFlow(parent, bg=colors['panel'], hgap=6, vgap=4)
        slider = tk.Frame(self.widget, bg=colors['panel'])
        self.widget.add(slider)
        tk.Label(slider, text='Chat effort', bg=colors['panel'], fg=colors['muted'],
                 font=('Segoe UI Variable Text', 8)).pack(side='left', padx=(5, 2))
        from gold_controls import GoldScale
        self.scale = GoldScale(slider,from_=0,to=len(SIZE_LEVELS)-1,resolution=1,length=150,
                               palette=colors,command=self._changed)
        self.scale.set(LEVELS.index(self.profile))
        self.scale.pack(side='left', padx=2)
        self.label = tk.Label(self.widget, text=self.profile.title(), bg=colors['panel'],
                              fg=colors['cyan'], font=('Segoe UI Variable Text', 8))
        self.widget.add(self.label)
        self.uncensored = tk.BooleanVar(self.widget, value=False)
        self.variant_check = tk.Checkbutton(self.widget, text='Uncensored', variable=self.uncensored,
            command=self._variant_changed, bg=colors['panel'], fg=colors['text'],
            activebackground=colors['panel'], activeforeground=colors['text'],
            selectcolor=colors['panel2'], font=('Segoe UI Variable Text', 8), bd=0, highlightthickness=0)
        self.widget.add(self.variant_check)
        self.details_button = ElegantButton(self.widget, text='\u2026', command=self.open_details,
            bg=colors['panel2'], fg=colors['text'], relief='flat', bd=0, padx=6, pady=3)
        self.widget.add(self.details_button)
        from settings_style import SettingsSkin
        from model_loading_ui import memory_selector
        self.memory_widget = tk.Frame(parent, bg=colors['panel'])
        self.memory_skin = SettingsSkin(self.memory_widget, colors)
        loading = self.memory_skin.frame(self.memory_widget)
        loading.pack(anchor='w')
        self.memory_caption = self.memory_skin.remember(
            tk.Label(loading, text='Model loading', font=('Segoe UI Variable Text', 8)),
            bg='panel', fg='muted')
        self.memory_caption.pack(side='left', padx=(5, 5))
        self.memory_mode = tk.StringVar(self.memory_widget, value='auto')
        self.memory_combo = memory_selector(self.memory_skin, loading, self.memory_mode)
        self.memory_combo.pack(side='left', padx=2)
        self.memory_combo.bind('<<ComboboxSelected>>', self._memory_changed, add='+')
        self.memory_status = self.memory_skin.remember(
            tk.Label(self.memory_widget, anchor='w', font=('Segoe UI Variable Text', 8)),
            bg='panel', fg='muted')
        self.memory_status.pack(anchor='w', padx=5)
        self.sync_saved_choice(refresh=False)
        panel.app.after(250, self.refresh_capabilities)


    def mount(self, actions):
        """Keep loading beside effort, spanning the two compact control rows."""
        self._actions = actions
        self._layout_pending = None
        self._layout_signature = None
        self._layout_disposed = False
        self.widget.master.bind('<Destroy>', self._dispose_layout, add='+')
        self.widget.master.bind('<Configure>', self._queue_layout, add='+')
        self._queue_layout()

    def _dispose_layout(self, event):
        if event.widget is not self.widget.master:
            return
        self._layout_disposed = True
        if self._layout_pending is not None:
            try:
                self.widget.master.after_cancel(self._layout_pending)
            except tk.TclError:
                pass
            self._layout_pending = None

    def _queue_layout(self, _event=None):
        if not hasattr(self, '_actions') or self._layout_disposed:
            return
        host = self.widget.master
        if self._layout_pending is not None:
            host.after_cancel(self._layout_pending)
        self._layout_pending = host.after_idle(self._layout_controls)

    def _layout_controls(self):
        self._layout_pending = None
        host = self.widget.master
        if not host.winfo_exists():
            return
        def natural_width(flow):
            items = [w for w in flow._items if w.winfo_exists()]
            return sum(w.winfo_reqwidth() for w in items) + max(0, len(items)-1)*flow._hgap
        left = max(natural_width(self.widget), natural_width(self._actions))
        loading = self.memory_widget.winfo_reqwidth()
        width = host.winfo_width()
        wide = width >= left + 12 + loading
        signature = (width, left, loading, wide)
        if signature == self._layout_signature:
            return
        actions_hidden = self._layout_signature is not None and not self._actions.winfo_manager()
        self._layout_signature = signature
        for child in (self.widget, self.memory_widget, self._actions):
            child.grid_forget()
        host.grid_columnconfigure(0, weight=0 if wide else 1, minsize=left if wide else 0)
        host.grid_columnconfigure(1, weight=1 if wide else 0, minsize=0)
        if wide:
            self.widget.grid(row=0, column=0, sticky='ew')
            self._actions.grid(row=1, column=0, sticky='ew', pady=(3, 0))
            self.memory_widget.grid(row=0, column=1, rowspan=2, sticky='nw', padx=(12, 0))
        else:
            self.widget.grid(row=0, column=0, columnspan=2, sticky='ew')
            self.memory_widget.grid(row=1, column=0, columnspan=2, sticky='w', pady=(3, 0))
            self._actions.grid(row=2, column=0, columnspan=2, sticky='ew', pady=(3, 0))
        if actions_hidden:
            self._actions.grid_remove()  # Compact Mode owns this temporary hiding.
        self.widget._queue()
        self._actions._queue()

    def _module(self, name):
        agent = str(Path(self.panel.root) / 'Agent')
        if agent not in sys.path:
            sys.path.insert(0, agent)
        return importlib.import_module(name)

    def sync_saved_choice(self, *, refresh=True, policy=None, preferences=None, loaded_model=None, prompt_slow=False):
        if self.panel.busy: return  # Keep the current request's admitted options intact.
        if policy is None: policy = self._module('runtime_policy').load_effective_policy(self.panel.root)
        if preferences is None: preferences = self._module('effort_policy').load_preferences(self.panel.root, policy=policy)
        selection = self._module('chat_selection')
        variant = selection.selected_variant(policy)
        # The saved explicit model is authoritative even if an older effort read
        # arrives with it. Automatic observations are scoped to this exact choice.
        profile = selection.tier_for_model(policy.get('selection')) or preferences['chat']
        signature = (policy.get('selection'), variant, policy.get('backend'),
                     policy.get('context_tokens'), preferences['chat'], policy.get('_profile_id'), policy.get('memory_mode', 'auto'),
                     policy.get('weight_edit_profile', 'original'))
        automatic = getattr(self, '_automatic_model', None)
        if automatic and automatic[0] != signature: automatic = None
        if policy.get('selection') == 'auto' and isinstance(loaded_model, dict):
            model = next((m for m in policy.get('models', []) if m['id'] == loaded_model.get('id')), None)
            tier = selection.tier_for_model(loaded_model.get('id'))
            if model is not None and tier and not model.get('vision_only') and not model.get('coding_specialist'):
                automatic = (signature, dict(loaded_model), tier)
        if automatic: profile = automatic[2]
        size = size_for_model((automatic[1] if automatic else {}).get('id') or policy.get('selection')) or profile
        observed_changed = automatic != getattr(self, '_automatic_model', None)
        self._automatic_model = automatic
        if signature == self._choice_signature and profile == self.profile and not observed_changed: return
        self._choice_signature = signature
        self._choice_notice_pending = prompt_slow
        if not automatic: self._sync_linked_voice(profile)
        self.profile = profile
        self.size_profile = size
        self.scale.set(SIZE_LEVELS.index(size)); self.uncensored.set(variant == 'uncensored')
        self._saved_memory_mode = policy.get('memory_mode', 'auto')
        if hasattr(self, 'memory_mode'): self.memory_mode.set(self._saved_memory_mode)
        self.active_options = {}; self.active_plan = None; self.capability_data = None
        self._probe_serial += 1  # Discard an old variant/model probe immediately.
        self._render()
        if refresh: self.refresh_capabilities()


    def _save_model_choice(self, *, level=None, uncensored=None):
        from account_permissions import require_user
        require_user(self.panel.root, getattr(self.panel.app, '_portalai_account_session', None))
        policy = self._module('runtime_policy').load_effective_policy(self.panel.root)
        changes = self._module('chat_selection').choice_changes(
            self.panel.root, policy, level=level, uncensored=uncensored)
        self._module('model_preferences').save(self.panel.root, changes)
        self.sync_saved_choice()
        if self.on_choice_saved: self.on_choice_saved()

    def _sync_linked_voice(self, level):
        from voice_policy import after_effort_change
        updated = after_effort_change(self.panel.settings, level)
        # Automatic remains automatic; no preference write on a mere repaint.
        if updated['tts_model'] != self.panel.settings.get('tts_model', 'auto'):
            self.panel.settings.update(updated)
            self.panel.store.save_settings()

    def _variant_changed(self):
        if self.panel.busy:
            self.uncensored.set(self._choice_signature[1] == 'uncensored')
            return
        try: self._save_model_choice(uncensored=bool(self.uncensored.get()))
        except Exception as exc:
            self.uncensored.set(self._choice_signature[1] == 'uncensored')
            self.panel._notice('Chat variant', 'Could not save the model choice: ' + str(exc), kind='error')

    def _changed(self, value):
        chosen = SIZE_LEVELS[max(0, min(len(SIZE_LEVELS)-1, int(float(value))))]
        current = getattr(self, 'size_profile', self.profile)
        if chosen == current:
            return
        if self.panel.busy:
            self.scale.set(SIZE_LEVELS.index(current))
            return
        plan = ((self.capability_data or {}).get('profiles') or {}).get(chosen) or {}
        if chosen in ('moe', 'qwen4', 'glm') and not plan:
            self.scale.set(SIZE_LEVELS.index(current)); self.refresh_capabilities()
            self.panel._notice('Chat model', 'Checking the installed model and current hardware. Try this position after the check finishes.', kind='warning')
            return
        if plan and not plan.get('can_apply', False):
            self.scale.set(SIZE_LEVELS.index(current))
            if chosen in ('moe', 'qwen4', 'glm') and plan.get('available') and plan.get('locked'):
                signature = self._choice_signature
                def allow():
                    if self.panel.busy or signature != self._choice_signature: return
                    self.session_unlocked = True
                    self._apply_size(chosen)
                self.panel._confirm('Allow slow model for this session?', str(plan.get('warning') or plan.get('reason')) + '\n\nFresh memory and backend checks still run before loading.', allow, yes_text='Allow and select')
                return
            self.panel._notice('Chat effort', str(plan.get('reason') or plan.get('warning') or
                'This profile is not available on the current hardware.') +
                ('\n\nOpen the effort details (\u2026) to unlock slower profiles for this session.'
                 if plan.get('locked') else ''), kind='warning')
            return
        self._apply_size(chosen)


    def refresh_capabilities(self):
        if self.panel.busy:
            return
        self._probe_serial += 1
        if getattr(self, '_probe_active', None) is not None:
            self._probe_pending = True
            return
        serial = self._probe_serial
        self._probe_active = serial
        self._probe_pending = False
        unlocked = self.session_unlocked
        def probe():
            try:
                result = self._module('effort_policy').capabilities(
                    self.panel.root, session_unlocked=unlocked, size_choices=True)
            except Exception as exc:
                result = {'error': str(exc), 'profiles': {}}
            self.panel.ev.put(('effort_capabilities', {'serial': serial, 'result': result}))
        threading.Thread(target=probe, name='PortalAIChatEffortProbe', daemon=True).start()

    def _change_tools(self, chosen):
        if self.panel.busy or chosen not in LEVELS:
            return False
        plan = ((self.capability_data or {}).get('profiles') or {}).get(chosen) or {}
        if plan.get('locked'):
            self.panel._notice('Tool effort', str(plan.get('warning') or 'This profile may be slow on this hardware.')
                + '\n\nUnlock slower profiles for this session first.', kind='warning')
            return False
        try:
            self._module('effort_policy').save_preferences(self.panel.root, tools=chosen)
        except Exception as exc:
            self.panel._notice('Tool effort', 'Could not save the tool preference: ' + str(exc), kind='error')
            return False
        self.tools_profile = chosen
        self._render()
        return True

    def receive_capabilities(self, value):
        if value.get('serial') == getattr(self, '_probe_active', None):
            self._probe_active = None
            if getattr(self, '_probe_pending', False):
                self._probe_pending = False
                self.refresh_capabilities()
                return
        if value.get('serial') != self._probe_serial:
            return
        self.capability_data = value.get('result') or {}
        self._render()
        if getattr(self, '_choice_notice_pending', False):
            self._choice_notice_pending = False
            plan = self._selected_plan()
            if plan.get('available') and plan.get('locked') and not self.session_unlocked:
                self._confirm_slow(plan)
            elif plan and not plan.get('available'):
                self._choice_notice('Model unavailable', str(plan.get('reason') or
                    'This loading mode cannot run the selected model on this computer.'), kind='warning')

    def _selected_plan(self):
        data = self.capability_data or {}
        return data.get('selected') or (data.get('profiles') or {}).get(
            getattr(self, 'size_profile', self.profile)) or {}

    def _choice_notice(self, title, text, *, kind='warning'):
        getattr(self, 'notice_choice', self.panel._notice)(title, text, kind=kind)

    def _confirm_slow(self, plan):
        signature = self._choice_signature
        def allow():
            if self.panel.busy or signature != self._choice_signature:
                return
            self.session_unlocked = True
            self._render()
            self.refresh_capabilities()
        getattr(self, 'confirm_choice', self.panel._confirm)(
            'Allow slow model for this session?',
            str(plan.get('warning') or plan.get('reason') or 'This model may be very slow.') +
            '\n\nAllowing this does not start a request. Your draft stays in the composer; '
            'press Send (or Startup) when ready. Fresh memory and backend checks still apply.',
            allow, yes_text='Allow for this session')

    def admit_request(self):
        """Tk-only gate: never consume a draft or start a worker before consent."""
        self.sync_saved_choice()
        plan = self._selected_plan()
        self._choice_notice_pending = False
        if not plan:
            self.refresh_capabilities()
            self._choice_notice('Checking model availability',
                'The model and hardware check is still running. Your draft is unchanged; try Send or Startup once the check finishes.')
            return False
        if not plan.get('available'):
            self._choice_notice('Model unavailable', str(plan.get('reason') or
                'The selected model cannot run with this loading mode on this computer.') +
                '\n\nChoose another model or loading mode. Your draft is unchanged.')
            return False
        if plan.get('locked') and not self.session_unlocked:
            self._confirm_slow(plan)
            return False
        return bool(plan.get('can_apply') or (plan.get('locked') and self.session_unlocked))

    def _render(self):
        size = getattr(self, 'size_profile', self.profile)
        plan = self._selected_plan()
        applied = self.active_plan if self.active_plan and self.active_plan.get('profile') == self.profile else {}
        automatic = getattr(self, '_automatic_model', None)
        chosen = model_label(applied.get('model') or (automatic[1] if automatic else None) or plan.get('model') or plan.get('selection'))
        # The checkbox already shows variant; keep the compact row readable.
        chosen = chosen.replace(' Abliterated', '').replace(' Standard', '')
        suffix = (' \u00b7 locked' if plan.get('locked') else
                  ' \u00b7 unavailable' if plan and not plan.get('available') else
                  ' \u00b7 ' + chosen if (plan or automatic) and size not in ('moe', 'qwen4', 'glm') else '')
        if automatic:
            suffix = ' · ' + chosen + ' · Auto' + (' · locked' if plan.get('locked') else '')
        from voice_policy import resolve
        capacity = (self.capability_data or {}).get('voice')
        if capacity:
            try:
                voice = resolve(self.panel.settings, self.profile, capacity)
                suffix += ' · TTS ' + ('Qwen' if voice['id']=='qwen' else 'Piper')
            except (ValueError, RuntimeError): suffix += ' · TTS unavailable'
        draft=getattr(self.panel,'_voice_preferences',None)
        if draft is not None: draft.refresh()
        self.label.configure(text=(SIZE_LABELS[size] if size in ('moe', 'qwen4', 'glm') else self.profile.title()) + suffix,
                             fg=self.panel.COL['gold'] if plan.get('locked') else self.panel.COL['cyan'])
        if hasattr(self, 'memory_status'):
            model = applied.get('model') or plan.get('model') or {}
            route = {'gpu': 'Full GPU', 'shared': 'Shared RAM', 'cpu': 'CPU/RAM', 'hybrid': 'GPU + RAM', 'expert-cache': 'Streamed'}.get(model.get('memory_route'))
            self.memory_status.configure(text=('Active: ' if applied else 'Next: ') + (route or ('Unavailable' if plan and not plan.get('available') else 'checking…')))
        self.widget._queue()
        self._queue_layout()
        if self._details is not None:
            try:
                if self._details.winfo_exists():
                    self._details.configure(text=self.details_text())
            except tk.TclError:
                self._details = None


    def details_text(self):
        lines = [
            'The '+str(len(SIZE_LEVELS))+' slider positions select '+', '.join(SIZE_LABELS[name] for name in SIZE_LEVELS)+'. '
            'The MoE and GLM choices use Deep reasoning budgets and select the installed edition variant. They are manual choices, not automatic recommendations. '
            'Uncensored independently chooses the matching abliterated variant; unchecked uses Standard. '
            'The model and variant synchronize with Settings. Automatic in Settings retains hardware fallback. '
            'After Startup, Auto shows the model that loaded; this does not save a different model choice.',
            'Model size controls much of the speed difference: 1.7B is lighter than 4B, and 4B is lighter than 27B. '
            'The slider also sets reasoning, generated-token allowance and model wait budgets. Tool calls use the separate Chat Preferences budget. '
            'Generated tokens include both thinking and the visible answer. A longer budget does not guarantee a better answer.',
            'Changes apply to the next chat request. Media and science effort settings are separate.',
            MODE_HELP + ' Model loading is visible beside the chat effort bar and in the main Settings tab. The last saved choice from either tab wins.',
            'Automatic image vision in Settings temporarily uses 2B with Fast or 4B with Balanced '
            '(2B fallback if needed), matching Uncensored. The saved text choice is unchanged. '
            'Images remaining in the active conversation context continue to require vision.',
            'The hardware preview is checked again after reclaiming owned model memory, before loading another model.',
            'Media/science effort: ' + self.tools_profile.title() + '. Omitted defaults currently change for SD1.5 images, short video generation, SFX generation and transcription. '
            'Other media tools retain their hardware-scaled defaults. '
            'Explicit sizes, duration, steps and scientific precision are retained. Science effort guides planning and verification.',
        ]
        data = self.capability_data or {}
        if data.get('error'):
            lines.append('Hardware check: ' + data['error'])
        for name in SIZE_LEVELS:
            plan = (data.get('profiles') or {}).get(name)
            if not plan:
                continue
            state = ('locked' if plan.get('locked') else 'available' if plan.get('can_apply') else 'unavailable')
            model = model_label(plan.get('model') or plan.get('selection'))
            thinking = plan.get('thinking')
            reasoning = 'model default' if thinking is None else 'on' if thinking else 'off'
            if thinking and (plan.get('chat_template_kwargs') or {}).get('reasoning_effort'):
                reasoning += ' (' + plan['chat_template_kwargs']['reasoning_effort'] + ')'
            lines.append(f"{SIZE_LABELS[name]}: {model}; reasoning {reasoning}; "
                         f"up to {plan.get('max_tokens', '?')} output tokens; {state}. "
                         + str(plan.get('reason') or plan.get('warning') or ''))
            if plan.get('model'):
                lines.append(self._module('native_streaming').describe(plan['model']))
        voice = data.get('voice') or {}
        for row in (voice.get('models') or {}).values():
            lines.append(row['label'] + ': ' + ('available' if row['available'] else row['reason'])
                         + f"; {row['ram_required_bytes']/1024**3:g} GiB RAM and {row['vram_required_bytes']/1024**3:g} GiB VRAM admission. Sequential chat/voice handoff preserves memory reserves.")
        if voice.get('stt'):
            lines.append('Transcription: Whisper Base on CPU; 3 GiB available RAM including reserve. Fresh admission can release owned chat memory.')
        if self.active_plan:
            lines.append('Last applied: ' + str(self.active_plan.get('profile', self.profile)).title()
                         + ' \u00b7 ' + model_label(self.active_plan.get('model')))
        return '\n\n'.join(lines)


    def open_details(self):
        # Both entry points use the same staged controls and Save/Cancel contract.
        self.panel.open_settings()
        self.panel._preferences_tabs.select('effort')

    def preferences_controls(self, parent, skin):
        policy = self._module('runtime_policy').load_effective_policy(self.panel.root)
        draft = {'chat': tk.StringVar(parent, value=self.profile),
                 'tools': tk.StringVar(parent, value=self.tools_profile),
                 'memory_mode': tk.StringVar(parent, value=policy.get('memory_mode', 'auto')),
                 'unlock': tk.BooleanVar(parent, value=self.session_unlocked)}
        for key, title in (('chat', 'Chat effort'), ('tools', 'Media / science effort')):
            skin.row(parent, title, lambda row, key=key: skin.combo(row, draft[key], list(LEVELS)))
        from model_loading_ui import memory_selector
        skin.row(parent, 'Model loading', lambda row: memory_selector(skin, row, draft['memory_mode']))
        from streaming_acceleration_ui import open_settings as acceleration_settings
        skin.button(parent,'Streaming acceleration (experimental)',lambda:acceleration_settings(parent,self.panel.root)).pack(anchor='w',pady=4)
        skin.label(parent, MODE_HELP + ' This choice also updates main Settings.', muted=True).pack(fill='x', pady=5)
        skin.check(parent, 'Unlock slower profiles for this session', draft['unlock'])
        skin.label(parent, 'Save applies chat size and synchronizes Settings; the Uncensored checkbox selects the variant. Changes take effect on the next request. Unlock never bypasses RAM, VRAM, backend or storage admission. Stop still cancels continuation.', muted=True).pack(fill='x', pady=5)
        self._details = skin.label(parent, self.details_text(), muted=True)
        self._details.pack(fill='x', pady=5)
        skin.button(parent, 'Refresh hardware check', self.refresh_capabilities).pack(anchor='w', pady=4)
        return draft


    def save_preferences_draft(self, draft):
        chat, tools, unlock = draft['chat'].get(), draft['tools'].get(), bool(draft['unlock'].get())
        memory = draft.get('memory_mode')
        mode = memory.get() if memory is not None else None
        changed_memory = mode is not None and mode != self._module('runtime_policy').load_effective_policy(self.panel.root).get('memory_mode', 'auto')
        if (chat, tools, unlock) == (self.profile, self.tools_profile, self.session_unlocked) and not changed_memory: return
        if self.panel.busy: raise ValueError('Wait for the current response before changing effort.')
        if chat not in LEVELS or tools not in LEVELS: raise ValueError('Unknown effort choice')
        if mode is not None and mode not in MODES: raise ValueError('Unknown memory placement')
        for name, current in ((chat, self.profile), (tools, self.tools_profile)):
            if name == current: continue
            plan = ((self.capability_data or {}).get('profiles') or {}).get(name) or {}
            if plan.get('locked') and not unlock:
                raise ValueError('Unlock slower profiles for this session before selecting '+name+'.')
            if name == chat and plan and not plan.get('can_apply') and not plan.get('locked'):
                raise ValueError(plan.get('reason') or 'This effort is unavailable on this hardware.')
        if chat != self.profile: self._save_model_choice(level=chat)
        if changed_memory:
            from account_permissions import require_user
            require_user(self.panel.root, getattr(self.panel.app, '_portalai_account_session', None))
            self._module('model_preferences').save(self.panel.root, {'memory_mode': mode})
            self.sync_saved_choice(refresh=False)
            if self.on_choice_saved: self.on_choice_saved()
        self._module('effort_policy').save_preferences(self.panel.root, tools=tools)
        self.profile, self.tools_profile, self.session_unlocked = chat, tools, unlock
        self.active_options = {}
        self.scale.set(SIZE_LEVELS.index(getattr(self, 'size_profile', chat))); self._render(); self.refresh_capabilities()


    def prepare_request(self, cancel_event):
        """Worker-only entry: snapshot the request before any inference or tool."""
        profile = self.profile
        unlocked = self.session_unlocked
        tools = self.tools_profile
        self.active_options = {}
        self.active_plan = None
        if cancel_event.is_set():
            return False
        vision = requires_vision(getattr(self.panel, 'session', None))
        result = self._module('chat_model_switch').prepare_request(
            self.panel.root, profile, unlock_slow=unlocked, cancel_event=cancel_event,
            messages=(getattr(self.panel, 'session', None) or {}).get('messages', []),
            requested_at=time.time(), require_vision=vision,
            on_status=lambda message: self.panel.ev.put(('connection_status', str(message))))
        if cancel_event.is_set():
            return False
        self.active_plan = result
        self.active_options = completion_options(result)
        self.active_tools_profile = tools
        self.panel.tool_runtime.set_request_effort(tools, unlocked)
        self.panel._model_context_limit = None
        self.panel._model_context_checked = 0.0
        self.panel.ev.put(('effort_applied', result))
        return True

    def finish_request(self, cancel_event):
        result = self.active_plan
        if not (result or {}).get('coding_route'):
            return
        self.panel._check_login()
        restored = self._module('chat_model_switch').finish_request(
            self.panel.root, result, cancel_event=cancel_event,
            on_status=lambda message: self.panel.ev.put(('connection_status', str(message))))
        if restored is not None:
            self.active_plan = restored
            self.active_options = completion_options(restored)
            self.panel._model_context_limit = None
            self.panel._model_context_checked = 0.0
            self.panel.ev.put(('effort_applied', restored))

    def set_busy(self, busy):
        self.scale.configure(state='disabled' if busy else 'normal')
        self.variant_check.configure(state='disabled' if busy else 'normal')
        self.memory_combo.configure(state='disabled' if busy else 'readonly')
        if not busy:
            self.sync_saved_choice()
            self._render()


    def apply_palette(self):
        colors = self.panel.COL
        self.scale.apply_palette(colors)
        self.memory_skin.apply_palette(colors)
        self.variant_check.configure(bg=colors['panel'], fg=colors['text'],
            activebackground=colors['panel'], activeforeground=colors['text'], selectcolor=colors['panel2'])




    def _apply_size(self, chosen):
        try:
            self._save_model_choice(level=chosen)
        except Exception as exc:
            self.scale.set(SIZE_LEVELS.index(getattr(self, 'size_profile', self.profile)))
            self.panel._notice('Chat effort', 'Could not save the chat preference: ' + str(exc), kind='error')
            return
        level = effort_for_size(chosen)
        self._sync_linked_voice(level)
        self.profile = level
        self.size_profile = chosen
        self.scale.set(SIZE_LEVELS.index(chosen))
        self.active_options = {}
        self._render()
        self.refresh_capabilities()


    def _memory_changed(self, _event=None):
        previous = self._saved_memory_mode
        if self.panel.busy:
            self.memory_mode.set(previous); return
        try:
            from account_permissions import require_user
            require_user(self.panel.root, getattr(self.panel.app, '_portalai_account_session', None))
            self._module('model_preferences').save(self.panel.root, {'memory_mode': self.memory_mode.get()})
            self.sync_saved_choice(prompt_slow=True)
            if self.on_choice_saved: self.on_choice_saved()
        except Exception as exc:
            self.memory_mode.set(previous)
            self.panel._notice('Model loading', 'Could not save loading choice: ' + str(exc), kind='error')

