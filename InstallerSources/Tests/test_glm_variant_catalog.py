"""Native model choices must offer each GLM through only its streaming chooser."""
from pathlib import Path
import json,sys,tempfile,unittest,zipfile
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'InstallerSources/Windows')]
from complete_model_catalog import prepare
from model_choices import apply_policy,validate_consent
from installer_core import plan
from streaming_optional_installer import add_streaming

class GLMInstallerCatalog(unittest.TestCase):
    def setUp(self):
        self.academic=(ROOT/'ApplicationSources/Windows/PortalAI/Agent/academic_policy.py').is_file()
        self.edition='Academic' if self.academic else 'Full'
        self.expected={'glm53-flash-iq2xxs'} if self.academic else {'glm53-flash-standard-iq2xxs','glm53-flash-abliterated-q2xl'}
        self.components=json.loads((ROOT/'InstallerSources/Windows/streaming_components.json').read_text())['components']
        self.glm={c['id']:c for c in self.components if c['id'].startswith('glm53-')}

    def test_glm_pins_and_native_runtime_dependency_match_every_platform(self):
        self.assertEqual(set(self.glm),self.expected)
        for platform in ('Windows','Linux','Mac'):
            agent=ROOT/'ApplicationSources'/platform/'PortalAI/Agent'
            app=json.loads((agent/'streaming_downloads.json').read_text())
            choices={m['id']:m for m in app['models'] if m['id'].startswith('glm53-')}
            self.assertEqual(set(choices),self.expected)
            for identifier,component in self.glm.items():
                with self.subTest(platform=platform,model=identifier):
                    self.assertEqual(len(component['artifacts']),4)
                    self.assertFalse(component['required'])
                    self.assertEqual(component['depends_on'],['native-streaming-engine'])
                    files=choices[identifier]['files']
                    self.assertEqual([(a['id'],a['url'],a['bytes'],a['sha256']) for a in component['artifacts']],
                                     [(a['id'],a['url'],a['bytes'],a['sha256']) for a in files])
                    for artifact,source in zip(component['artifacts'],files):
                        self.assertEqual(artifact['format'],'file')
                        self.assertEqual(len(artifact['members']),1)
                        self.assertEqual(artifact['members'][0]['dest'],'PortalAI Windows/'+source['path'])
                        self.assertEqual(artifact['members'][0]['bytes'],source['bytes'])
                        self.assertEqual(artifact['members'][0]['sha256'],source['sha256'])
                        self.assertRegex(artifact['url'],r'/resolve/[0-9a-f]{40}/')

    def test_glm_choices_require_review_and_download_nothing_by_default(self):
        baseline={'schema':1,'status':'RELEASED','upgrade':{'edition':self.edition},
                  'payload':{'bytes':0,'sha256':'0'*64,'members':[]},
                  'components':[{'id':'core-runtime','required':True,'artifacts':[]}]}
        release=add_streaming(baseline,ROOT)
        default,*_=plan(release,[])
        self.assertEqual([c['id'] for c in default],['core-runtime'])
        chosen,*_=plan(release,sorted(self.expected))
        self.assertEqual({c['id'] for c in chosen},self.expected|{'core-runtime','native-streaming-engine'})
        consent={c['id']:c['model_choice']['review_digest'] for c in chosen if c['id'] in self.expected}
        for c in chosen:
            if c['id'] in self.expected:self.assertEqual(c['model_choice']['license'],'MIT')
        with self.assertRaises(ValueError):validate_consent(release,chosen,sorted(self.expected),{})
        validate_consent(release,chosen,sorted(self.expected),consent)
        self.assertEqual(release['payload']['members'],[])

    def test_each_glm_uses_only_the_dedicated_native_streaming_chooser(self):
        release=apply_policy(dict(upgrade=dict(edition=self.edition),components=self.components))
        with tempfile.TemporaryDirectory() as temp:
            archive=Path(temp)/'synthetic.zip'
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('release.json',json.dumps(release))
                z.writestr('storage-plan.json',json.dumps(dict(components=[dict(id=c['id']) for c in self.components])))
            _,native=prepare(ROOT,archive,self.edition)
        self.assertFalse(any(c['id'].startswith(('glm53-','qwen36-moe')) for c in native['components']))

    def test_existing_edition_selection_aliases_remain_unambiguous(self):
        catalog=json.loads((ROOT/'ApplicationSources/Windows/PortalAI/Agent/streaming_models.json').read_text())
        if self.academic:
            self.assertEqual(catalog['selection_aliases']['glm53-flash-standard-iq2xxs'],'glm53-flash-iq2xxs')
            self.assertEqual(len(self.glm),1,'Academic must not offer the same standard weights twice')
            self.assertFalse(any('abliterated' in c['id'] for c in self.components))
        else:
            self.assertEqual(catalog['selection_aliases']['glm53-flash-iq2xxs'],'glm53-flash-abliterated-q2xl')
            self.assertNotIn('glm53-flash-iq2xxs',self.glm)

if __name__=='__main__':unittest.main()
