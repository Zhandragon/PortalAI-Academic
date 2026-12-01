import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'Agent'))
import runtime_policy as runtime
import metal_hardware

class MetalMemory(unittest.TestCase):
    def choose(self,shared,available=32*1024**3):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);exe=root/'llama-server';exe.write_bytes(b'fixture')
            hw={'system':'Darwin','machine':'x86_64','ram_total_bytes':64*1024**3,'ram_available_bytes':available,'gpus':[]}
            with patch.object(runtime,'runtime_candidates',return_value={'metal':exe}),patch.object(runtime,'runtime_installation_issues',return_value=[]),patch.object(runtime,'run_probe',return_value='  MTL0: Test Metal device (1024 MiB, 512 MiB free)'),patch.object(metal_hardware,'unified_devices',return_value={'Test Metal device':shared}):
                return runtime.choose_backend(root,hw,'metal')

    def test_metal_driver_heap_is_not_replaced_with_system_ram(self):
        selected=self.choose(False)
        self.assertEqual(selected['device'],'MTL0')
        self.assertEqual(selected['gpu']['free_bytes'],512*1024**2)
        self.assertFalse(selected['gpu']['shared_memory'])

    def test_unified_gpu_is_also_limited_by_available_system_ram(self):
        selected=self.choose(True,256*1024**2)
        self.assertEqual(selected['gpu']['free_bytes'],256*1024**2)
        self.assertTrue(selected['gpu']['shared_memory'])

if __name__=='__main__':unittest.main()
