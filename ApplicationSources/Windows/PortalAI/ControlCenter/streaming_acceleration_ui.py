"""One immediate-save acceleration editor shared by Settings and Chat."""
import tkinter as tk
from tkinter import ttk,messagebox

def open_settings(parent,root):
    import streaming_acceleration as policy
    window=tk.Toplevel(parent);window.title('PortalAI streaming acceleration');window.geometry('690x510')
    body=ttk.Frame(window,padding=18);body.pack(fill='both',expand=True)
    ttk.Label(body,text='Independent streaming v2 Â· Experimental',font=('Segoe UI',13,'bold')).pack(anchor='w')
    ttk.Label(body,wraplength=650,text='Installed alongside the previous engine. Limited Windows checks passed; broad hardware acceptance and speed gains remain unverified. Changes save immediately and apply on the next model launch. Disabling restores the previous engine; model files stay unchanged.').pack(fill='x',pady=(8,10))
    values=policy.load(root);variables={};busy=[False]
    def change(key):
        if busy[0]:return
        try:
            value=variables[key].get()
            if key=='enabled' and value:
                import sys
                from pathlib import Path
                tools=str(Path(root)/'Tools')
                if tools not in sys.path:sys.path.insert(0,tools)
                from manage_streaming_update import status
                if not status(root)['installed']:raise RuntimeError('Streaming v2 is not installed. Select it in the installer or run Tools/manage_streaming_update.py --install.')
            if key in ('prefetch','ram_cache_mib'):value=int(value)
            if key=='cpu_share':value=float(value)
            policy.save(root,{key:value})
            note.set('Saved. Existing inference is unchanged; the next request checks memory again.')
        except (OSError,ValueError,RuntimeError) as exc:
            busy[0]=True;variables[key].set(policy.load(root)[key]);busy[0]=False
            messagebox.showerror('Streaming acceleration',str(exc),parent=window)
    for key,label in (
        ('enabled','Enable streaming v2 (experimental)'),
        ('adaptive_cache','Adaptive GPU allocation and managed RAM expert cache'),
        ('async_transfers','Asynchronous transfers and bounded read-ahead'),
        ('separate_prefill','Use a separate, memory-budgeted prompt-processing strategy'),
        ('mtp','Use GLM MTP with target verification when memory permits')):
        variable=tk.BooleanVar(window,value=values[key]);variables[key]=variable
        ttk.Checkbutton(body,text=label,variable=variable,command=lambda k=key:change(k)).pack(anchor='w',pady=3)
    for key,label,choices in (
        ('cpu_share','CPU share of uncached experts',('0','0.125','0.25','0.5','1')),
        ('prefetch','Maximum read-ahead experts',('0','1','2','4','8')),
        ('ram_cache_mib','RAM cache cap in MiB (0 = automatic)',('0','512','1024','2048','4096','8192','16384','32768','65536'))):
        row=ttk.Frame(body);row.pack(fill='x',pady=4)
        ttk.Label(row,text=label).pack(side='left')
        variable=tk.StringVar(window,value=str(values[key]));variables[key]=variable
        combo=ttk.Combobox(row,textvariable=variable,values=choices,state='readonly',width=14);combo.pack(side='right')
        combo.bind('<<ComboboxSelected>>',lambda _e,k=key:change(k))
    note=tk.StringVar(window,value='All memory limits remain enforced. CPU sharing and MTP can be slower on some hardware.')
    ttk.Label(body,textvariable=note,wraplength=650).pack(fill='x',pady=10)
    ttk.Button(body,text='Use previous engine',command=lambda:(variables['enabled'].set(False),change('enabled'))).pack(side='left',anchor='s')
    def remove_extension():
        if not messagebox.askyesno('Uninstall streaming v2','Remove only the v2 runtime? Model files, settings and the previous engine will remain.',parent=window):return
        try:
            import sys
            from pathlib import Path
            tools=str(Path(root)/'Tools')
            if tools not in sys.path:sys.path.insert(0,tools)
            from manage_streaming_update import uninstall
            uninstall(root);variables['enabled'].set(False)
            note.set('Streaming v2 uninstalled. The previous engine remains available.')
        except (OSError,ValueError,RuntimeError) as exc:messagebox.showerror('Uninstall streaming v2',str(exc),parent=window)
    ttk.Button(body,text='Uninstall v2',command=remove_extension).pack(side='left',anchor='s',padx=10)
    ttk.Button(body,text='Close',command=window.destroy).pack(side='right',anchor='s')
    def refresh():
        if not window.winfo_exists():return
        try:
            latest=policy.load(root);busy[0]=True
            for key,var in variables.items():
                desired=latest[key] if isinstance(var,tk.BooleanVar) else str(latest[key])
                if var.get()!=desired:var.set(desired)
            busy[0]=False
        except (OSError,ValueError,tk.TclError):busy[0]=False
        window.after(750,refresh)
    window.after(750,refresh)
    return window
