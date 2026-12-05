"""Keep optional engine/model downloads consistent across installers and apps."""
from pathlib import Path
import json,sys,unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'InstallerSources/Windows'))
from model_choices import apply_policy

class Qwen4Catalog(unittest.TestCase):
    def test_model_and_license_pins_match_across_platforms_and_installer(self):
        academic=(ROOT/'ApplicationSources/Windows/PortalAI/Agent/academic_policy.py').is_file()
        expected={'qwen4-moe-standard-q4'}
        if not academic:expected.add('qwen4-moe-abliterated-q4')
        components=json.loads((ROOT/'InstallerSources/Windows/streaming_components.json').read_text())['components']
        components={r['id']:r for r in components}
        baseline=None
        for platform in ('Windows','Linux','Mac'):
            agent=ROOT/'ApplicationSources'/platform/'PortalAI/Agent'
            catalog=json.loads((agent/'streaming_downloads.json').read_text())
            models={m['id']:m for m in catalog['models'] if m['id'].startswith('qwen4-moe-')}
            self.assertEqual(set(models),expected)
            if baseline is None:baseline=models
            self.assertEqual(models,baseline)
            for key,model in models.items():
                self.assertEqual(model['runtime_family'],'qwen4')
                self.assertTrue(any(r['id'].endswith('-license') for r in model['files']))
                self.assertTrue(any(r['id'].endswith('-publisher-card') for r in model['files']))
                self.assertEqual([(r['url'],r['bytes'],r['sha256']) for r in model['files']],[(r['url'],r['bytes'],r['sha256']) for r in components[key]['artifacts']])
                self.assertEqual(components[key]['depends_on'],['native-qwen4-engine'])
                self.assertFalse(components[key]['required'])
                for row in model['files']:
                    self.assertNotIn('/resolve/main/',row['url'])
                    self.assertEqual(len(row['sha256']),64)
                    self.assertGreater(row['bytes'],0)
            runtimes=json.loads((agent/'qwen4_runtimes.json').read_text())['runtimes']
            for key,runtime in runtimes.items():
                self.assertEqual(runtime['architectures'],['qwen4exp'])
                self.assertEqual(runtime['generation'],2)
                self.assertFalse(runtime['physical_gpu_inference_tested'])
                self.assertFalse(runtime['qwen4_mtp_enabled'])
                self.assertIn('/NativeQwen4/',runtime['path'])
                download=catalog['runtimes_qwen4'][key.rsplit('-',1)[0]]
                pins={row['path']:row['sha256'] for row in download['members']}
                self.assertTrue(all(pins[n]==pin for n,pin in runtime['core_sha256'].items()))
        policy=apply_policy({'components':list(components.values())})
        for model in policy['components']:
            if model['id'] in expected:self.assertIn('model_choice',model)

if __name__=='__main__':unittest.main()
