"""Bound file-backed Windows residency for the owned optional v2 process.

This limits resident pages, not address space or model size. Other platforms
retain their native paging behavior and the existing RAM/VRAM admission rules.
"""
import ctypes
import os
from pathlib import Path

GIB=1024**3

def working_set_budget(available):
    # Four GiB for the desktop/other applications, plus three GiB for driver and
    # non-working-set allocations. Do not duplicate the model in a RAM reserve.
    amount=int(available)-7*GIB
    if amount<256*1024**2:
        raise RuntimeError('Not enough available RAM to start streaming v2 with desktop headroom')
    return amount

def apply_owned_budget(process,root):
    if os.name!='nt':return None
    expected=(Path(root)/'Runtime/NativeStreamingV2/Windows-x64/llama-server.exe').resolve()
    # Most callers also launch unrelated workers. Only inspect a potential v2
    # launch, then confirm its actual executable using its original OS handle.
    args=getattr(process,'args',None)
    if isinstance(args,(list,tuple)):
        if not args or Path(args[0]).resolve()!=expected:return None
    elif not isinstance(args,str) or str(expected).casefold() not in args.casefold():return None
    try:
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        query=kernel.QueryFullProcessImageNameW
        query.argtypes=[ctypes.c_void_p,ctypes.c_ulong,ctypes.c_wchar_p,ctypes.POINTER(ctypes.c_ulong)]
        query.restype=ctypes.c_int
        length=ctypes.c_ulong(32768);name=ctypes.create_unicode_buffer(length.value)
        if not query(int(process._handle),0,name,ctypes.byref(length)):raise ctypes.WinError(ctypes.get_last_error())
        if Path(name.value).resolve()!=expected:return None
        from runtime_policy import _windows_memory_status
        budget=working_set_budget(_windows_memory_status().available)
        apply=kernel.SetProcessWorkingSetSizeEx
        apply.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_size_t,ctypes.c_ulong]
        apply.restype=ctypes.c_int
        # HARDWS_MAX_ENABLE | HARDWS_MIN_DISABLE: pageable model reads may be
        # evicted without reserving a minimum or preventing ordinary paging.
        if not apply(int(process._handle),1024**2,budget,6):raise ctypes.WinError(ctypes.get_last_error())
        return budget
    except Exception as exc:
        # Never leave an unbounded worker behind, retry a live PID, or touch
        # another application's process. Popen owns this exact process handle.
        if process.poll() is None:process.terminate()
        try:process.wait(timeout=10)
        except Exception:pass
        raise RuntimeError('Could not enforce the streaming RAM residency budget: '+str(exc)) from exc
