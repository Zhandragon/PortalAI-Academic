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

if __name__=='__main__':unittest.main()
