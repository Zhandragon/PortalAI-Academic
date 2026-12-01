import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'Agent'))
from vulkan_hardware import shared_memory

class PhysicalMemory(unittest.TestCase):
    def test_dedicated_radeon_has_separate_vram(self):
        self.assertFalse(shared_memory('AMD Radeon RX 7900 XTX',{'AMD Radeon RX 7900 XTX':2}))

    def test_integrated_radeon_shares_system_memory(self):
        self.assertTrue(shared_memory('AMD Radeon 890M',{'AMD Radeon 890M':1}))

    def test_unknown_is_conservative_and_verified_nvidia_is_separate(self):
        self.assertTrue(shared_memory('Unknown',{}))
        self.assertFalse(shared_memory('NVIDIA',{},True))

if __name__=='__main__':unittest.main()
