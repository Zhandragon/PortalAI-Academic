from pathlib import Path
import sys
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'Agent'))
import streaming_engine as engine
G=1024**3

class StreamingAdmission(unittest.TestCase):
    def plan(self,ram=28,vram=8,shared=False,mode='auto',weights=16,dense=2,required=False):
        model={'layers':40,'path':'model.gguf','requires_streaming_runtime':required}
        hw={'system':'Windows','machine':'AMD64','ram_available_bytes':ram*G}
        backend={'backend':'cuda','gpu':{'free_bytes':vram*G,'shared_memory':shared}}
        meta={'architecture':'test','expert_bytes':(weights-dense)*G,'non_expert_bytes':dense*G,
              'largest_expert_tensor_bytes':G//2,'metadata':{'test.expert_count':256,'test.expert_used_count':8}}
        with patch.object(engine,'runtime',return_value=(ROOT/'engine',{'architectures':['test']})),patch.object(engine,'metadata',return_value=meta):
            return engine.placement(ROOT,model,weights*G,2*G,hw,backend,mode)

    def test_partial_expert_route_is_explicit_and_bounded(self):
        p=self.plan()
        self.assertTrue(p['allowed']);self.assertTrue(p['slow_memory_route'])
        self.assertEqual(p['memory_route'],'expert-cache')
        self.assertLessEqual(p['estimated_gpu_bytes'],6*G)
        self.assertLessEqual(p['estimated_ram_bytes'],24*G)

    def test_resident_mode_cannot_be_silently_streamed(self):
        self.assertFalse(self.plan(mode='resident')['allowed'])

    def test_ordinary_full_residency_does_not_allocate_extra_cache(self):
        p=self.plan(vram=24)
        self.assertEqual(p['streaming_cache_mib'],0)
        self.assertEqual(p['memory_route'],'gpu')

    def test_forced_stream_uses_bounded_cache_even_when_full_model_fits(self):
        p=self.plan(vram=24,mode='stream')
        self.assertTrue(p['allowed']);self.assertEqual(p['memory_route'],'expert-cache')
        self.assertGreater(p['streaming_cache_mib'],0)
        self.assertLess(p['streaming_cache_mib']*1024**2,14*G)
        self.assertEqual(p['memory_mode'],'stream')

    def test_v2_forced_cache_uses_admitted_vram_instead_of_half_weights(self):
        model={'layers':40,'path':'model.gguf'}
        meta={'architecture':'test','expert_bytes':14*G,'non_expert_bytes':2*G,'largest_expert_tensor_bytes':G//2,'metadata':{'test.expert_count':256,'test.expert_used_count':8}}
        hw={'system':'Windows','machine':'AMD64','ram_available_bytes':28*G}
        backend={'backend':'cuda','gpu':{'free_bytes':24*G,'shared_memory':False}}
        with patch.object(engine,'runtime',return_value=(ROOT/'v2',{'architectures':['test'],'generation':2})),patch.object(engine,'metadata',return_value=meta):
            plan=engine.placement(ROOT,model,16*G,2*G,hw,backend,'stream')
        self.assertEqual(plan['streaming_cache_mib']*1024**2,14*G)
        self.assertLessEqual(plan['estimated_gpu_bytes'],22*G)
    def test_forced_stream_never_silently_falls_back_when_cache_cannot_fit(self):
        self.assertTrue(self.plan(vram=4,mode='offload')['allowed'])
        self.assertFalse(self.plan(vram=4,mode='stream')['allowed'])

    def test_forced_stream_does_not_silently_use_cpu_ram(self):
        with patch.object(engine,'runtime',return_value=(ROOT/'engine',{'architectures':['test']})):
            p=engine.placement(ROOT,{'layers':40},4*G,2*G,{'ram_available_bytes':28*G},
                               {'backend':'cpu','gpu':None},'stream')
        self.assertFalse(p['allowed']);self.assertIn('CPU-only',p['reason'])

    def test_shared_memory_and_reserved_ram_are_counted(self):
        a=self.plan(shared=False);b=self.plan(shared=True)
        self.assertGreater(b['estimated_ram_bytes'],a['estimated_ram_bytes'])
        self.assertFalse(self.plan(ram=8,shared=True)['allowed'])

    def test_fitting_unified_memory_avoids_duplicate_expert_cache(self):
        p=self.plan(ram=28,vram=24,shared=True)
        self.assertEqual(p['streaming_cache_mib'],0)
        self.assertEqual(p['memory_route'],'shared')

    def test_shared_cache_is_reduced_to_the_real_system_ram_budget(self):
        p=self.plan(weights=95,dense=6,vram=32,ram=28,shared=True)
        self.assertTrue(p['allowed']);self.assertEqual(p['memory_route'],'expert-cache')
        self.assertLessEqual(p['estimated_ram_bytes'],24*G)
        self.assertLessEqual(p['estimated_gpu_bytes'],30*G)

    def test_supported_cpu_route_uses_matching_new_engine(self):
        with patch.object(engine,'runtime',return_value=(ROOT/'new-engine',{'architectures':['qwen35moe']})):
            p=engine.placement(ROOT,{'layers':40},16*G,2*G,
                {'ram_available_bytes':28*G},{'backend':'cpu','gpu':None},'auto')
        self.assertTrue(p['allowed']);self.assertEqual(p['streaming_cache_mib'],0)
        self.assertTrue(p['streaming_executable'].endswith('new-engine'))

    def test_large_disk_backed_choice_carries_explicit_warning(self):
        p=self.plan(weights=95,dense=10,vram=24)
        self.assertTrue(p['allowed']);self.assertTrue(p['disk_streaming'])
        self.assertGreater(p['expert_spill_bytes'],40*G)
        self.assertIn('seconds or longer',p['memory_warning'])
        self.assertEqual(p['streaming_microbatch'],1)
        command=engine.command_options(['old','-m','original.gguf'],p)
        self.assertEqual(command[command.index('-ub')+1],'1')
        self.assertEqual(command[command.index('-b')+1],'4')


    def test_ram_backed_cache_preserves_batched_prefill(self):
        p=self.plan()
        self.assertFalse(p['disk_streaming'])
        self.assertEqual(p['streaming_microbatch'],32)

    def test_missing_runtime_does_not_load_experimental_model_in_old_engine(self):
        with patch.object(engine,'runtime',side_effect=RuntimeError('missing')):
            p=engine.placement(ROOT,{'layers':40,'requires_streaming_runtime':True},95*G,4*G,
                {'ram_available_bytes':28*G},{'backend':'cpu','gpu':None},'auto')
        self.assertFalse(p['allowed']);self.assertIn('matching validated runtime',p['reason'])

    def test_cache_command_keeps_original_weight_file_and_exact_math(self):
        result=engine.command_options(['old','-m','original.gguf','--device','CUDA0'],
            {'streaming_executable':'new','streaming_cache_mib':1024})
        self.assertEqual(result[:3],['new','-m','original.gguf'])
        self.assertIn('--cpu-moe',result);self.assertIn('--moe-cache-mib',result)
        self.assertEqual(result[result.index('--moe-cache-cpu-share')+1],'0')

    def test_invalid_metadata_becomes_an_explained_rejection(self):
        with patch.object(engine,'runtime',return_value=(ROOT/'engine',{'architectures':['test']})),patch.object(engine,'metadata',side_effect=ValueError('invalid split identity')):
            result=engine.placement(ROOT,{'layers':40,'path':'model.gguf'},95*G,4*G,{'ram_available_bytes':28*G},{'backend':'cuda','gpu':{'free_bytes':24*G}},'auto')
        self.assertFalse(result['allowed'])
        self.assertIn('invalid split identity',result['reason'])

if __name__=='__main__':unittest.main()
