"""Edition migration, GUI split-file inventory, and pinned download regression tests."""
from pathlib import Path
import copy,json,sys,tempfile,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'ControlCenter')]
import streaming_engine as engine
import model_preferences as preferences
import bundle_inventory as inventory
from chat_selection import choice_changes,tier_for_model
ACADEMIC=(ROOT/'Agent/academic_policy.py').is_file()
STANDARD='glm53-flash-iq2xxs'
ABLITERATED='glm53-flash-abliterated-q2xl'

class GLMVariantTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);(self.root/'Agent').mkdir()
        self.target=STANDARD if ACADEMIC else ABLITERATED
        self.previous=ABLITERATED if ACADEMIC else STANDARD
        self.variant='standard' if ACADEMIC else 'abliterated'
        self.record={'id':self.target,'path':'current.gguf','bytes':100,'variant':self.variant,'automatic':False}
        self.catalog={'models':[self.record],'selection_aliases':{self.previous:self.target},'replaced_model_ids':[self.previous]}
        (self.root/'Agent/streaming_models.json').write_text(json.dumps(self.catalog))
        self.policy={'selection':self.previous,'variant_preference':'standard','models':[{'id':self.previous,'path':'obsolete.gguf'}, {'id':'qwen4-q4','path':'qwen.gguf'}], 'context_tokens':4096,'media':{'music_engine':'auto'}}

    def test_upgrade_replaces_stale_records_only_after_complete_weight_check(self):
        with patch.object(engine,'weight_bytes',return_value=100):engine.register_installed(self.root,self.policy)
        self.assertEqual(self.policy['selection'],self.target)
        self.assertEqual(self.policy['variant_preference'],'standard' if ACADEMIC else 'uncensored')
        self.assertEqual([m['id'] for m in self.policy['models']],['qwen4-q4',self.target])
        self.assertEqual(self.policy['context_tokens'],4096)
        self.assertEqual(self.policy['media'],{'music_engine':'auto'})

    def test_incomplete_replacement_never_activates_or_restores_old_variant(self):
        self.policy['models'].append(dict(self.record,path='stale-path.gguf'))
        with patch.object(engine,'weight_bytes',side_effect=FileNotFoundError):engine.register_installed(self.root,self.policy)
        self.assertEqual([m['id'] for m in self.policy['models']],['qwen4-q4'])
        self.assertEqual(self.policy['selection'],self.previous)

    def test_profile_migration_does_not_rewrite_private_settings(self):
        self.policy['models']=[dict(self.record)]
        saved=self.root/'private-settings.json'
        saved.write_text(json.dumps({'selection':self.previous,'context_tokens':8192,'media':{'music_engine':'musicgen-cpu'}}))
        before=saved.read_bytes()
        with patch.object(preferences,'capture',return_value=('user','epoch')),patch.object(preferences,'private_path',return_value=saved):
            result=preferences.effective(self.root,self.policy)
        self.assertEqual(result['selection'],self.target)
        self.assertEqual(result['context_tokens'],8192)
        self.assertEqual(result['media']['music_engine'],'musicgen-cpu')
        self.assertEqual(result['_profile_id'],'user')
        self.assertEqual(saved.read_bytes(),before)

    def test_other_manual_choices_are_preserved(self):
        self.policy.update(selection='qwen4-q4')
        with patch.object(engine,'weight_bytes',return_value=100):engine.register_installed(self.root,self.policy)
        self.assertEqual(self.policy['selection'],'qwen4-q4')

    def test_installed_inventory_counts_all_shards(self):
        p=self.root/'model-00001-of-00002.gguf';p.write_bytes(b'first')
        policy={'models':[{'id':self.target,'path':p.name}]}
        with patch('native_streaming.weight_bytes',return_value=1000),patch.object(inventory,'runtime_candidates',return_value={}),patch.object(inventory,'storage_budget',return_value={}):
            result=inventory.inventory(self.root,policy=policy)['models'][0]
        self.assertEqual(result['bytes'],1000);self.assertTrue(result['installed'])
        self.assertIn('Standard' if ACADEMIC else 'Abliterated',result['label'])

    def test_first_shard_alone_is_not_reported_installed(self):
        p=self.root/'model-00001-of-00002.gguf';p.write_bytes(b'first')
        with patch('native_streaming.weight_bytes',side_effect=FileNotFoundError),patch.object(inventory,'runtime_candidates',return_value={}),patch.object(inventory,'storage_budget',return_value={}):
            result=inventory.inventory(self.root,policy={'models':[{'id':self.target,'path':p.name}]})['models'][0]
        self.assertFalse(result['installed']);self.assertEqual(result['state'],'MISSING')

    def test_catalog_downloads_are_consistent_and_manual_only(self):
        catalog=json.loads((ROOT/'Agent/streaming_models.json').read_text())
        models=[m for m in catalog['models'] if m['id'].startswith('glm53-')]
        self.assertEqual(len(models),1);model=models[0]
        self.assertEqual(model['id'],self.target);self.assertFalse(model['automatic']);self.assertFalse(model['cpu_auto'])
        self.assertEqual(model['variant'],self.variant)
        downloads=json.loads((ROOT/'Agent/streaming_downloads.json').read_text())
        choices=[m for m in downloads['models'] if m['id'].startswith('glm53-')]
        self.assertEqual(len(choices),1);choice=choices[0]
        self.assertEqual(choice['id'],self.target);self.assertEqual(len(choice['files']),4)
        self.assertEqual(sum(f['bytes'] for f in choice['files']),model['bytes'])
        self.assertEqual(choice['files'][0]['path'],model['path'])
        for f in choice['files']:
            self.assertRegex(f['sha256'],r'^[0-9a-f]{64}$')
            self.assertRegex(f['url'],r'/resolve/[0-9a-f]{40}/')
        self.assertIn('Standard' if ACADEMIC else 'Abliterated',choice['label'])
        self.assertEqual(tier_for_model(self.target),'deep')

    @unittest.skipIf(ACADEMIC,'Full counterpart behavior; Academic enforces standard')
    def test_variant_toggle_does_not_silently_change_glm_to_qwen(self):
        models=[{'id':STANDARD,'path':'standard.gguf','variant':'standard'},
                {'id':ABLITERATED,'path':'abliterated.gguf','variant':'abliterated'},
                {'id':'qwen27-q4','path':'qwen.gguf','variant':'abliterated'}]
        for name in ('standard.gguf','qwen.gguf'):(self.root/name).write_bytes(b'marker')
        policy={'selection':STANDARD,'models':models}
        with self.assertRaises(ValueError):choice_changes(self.root,policy,uncensored=True)
        (self.root/'abliterated.gguf').write_bytes(b'marker')
        self.assertEqual(choice_changes(self.root,policy,uncensored=True)['selection'],ABLITERATED)

    @unittest.skipUnless(ACADEMIC,'Academic-only model admission')
    def test_academic_rejects_renamed_known_abliterated_weight(self):
        from academic_policy import asset_allowed,standard_selection
        self.assertFalse(asset_allowed({'id':'ordinary','path':'renamed.gguf','sha256':'da38f106693fd47ee68966d858b25abdc3d2dd7bab5d0e39309da82bf47598d9'}))
        self.assertEqual(standard_selection(ABLITERATED),STANDARD)
        bad=copy.deepcopy(self.catalog);bad['models']=[{'id':ABLITERATED,'variant':'abliterated','path':'x.gguf','bytes':100}]
        (self.root/'Agent/streaming_models.json').write_text(json.dumps(bad))
        with patch.object(engine,'weight_bytes',return_value=100):engine.register_installed(self.root,self.policy)
        self.assertNotIn(ABLITERATED,[m['id'] for m in self.policy['models']])

if __name__=='__main__':unittest.main()
