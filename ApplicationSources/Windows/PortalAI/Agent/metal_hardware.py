"""Query Metal's public unified-memory property without host Python packages."""
import ctypes as c
import sys

def unified_devices():
    if sys.platform!='darwin':return {}
    try:
        metal=c.CDLL('/System/Library/Frameworks/Metal.framework/Metal')
        objc=c.CDLL('/usr/lib/libobjc.A.dylib')
        objc.sel_registerName.argtypes=[c.c_char_p];objc.sel_registerName.restype=c.c_void_p
        address=c.cast(objc.objc_msgSend,c.c_void_p).value
        def send(result,arguments):return c.CFUNCTYPE(result,c.c_void_p,c.c_void_p,*arguments)(address)
        pointer=send(c.c_void_p,[]);integer=send(c.c_ulong,[])
        item=send(c.c_void_p,[c.c_ulong]);boolean=send(c.c_bool,[])
        string=send(c.c_char_p,[]);release=send(None,[])
        def selector(name):return objc.sel_registerName(name.encode('ascii'))
        metal.MTLCopyAllDevices.restype=c.c_void_p
        devices=metal.MTLCopyAllDevices()
        if not devices:return {}
        try:
            count=integer(devices,selector('count'))
            if count>32:return {}
            result={}
            for index in range(count):
                device=item(devices,selector('objectAtIndex:'),index)
                name=string(pointer(device,selector('name')),selector('UTF8String'))
                result[name.decode('utf-8')]=bool(boolean(device,selector('hasUnifiedMemory')))
            return result
        finally:release(devices,selector('release'))
    except (OSError,AttributeError,ValueError):return {}
