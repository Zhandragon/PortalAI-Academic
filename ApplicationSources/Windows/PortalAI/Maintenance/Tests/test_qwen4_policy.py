import copy,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'Agent'))
import qwen4_policy as policy
import streaming_engine as engine
from chat_selection import choice_changes,size_for_model,tier_for_model,SIZE_LEVELS
GIB=1024**3


class Qwen4Policy(unittest.TestCase):
    def hardware(self,ram=32,name='NVIDIA GeForce RTX 3090',free_ram=24,free_gpu=24,shared=False,backend='cuda'):
        hw=dict(system='Windows',machine='AMD64',ram_total_bytes=ram*GIB,ram_available_bytes=free_ram*GIB)
        gpu=dict(name=name,total_bytes=24*GIB,free_bytes=free_gpu*GIB,shared_memory=shared)
        return hw,dict(backend=backend,gpu=gpu,device='CUDA0')
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        (self.root/'Agent').mkdir();(self.root/'projector.gguf').write_bytes(b'gguf')
        self.model=dict(id=policy.MODEL_IDS[0],architecture='qwen4exp',path='model.gguf',projector='projector.gguf',projector_bytes=4,layers=40,requires_streaming_runtime=True)
        self.details=dict(architecture='qwen4exp',file_bytes=32*GIB,expert_bytes=18*GIB,non_expert_bytes=14*GIB,lazy_ple_bytes=11*GIB,
            largest_expert_layer_bytes=GIB//2,largest_expert_tensor_bytes=GIB//4,metadata={'qwen4exp.expert_count':256,'qwen4exp.expert_used_count':8},mtp_present=False)
        self.record=dict(generation=2,architectures=['qwen4exp'])
    def plan(self,mode='auto',**hardware):
        hw,backend=self.hardware(**hardware)
        with patch.object(engine,'metadata',return_value=self.details),patch.object(engine,'runtime',return_value=(Path('native.exe'),self.record)):
            return engine.placement(self.root,self.model,32*GIB,2*GIB,hw,backend,mode)
    def test_3090_32_and_4090_64_have_distinct_context_recommendations(self):
        a=policy.recommend(*self.hardware());b=policy.recommend(*self.hardware(64,'NVIDIA GeForce RTX 4090',56))
        self.assertEqual(a['recommended_context_tokens'],8192);self.assertEqual(b['recommended_context_tokens'],16384)
        self.assertIn('3090',a['hardware_profile']);self.assertIn('4090',b['hardware_profile'])
    def test_total_capacity_does_not_override_busy_free_memory(self):
        plan=self.plan(free_ram=2,free_gpu=1);self.assertFalse(plan['allowed'])
    def test_shared_memory_does_not_qualify_as_24gb_dedicated(self):
        self.assertFalse(policy.recommend(*self.hardware(shared=True))['automatic_candidate'])
    def test_low_ram_host_does_not_receive_automatic_qwen4(self):
        self.assertFalse(policy.recommend(*self.hardware(ram=24))['automatic_candidate'])
    def test_qwen3_four_billion_id_is_not_qwen4_generation(self):
        self.assertFalse(policy.is_qwen4(dict(id='qwen4-q4',architecture='qwen3')))
        self.assertEqual(size_for_model('qwen4-q4'),'balanced')
    def test_lazy_table_subtraction_retains_ram_allowance(self):
        lazy,ram=policy.lazy_budget(self.model,self.details,'auto');self.assertEqual(lazy,11*GIB);self.assertEqual(ram,2*GIB)
        result=self.plan();self.assertTrue(result['allowed']);self.assertEqual(result['lazy_ple_bytes'],11*GIB)
        self.assertGreaterEqual(result['estimated_ram_bytes'],5*GIB)
    def test_fully_loaded_mode_does_not_claim_lazy_residency(self):
        self.assertEqual(policy.lazy_budget(self.model,self.details,'resident'),(0,0))
        self.assertFalse(self.plan('resident')['allowed'])
    def test_missing_or_impossible_embedding_metadata_is_rejected(self):
        for size in (0,33*GIB,-1):
            with self.subTest(size=size),self.assertRaises(ValueError):policy.lazy_budget(self.model,{**self.details,'lazy_ple_bytes':size},'auto')
    def test_wrong_architecture_is_rejected(self):
        with self.assertRaises(ValueError):policy.lazy_budget(self.model,{**self.details,'architecture':'qwen35moe'},'auto')
    def test_qwen4_cannot_use_old_native_runtime(self):
        self.record['architectures']=['qwen35moe'];self.assertFalse(self.plan()['allowed'])
    def test_incomplete_projector_is_rejected(self):
        (self.root/'projector.gguf').write_bytes(b'x');self.assertFalse(self.plan()['allowed'])
    def test_stream_mode_preserves_independent_cache_and_lazy_rows(self):
        plan=self.plan('stream');self.assertTrue(plan['allowed']);self.assertGreater(plan['streaming_cache_mib'],0)
        command=engine.command_options(['old.exe','--device','CUDA0'],{**self.model,**plan})
        self.assertEqual(command[0],'native.exe');self.assertIn('--moe-cache-mib',command)
        self.assertEqual(command[command.index('--lazy-mode')+1],'on');self.assertIn('per_layer_token_embd=CPU',command)
    def test_context_recommendation_does_not_rewrite_explicit_offload_context(self):
        hw,backend=self.hardware();self.assertEqual(policy.context_limit(self.model,32768,hw,backend,'auto'),8192)
        self.assertEqual(policy.context_limit(self.model,32768,hw,backend,'offload'),32768)
    def test_v2_switch_applies_to_qwen4_cache_without_enabling_mtp(self):
        import streaming_acceleration
        self.record['generation']=2
        streaming_acceleration.save(self.root,{'enabled':True})
        plan=self.plan('stream')
        self.assertTrue(plan['allowed'])
        self.assertEqual(plan['streaming_generation'],2)
        self.assertFalse(plan['streaming_mtp'])
        command=engine.command_options(['old.exe','--device','CUDA0'],{**self.model,**plan})
        self.assertIn('--portalai-ram-cache-mib',command)
        self.assertIn('--portalai-async',command)
        self.assertEqual(command[command.index('--spec-type')+1],'none')
    def test_automatic_deep_uses_qwen4_only_on_target_capacity(self):
        import effort_policy
        cfg=dict(selection='auto',variant_preference='standard',context_tokens=8192,models=[self.model])
        for ram,expected in ((32,True),(24,False)):
            hw,backend=self.hardware(ram=ram)
            selected={**self.model,'context_tokens':8192}
            with patch.object(effort_policy.runtime,'automatic_models',return_value=[self.model]),patch.object(effort_policy.runtime,'select_model',return_value={'selected':selected}) as choose:
                if expected:
                    result=effort_policy._model_for('deep',self.root,hw,backend,cfg)
                    self.assertEqual(result['id'],self.model['id'])
                else:
                    with self.assertRaises(RuntimeError):effort_policy._model_for('deep',self.root,hw,backend,cfg)
                self.assertEqual(choose.called,expected)
    def test_registration_requires_complete_projector(self):
        (self.root/'model.gguf').write_bytes(b'GGUF')
        (self.root/'Agent/streaming_models.json').write_text(json.dumps({'models':[{**self.model,'bytes':4}]}))
        saved={'models':[]};engine.register_installed(self.root,saved);self.assertEqual(len(saved['models']),1)
        (self.root/'projector.gguf').write_bytes(b'x')
        engine.register_installed(self.root,saved);self.assertEqual(saved['models'],[])
    def test_symmetric_model_variant_choices_and_effort_mapping(self):
        models=[]
        for identity,variant in zip(policy.MODEL_IDS,('standard','abliterated')):
            path=self.root/(identity+'.gguf');path.write_bytes(b'GGUF')
            models.append(dict(id=identity,path=path.name,variant=variant))
        saved=dict(selection=policy.MODEL_IDS[0],variant_preference='standard',models=models)
        ablated=choice_changes(self.root,saved,level='qwen4',uncensored=True)
        academic=(ROOT/'Agent/academic_policy.py').is_file()
        self.assertEqual(ablated['selection'],policy.MODEL_IDS[0 if academic else 1])
        restored=choice_changes(self.root,{**saved,**ablated},level='qwen4',uncensored=False)
        self.assertEqual(restored['selection'],policy.MODEL_IDS[0])
        self.assertEqual(size_for_model(ablated['selection']),'qwen4');self.assertEqual(tier_for_model(ablated['selection']),'deep')
        self.assertEqual(len(SIZE_LEVELS),6)

if __name__=='__main__':unittest.main()
