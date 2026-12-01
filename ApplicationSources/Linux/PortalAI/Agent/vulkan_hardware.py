"""Read Vulkan's physical device type; do not infer dedicated RAM from a brand."""
import ctypes as c
import os
from pathlib import Path
import sys

def device_types():
    if sys.platform=='darwin':return {}
    try:
        library=(str(Path(os.environ['SystemRoot'])/'System32/vulkan-1.dll') if os.name=='nt' else 'libvulkan.so.1')
        vk=c.CDLL(library)
        class Application(c.Structure):
            _fields_=[('type',c.c_uint32),('next',c.c_void_p),('name',c.c_char_p),('version',c.c_uint32),
                ('engine',c.c_char_p),('engine_version',c.c_uint32),('api_version',c.c_uint32)]
        class Instance(c.Structure):
            _fields_=[('type',c.c_uint32),('next',c.c_void_p),('flags',c.c_uint32),('app',c.POINTER(Application)),
                ('layer_count',c.c_uint32),('layers',c.c_void_p),('extension_count',c.c_uint32),('extensions',c.c_void_p)]
        vk.vkCreateInstance.argtypes=[c.POINTER(Instance),c.c_void_p,c.POINTER(c.c_void_p)]
        vk.vkCreateInstance.restype=c.c_int32
        vk.vkDestroyInstance.argtypes=[c.c_void_p,c.c_void_p]
        vk.vkEnumeratePhysicalDevices.argtypes=[c.c_void_p,c.POINTER(c.c_uint32),c.POINTER(c.c_void_p)]
        vk.vkEnumeratePhysicalDevices.restype=c.c_int32
        vk.vkGetPhysicalDeviceProperties.argtypes=[c.c_void_p,c.c_void_p]
        app=Application(0,None,b'PortalAI',1,b'PortalAI',1,1<<22)
        info=Instance(1,None,0,c.pointer(app),0,None,0,None);handle=c.c_void_p()
        if vk.vkCreateInstance(c.byref(info),None,c.byref(handle))!=0:return {}
        try:
            count=c.c_uint32()
            if vk.vkEnumeratePhysicalDevices(handle,c.byref(count),None)!=0 or not 1<=count.value<=32:return {}
            devices=(c.c_void_p*count.value)()
            if vk.vkEnumeratePhysicalDevices(handle,c.byref(count),devices)!=0:return {}
            result={}
            for device in devices[:count.value]:
                # Vulkan 1.0 properties have a stable prefix followed by limits.
                # Reserve an aligned buffer larger than the complete structure.
                properties=(c.c_uint64*512)();vk.vkGetPhysicalDeviceProperties(device,properties)
                raw=bytes(properties)
                kind=int.from_bytes(raw[16:20],'little')
                name=raw[20:276].split(b'\0',1)[0].decode('utf-8','replace').strip()
                result[name]=kind
            return result
        finally:vk.vkDestroyInstance(handle,None)
    except (OSError,ValueError,KeyError,AttributeError):return {}

def shared_memory(name,types,known_dedicated=False):
    # VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU == 2; integrated == 1.
    if name.strip() in types:return types[name.strip()]!=2
    return not known_dedicated
