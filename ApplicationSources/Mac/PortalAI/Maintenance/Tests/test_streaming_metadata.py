from pathlib import Path
import struct,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'Agent'))
from streaming_metadata import summarize

def string(value):
    data=value.encode();return struct.pack('<Q',len(data))+data

class SplitMetadata(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.first=Path(self.temp.name)/'model-00001-of-00002.gguf'
        self.second=self.first.with_name('model-00002-of-00002.gguf')
    def shard(self,path,fields):
        data=b'GGUF'+struct.pack('<IQQ',3,0,len(fields))
        for key,value in fields.items():
            data+=string(key)+struct.pack('<I',8 if isinstance(value,str) else 4)
            data+=string(value) if isinstance(value,str) else struct.pack('<I',value)
        data+=b'\0'*((-len(data))%32);path.write_bytes(data)
    def write(self,first_arch='glm5-next',later=None,ordinal=1,count=2):
        fields={'split.no':0,'split.count':2,'glm5-next.expert_count':288}
        if first_arch is not None:fields['general.architecture']=first_arch
        self.shard(self.first,fields)
        fields={'split.no':ordinal,'split.count':count}
        if later is not None:fields['general.architecture']=later
        self.shard(self.second,fields)
    def test_later_shards_may_omit_first_shard_model_metadata(self):
        self.write();result=summarize(self.first)
        self.assertEqual(result['architecture'],'glm5-next')
        self.assertEqual(result['metadata']['glm5-next.expert_count'],288)
        self.assertEqual(result['file_bytes'],self.first.stat().st_size+self.second.stat().st_size)
    def test_explicit_architecture_disagreement_is_rejected(self):
        self.write(later='other')
        with self.assertRaisesRegex(ValueError,'disagree'):summarize(self.first)
    def test_first_shard_must_identify_architecture(self):
        self.write(first_arch=None,later='glm5-next')
        with self.assertRaisesRegex(ValueError,'First'):summarize(self.first)
    def test_wrong_shard_ordinal_is_rejected(self):
        self.write(ordinal=0)
        with self.assertRaisesRegex(ValueError,'identity'):summarize(self.first)
    def test_wrong_shard_count_is_rejected(self):
        self.write(count=3)
        with self.assertRaisesRegex(ValueError,'identity'):summarize(self.first)
    def test_only_qwen4_exact_ple_tensor_is_excluded_from_resident_budget(self):
        from unittest.mock import patch
        payload={'metadata':{'general.architecture':'qwen4exp'},'file_bytes':256,'expert_bytes':32,
                 'non_expert_bytes':224,'largest_expert_tensor_bytes':32,
                 'tensors':[{'name':'per_layer_token_embd.weight','bytes':128},
                            {'name':'token_embd.weight','bytes':64},
                            {'name':'blk.0.ffn_up_exps.weight','bytes':32}]}
        with patch('native_streaming.model_files',return_value=[self.first]),patch('streaming_metadata.inspect',return_value=payload):
            self.assertEqual(summarize(self.first)['lazy_ple_bytes'],128)
            payload['metadata']['general.architecture']='qwen35moe'
            self.assertEqual(summarize(self.first)['lazy_ple_bytes'],0)

if __name__=='__main__':unittest.main()
