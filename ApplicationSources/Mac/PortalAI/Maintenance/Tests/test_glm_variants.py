"""Edition migration, GUI split-file inventory, and pinned download regression tests."""
from pathlib import Path
from types import SimpleNamespace
import copy,json,sys,tempfile,unittest
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'ControlCenter')]
import streaming_engine as engine
import model_preferences as preferences
import bundle_inventory as inventory
from chat_selection import choice_changes,tier_for_model,size_for_model
ACADEMIC=(ROOT/'Agent/academic_policy.py').is_file()
STANDARD='glm53-flash-iq2xxs'
PAIR_STANDARD='glm53-flash-standard-iq2xxs'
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
        expected={STANDARD:'standard'} if ACADEMIC else {PAIR_STANDARD:'standard',ABLITERATED:'abliterated'}
        self.assertEqual({m['id'] for m in models},set(expected))
        downloads=json.loads((ROOT/'Agent/streaming_downloads.json').read_text())
        choices={m['id']:m for m in downloads['models'] if m['id'].startswith('glm53-')}
        self.assertEqual(set(choices),set(expected))
        for model in models:
            with self.subTest(model=model['id']):
                self.assertFalse(model['automatic']);self.assertFalse(model['cpu_auto'])
                self.assertFalse(model.get('automatic_uncensored',False))
                self.assertEqual(model['variant'],expected[model['id']])
                choice=choices[model['id']];self.assertEqual(len(choice['files']),4)
                self.assertEqual(sum(f['bytes'] for f in choice['files']),model['bytes'])
                self.assertEqual(choice['files'][0]['path'],model['path'])
                for f in choice['files']:
                    self.assertRegex(f['sha256'],r'^[0-9a-f]{64}$')
                    self.assertRegex(f['url'],r'/resolve/[0-9a-f]{40}/')
                self.assertIn('Standard' if model['variant']=='standard' else 'Abliterated',choice['label'])
                self.assertEqual(tier_for_model(model['id']),'deep')
                self.assertEqual(size_for_model(model['id']),'glm')
        from runtime_policy import automatic_models
        for variant in ('standard','uncensored'):
            self.assertEqual(automatic_models({'models':models,'variant_preference':variant}),[])

    def pair_catalog(self,*,complete=True):
        """Real edition identifiers/aliases, with tiny local split-file fixtures."""
        catalog=json.loads((ROOT/'Agent/streaming_models.json').read_text())
        catalog['models']=[m for m in catalog['models'] if m['id'].startswith('glm53-')]
        for model in catalog['models']:
            if model['variant']=='standard':model.update(path='standard-00001-of-00002.gguf',bytes=10)
            else:model.update(path='abliterated.gguf',bytes=5)
        (self.root/'Agent/streaming_models.json').write_text(json.dumps(catalog))
        (self.root/'standard-00001-of-00002.gguf').write_bytes(b'1234')
        if complete:(self.root/'standard-00002-of-00002.gguf').write_bytes(b'123456')
        (self.root/'abliterated.gguf').write_bytes(b'12345')
        return catalog

    @unittest.skipIf(ACADEMIC,'Full supports both GLM variants')
    def test_complete_pair_preserves_manual_and_automatic_choices(self):
        self.pair_catalog()
        for selected,expected in ((STANDARD,ABLITERATED),(PAIR_STANDARD,PAIR_STANDARD),
                                  (ABLITERATED,ABLITERATED),('auto','auto')):
            with self.subTest(selection=selected):
                policy={'selection':selected,'variant_preference':'standard','models':[],
                        'context_tokens':4096,'media':{'music_engine':'musicgen-cpu'}}
                engine.register_installed(self.root,policy)
                self.assertEqual({m['id'] for m in policy['models']},{PAIR_STANDARD,ABLITERATED})
                self.assertEqual(policy['selection'],expected)
                self.assertEqual(policy['context_tokens'],4096)
                self.assertEqual(policy['media'],{'music_engine':'musicgen-cpu'})

    @unittest.skipIf(ACADEMIC,'Full counterpart behavior; Academic enforces standard')
    def test_explicit_standard_toggle_requires_complete_standard_shards(self):
        self.pair_catalog(complete=False)
        policy={'selection':ABLITERATED,'models':[]}
        engine.register_installed(self.root,policy)
        self.assertEqual([m['id'] for m in policy['models']],[ABLITERATED])
        with self.assertRaises(ValueError):choice_changes(self.root,policy,uncensored=False)
        (self.root/'standard-00002-of-00002.gguf').write_bytes(b'123456')
        engine.register_installed(self.root,policy)
        result=choice_changes(self.root,policy,uncensored=False)
        self.assertEqual(result,{'selection':PAIR_STANDARD,'variant_preference':'standard'})
        policy.update(result)
        self.assertEqual(choice_changes(self.root,policy,uncensored=True)['selection'],ABLITERATED)

    @unittest.skipIf(ACADEMIC,'Legacy Full selection alias')
    def test_explicit_standard_toggle_rejects_mislabeled_legacy_record(self):
        (self.root/'abliterated.gguf').write_bytes(b'12345')
        policy={'selection':ABLITERATED,'variant_preference':'uncensored','models':[
            {'id':ABLITERATED,'path':'abliterated.gguf','variant':'abliterated'},
            {'id':STANDARD,'path':'abliterated.gguf','variant':'abliterated'}]}
        with self.assertRaises(ValueError):choice_changes(self.root,policy,uncensored=False)

    def test_new_standard_private_preference_does_not_rewrite_settings(self):
        self.pair_catalog();policy={'selection':'auto','models':[]}
        engine.register_installed(self.root,policy)
        saved=self.root/'private-settings.json'
        saved.write_text(json.dumps({'selection':PAIR_STANDARD,'context_tokens':8192,
                                     'media':{'music_engine':'musicgen-cpu'}}))
        before=saved.read_bytes()
        with patch.object(preferences,'capture',return_value=('user','epoch')),patch.object(preferences,'private_path',return_value=saved):
            result=preferences.effective(self.root,policy)
        self.assertEqual(result['selection'],STANDARD if ACADEMIC else PAIR_STANDARD)
        self.assertEqual(result['context_tokens'],8192)
        self.assertEqual(result['media']['music_engine'],'musicgen-cpu')
        if ACADEMIC:self.assertEqual(result['media']['media_variant'],'standard')
        self.assertEqual(saved.read_bytes(),before)

    def test_chat_and_settings_use_same_glm_selection_and_refresh_hooks(self):
        import chat_selection
        from chat_effort_ui import ChatEffortControls
        import settings_page
        self.pair_catalog();policy={'selection':self.target,'models':[]}
        engine.register_installed(self.root,policy)
        save=Mock(side_effect=lambda root,changes:policy.update(changes))
        control=ChatEffortControls.__new__(ChatEffortControls)
        control.panel=SimpleNamespace(root=self.root,app=SimpleNamespace(_portalai_account_session=None))
        modules={'runtime_policy':SimpleNamespace(load_effective_policy=lambda root:copy.deepcopy(policy)),
                 'model_preferences':SimpleNamespace(save=save),'chat_selection':chat_selection}
        control._module=lambda name:modules[name]
        control.sync_saved_choice=Mock();control.on_choice_saved=Mock()
        with patch('account_permissions.require_user'):
            control._save_model_choice(uncensored=False)
        expected=STANDARD if ACADEMIC else PAIR_STANDARD
        self.assertEqual(policy['selection'],expected)
        save.assert_called_once_with(self.root,{'selection':expected,'variant_preference':'standard'})
        control.sync_saved_choice.assert_called_once();control.on_choice_saved.assert_called_once()

        page=settings_page.SettingsPage.__new__(settings_page.SettingsPage)
        page.root_dir=self.root;page.account_session=None;page._busy=False
        page.variables={'variant_preference':SimpleNamespace(get=lambda:'standard' if ACADEMIC else 'uncensored')}
        page.values=lambda scope:{'selection':STANDARD}
        page.sync_chat_choice=Mock();page.on_save=Mock();page.probe=Mock();page.status=Mock()
        save.reset_mock()
        with patch.object(settings_page,'require_user'),patch.object(settings_page,'load_effective_policy',return_value=copy.deepcopy(policy)),patch.object(settings_page,'save_personal',save):
            page._chat_choice_selected('selection' if ACADEMIC else 'variant_preference')
        expected=STANDARD if ACADEMIC else ABLITERATED
        self.assertEqual(policy['selection'],expected)
        save.assert_called_once_with(self.root,{'selection':expected,'variant_preference':'standard' if ACADEMIC else 'uncensored'})
        page.sync_chat_choice.assert_called_once();page.on_save.assert_called_once()

    @unittest.skipUnless(ACADEMIC,'Academic compatibility with a Full standard selection')
    def test_academic_replaces_imported_new_standard_record_without_excluding_it(self):
        self.pair_catalog()
        policy={'selection':PAIR_STANDARD,'models':[
            {'id':PAIR_STANDARD,'path':'old-path.gguf','variant':'standard'}]}
        engine.register_installed(self.root,policy)
        self.assertEqual(policy['selection'],STANDARD)
        self.assertEqual([m['id'] for m in policy['models']],[STANDARD])
        from academic_policy import MODEL_COUNTERPARTS
        self.assertNotIn(PAIR_STANDARD,MODEL_COUNTERPARTS)

    @unittest.skipIf(ACADEMIC,'Full counterpart behavior; Academic enforces standard')
    def test_variant_toggle_does_not_silently_change_glm_to_qwen(self):
        models=[{'id':PAIR_STANDARD,'path':'standard.gguf','variant':'standard'},
                {'id':ABLITERATED,'path':'abliterated.gguf','variant':'abliterated'},
                {'id':'qwen27-q4','path':'qwen.gguf','variant':'abliterated'}]
        for name in ('standard.gguf','qwen.gguf'):(self.root/name).write_bytes(b'marker')
        policy={'selection':PAIR_STANDARD,'models':models}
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
