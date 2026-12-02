import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'Agent'))
from native_streaming import placement, weight_bytes, io_lower_bound

GIB = 1024**3


class NativeMemoryTests(unittest.TestCase):
    def plan(self, weights, ram, vram=0, shared=False, mode='auto'):
        gpu = {'free_bytes': vram*GIB, 'shared_memory': shared} if vram else None
        return placement(int(weights*GIB), 64, 2*GIB, 0,
                         {'ram_available_bytes': ram*GIB}, {'gpu': gpu}, mode=mode)

    def test_full_gpu_uses_vram_and_preserves_host_reserve(self):
        p = self.plan(16, 8, 24)
        self.assertTrue(p['allowed'])
        self.assertEqual(p['memory_route'], 'gpu')
        self.assertEqual(p['gpu_layers'], 65)
        self.assertLessEqual(p['estimated_ram_bytes'], 6*GIB)

    def test_cpu_4b_is_reasonable_when_it_fits_ram(self):
        p = self.plan(2.33, 12)
        self.assertEqual(p['memory_route'], 'cpu')
        self.assertFalse(p['slow_memory_route'])

    def test_fully_loaded_cpu_uses_ram_but_large_model_still_refused(self):
        self.assertTrue(self.plan(2.33,12,mode='resident')['allowed'])
        self.assertFalse(self.plan(95,30,mode='resident')['allowed'])

    def test_fully_loaded_shared_memory_uses_one_ram_budget(self):
        p=self.plan(16,28,8,shared=True,mode='resident')
        self.assertTrue(p['allowed']);self.assertEqual(p['memory_route'],'shared')
        self.assertFalse(self.plan(16,16,8,shared=True,mode='resident')['allowed'])

    def test_stream_mode_needs_expert_adapter(self):
        p=self.plan(2.33,12,24,mode='stream')
        self.assertFalse(p['allowed']);self.assertIn('supported MoE',p['reason'])

    def test_radeon_890m_cannot_count_shared_memory_twice(self):
        p = self.plan(17.7, 16, 16, shared=True)
        self.assertFalse(p['allowed'])
        p = self.plan(17.7, 28, 16, shared=True)
        self.assertTrue(p['allowed'])
        self.assertTrue(p['slow_memory_route'])
        self.assertGreaterEqual(p['estimated_ram_bytes'], int(17.7*GIB)+2*GIB)

    def test_4090_does_not_make_glm_fit_32gb_ram(self):
        p = self.plan(95, 30, 24)
        self.assertFalse(p['allowed'])
        self.assertGreater(p['spill_bytes'], 40*GIB)

    def test_explicit_gpu_mode_refuses_partial_residency(self):
        self.assertFalse(self.plan(16, 28, 8, mode='resident')['allowed'])
        self.assertTrue(self.plan(16, 28, 8, mode='offload')['allowed'])

    def test_fresh_free_memory_changes_plan(self):
        a = self.plan(16, 28, 24)
        b = self.plan(16, 28, 8)
        self.assertGreater(a['gpu_layers'], b['gpu_layers'])
        self.assertGreater(b['estimated_ram_bytes'], a['estimated_ram_bytes'])

    def test_apple_unified_ram_not_additive(self):
        self.assertFalse(self.plan(16, 16, 16, shared=True)['allowed'])

    def test_complete_shards_are_all_budgeted(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'large-00001-of-00003.gguf'
            for i, size in enumerate((10, 100, 200), 1):
                p.with_name(f'large-{i:05d}-of-00003.gguf').write_bytes(b'x'*size)
            self.assertEqual(weight_bytes(p), 310)
            p.with_name('large-00002-of-00003.gguf').unlink()
            with self.assertRaisesRegex(RuntimeError, 'Incomplete GGUF'):
                weight_bytes(p)

    def test_nonfirst_shard_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, 'first shard'):
            weight_bytes(Path('large-00002-of-00003.gguf'))

    def test_disk_bound_is_explicitly_not_a_benchmark(self):
        result = io_lower_bound(4*GIB, 200*1024**2, 512)
        self.assertAlmostEqual(result['output_seconds_at_least'], 10485.76)
        self.assertTrue(result['not_a_benchmark'])

    def test_invalid_modes_and_bandwidth_are_rejected(self):
        with self.assertRaises(ValueError): self.plan(2, 12, mode='magic')
        for rate in (0, -1, float('nan'), float('inf')):
            with self.assertRaises(ValueError): io_lower_bound(1024, rate)


if __name__ == '__main__':
    unittest.main()
