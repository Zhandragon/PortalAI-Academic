from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'Tools')]
import streaming_acceleration as a
import manage_streaming_update as manager
G=1024**3

class Acceleration(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def plan(self,ram=28,mtp=True,**settings):
        a.save(self.root,{'enabled':True,**settings})
        p=dict(allowed=True,streaming_v2=True,streaming_cache_mib=10*1024,
            estimated_gpu_bytes=22*G,estimated_ram_bytes=5*G,disk_streaming=True,
            streaming_microbatch=1,memory_warning='Experimental. ')
        details=dict(architecture='glm5-next',file_bytes=101*G,largest_expert_layer_bytes=3*G,
            metadata={'glm5-next.expert_count':288,'glm5-next.expert_used_count':8},mtp_present=mtp,mtp_bytes=3*G)
        return a.extend_plan(self.root,p,details,{'ram_available_bytes':ram*G,'ram_total_bytes':32*G},
            {'name':'test','free_bytes':24*G,'total_bytes':24*G},'cuda',G,(ram-4)*G)
    def test_opt_in_and_invalid_config(self):
        self.assertFalse(a.load(self.root)['enabled'])
        for value in ({'enabled':'true'},{'ram_cache_mib':-1},{'cpu_share':float('nan')},{'prefetch':99}):
            with self.assertRaises(ValueError):a.save(self.root,value)
        self.assertFalse(a.load(self.root)['enabled'])
    def test_last_saved_change_and_signature(self):
        before=a.signature(self.root);a.save(self.root,{'cpu_share':0.5})
        a.save(self.root,{'enabled':True});self.assertEqual(a.load(self.root)['cpu_share'],0.5)
        self.assertNotEqual(before,a.signature(self.root));a.save(self.root,{'enabled':False})
        self.assertFalse(a.load(self.root)['enabled'])
    def test_budget_and_original_weights(self):
        p=self.plan();self.assertTrue(p['allowed']);self.assertTrue(p['streaming_mtp'])
        self.assertLessEqual(p['estimated_ram_bytes'],24*G);self.assertLessEqual(p['estimated_gpu_bytes'],22*G)
        self.assertGreater(p['streaming_microbatch'],1)
        command=a.command_options(['server','-m','original.gguf'],p)
        self.assertEqual(command[:3],['server','-m','original.gguf'])
        self.assertIn('draft-mtp',command);self.assertNotIn('--spec-synth-len',command)
    def test_large_ram_cache_does_not_duplicate_most_of_the_mapping(self):
        plan=self.plan(ram=120)
        self.assertLessEqual(plan['streaming_ram_cache_mib'],4096)
    def test_prefill_tracks_source_residency_and_routing_capacity(self):
        self.assertEqual(self.plan(ram=120)['streaming_microbatch'],32)
        a.save(self.root,{'enabled':True,'mtp':False,'cpu_share':0})
        plan=dict(allowed=True,streaming_v2=True,streaming_cache_mib=5*1024,estimated_gpu_bytes=20*G,estimated_ram_bytes=5*G,disk_streaming=True,streaming_microbatch=1,memory_warning='')
        details=dict(architecture='glm5-next',file_bytes=101*G,largest_expert_layer_bytes=3*G,metadata={'glm5-next.expert_count':256,'glm5-next.expert_used_count':8})
        result=a.extend_plan(self.root,plan,details,{'ram_available_bytes':20*G,'ram_total_bytes':32*G},{'name':'test','total_bytes':24*G},'cuda',3*G,16*G)
        self.assertEqual(result['streaming_microbatch'],1)
    def test_ram_limits_never_overridden(self):
        for ram in range(5,129):
            p=self.plan(ram=ram,ram_cache_mib=999999)
            if p['allowed']:self.assertLessEqual(p['estimated_ram_bytes'],(ram-4)*G)
    def test_mtp_preserves_recurrent_verification_tail_with_small_prefill(self):
        plan=self.plan(separate_prefill=False)
        self.assertTrue(plan['streaming_mtp'])
        options=a.command_options(['server'],plan)
        draft=int(options[options.index('--spec-draft-n-max')+1])
        self.assertGreater(plan['streaming_microbatch'],draft+1)
        self.assertGreaterEqual(plan['streaming_batch'],plan['streaming_microbatch'])
    def test_shared_memory_reserves_include_replacement_graphs(self):
        a.save(self.root,{'enabled':True,'adaptive_cache':False,'cpu_share':0,'async_transfers':False})
        plan=dict(allowed=True,streaming_v2=True,streaming_cache_mib=10*1024,
            estimated_gpu_bytes=22*G,estimated_ram_bytes=15*G,disk_streaming=True,
            streaming_microbatch=1,memory_warning='Experimental. ')
        details=dict(architecture='glm5-next',file_bytes=101*G,largest_expert_layer_bytes=3*G,
            metadata={'glm5-next.expert_count':288,'glm5-next.expert_used_count':8},mtp_present=True,mtp_bytes=3*G)
        result=a.extend_plan(self.root,plan,details,{'ram_available_bytes':28*G,'ram_total_bytes':32*G},
            {'shared_memory':True,'name':'unified','total_bytes':32*G},'metal',G,24*G)
        self.assertTrue(result['streaming_mtp'])
        self.assertEqual(result['estimated_ram_bytes'],15*G+3*G+512*1024**2)
    def test_missing_mtp_and_individual_disable(self):
        p=self.plan(mtp=False,async_transfers=False,separate_prefill=False,cpu_share=0)
        self.assertFalse(p['streaming_mtp']);self.assertEqual(p['streaming_prefetch'],0)
        self.assertEqual(p['streaming_microbatch'],1);self.assertEqual(p['streaming_cpu_share'],0)
    def test_existing_server_is_not_reused_after_acceleration_change(self):
        import chat_model_switch as switch
        model={'absolute_path':str(self.root/'original.gguf')}
        command=[str(self.root/'llama-server.exe'),'-m',model['absolute_path'],'-c','2048']
        command=a.command_options(command,self.plan())
        identity={'listeners':[{'command_line':command}]}
        self.assertTrue(switch._matches(identity,model,2048,command))
        for flag in ('--portalai-ram-cache-mib','--portalai-async','--portalai-prefetch','--spec-type','--spec-draft-n-max'):
            changed=list(command);changed[changed.index(flag)+1]='different'
            self.assertFalse(switch._matches(identity,model,2048,changed),flag)
        changed=[arg for arg in command if arg!='--spec-draft-cpu-moe']
        self.assertFalse(switch._matches(identity,model,2048,changed))
    def test_enable_selects_pinned_v2_and_disable_selects_previous_runtime(self):
        import streaming_engine as engine
        for system,machine,backend,device in [('Windows','AMD64','cuda','CUDA0'),('Linux','x86_64','vulkan','Vulkan0'),('Darwin','arm64','metal','Metal0')]:
            key=system.lower()+'-'+machine.lower()+'-'+backend
            for generation,folder,catalog in [(1,'NativeStreaming','streaming_runtimes.json'),(2,'NativeStreamingV2','streaming_v2_runtimes.json')]:
                path=self.root/'Runtime'/folder/'fixture'/'llama-server';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(bytes([generation]))
                record={'path':path.relative_to(self.root).as_posix(),'generation':generation,'architectures':['glm5-next'],
                    'core_sha256':{'llama-server':hashlib.sha256(bytes([generation])).hexdigest()},'metal_device_prefix':'MTL'}
                manifest=self.root/'Agent'/catalog;manifest.parent.mkdir(exist_ok=True)
                manifest.write_text(json.dumps({'runtimes':{key:record}}))
            hardware={'system':system,'machine':machine,'ram_available_bytes':28*G,'ram_total_bytes':32*G}
            chosen={'backend':backend,'device':device,'gpu':{'free_bytes':24*G,'total_bytes':24*G,'name':'fixture'}}
            model={'layers':45,'architecture':'glm5-next','path':'original.gguf','requires_streaming_runtime':True}
            details={'architecture':'glm5-next','file_bytes':95*G,'expert_bytes':85*G,'non_expert_bytes':10*G,
                'largest_expert_layer_bytes':3*G,'largest_expert_tensor_bytes':G,
                'metadata':{'glm5-next.expert_count':288,'glm5-next.expert_used_count':8},'mtp_present':True,'mtp_bytes':3*G}
            a.save(self.root,{'enabled':True})
            with patch.object(engine,'metadata',return_value=details):
                plan=engine.placement(self.root,model,95*G,2*G,hardware,chosen,'stream')
            self.assertTrue(plan['allowed'],plan);self.assertEqual(plan['streaming_generation'],2)
            self.assertEqual(plan['acceleration_signature'],a.signature(self.root))
            self.assertLessEqual(plan['estimated_ram_bytes'],24*G)
            command=engine.command_options(['old','-m','original.gguf','--device',device],plan)
            self.assertIn('NativeStreamingV2',command[0]);self.assertIn('--portalai-ram-cache-mib',command);self.assertIn('draft-mtp',command)
            a.save(self.root,{'enabled':False})
            self.assertNotIn('NativeStreamingV2',str(engine.runtime(self.root,hardware,chosen)[0]))
    def test_uninstall_preserves_models_settings_and_previous_engine(self):
        target=self.root/'Runtime/NativeStreamingV2/Windows-x64';target.mkdir(parents=True)
        (target/'engine').write_bytes(b'new');(self.root/'original.gguf').write_bytes(b'model')
        old=self.root/'Runtime/NativeStreaming/engine';old.parent.mkdir(parents=True);old.write_bytes(b'old')
        row={'directory':'Runtime/NativeStreamingV2/Windows-x64','members':[{'path':'engine','bytes':3,'sha256':hashlib.sha256(b'new').hexdigest()}]}
        a.save(self.root,{'enabled':True,'cpu_share':0.5})
        with patch.object(manager,'record',return_value=row),patch.object(manager,'active',return_value=False):
            self.assertTrue(manager.uninstall(self.root)['uninstalled'])
        self.assertEqual(old.read_bytes(),b'old');self.assertEqual((self.root/'original.gguf').read_bytes(),b'model')
        self.assertFalse(a.load(self.root)['enabled']);self.assertEqual(a.load(self.root)['cpu_share'],0.5)
    def test_uninstall_refuses_modified_files_and_active_engine(self):
        target=self.root/'Runtime/NativeStreamingV2/Windows-x64';target.mkdir(parents=True);(target/'engine').write_bytes(b'edited')
        row={'directory':'Runtime/NativeStreamingV2/Windows-x64','members':[{'path':'engine','bytes':3,'sha256':'0'*64}]}
        with patch.object(manager,'record',return_value=row),patch.object(manager,'active',return_value=False):
            with self.assertRaises(RuntimeError):manager.uninstall(self.root)
        self.assertTrue((target/'engine').exists())
        with patch.object(manager,'record',return_value=row),patch.object(manager,'active',return_value=True):
            with self.assertRaises(RuntimeError):manager.uninstall(self.root)

if __name__=='__main__':unittest.main()
