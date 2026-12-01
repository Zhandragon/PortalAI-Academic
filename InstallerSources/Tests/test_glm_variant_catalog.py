"""Native model choices must offer each GLM through only its streaming chooser."""
from pathlib import Path
import json,sys,tempfile,unittest,zipfile
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'InstallerSources/Windows')]
from complete_model_catalog import prepare
from model_choices import apply_policy

class GLMInstallerCatalog(unittest.TestCase):
    def test_glm_pins_and_single_native_chooser(self):
        academic=(ROOT/'ApplicationSources/Windows/PortalAI/Agent/academic_policy.py').is_file()
        edition='Academic' if academic else 'Full'
        expected='glm53-flash-iq2xxs' if academic else 'glm53-flash-abliterated-q2xl'
        components=json.loads((ROOT/'InstallerSources/Windows/streaming_components.json').read_text())['components']
        glm=[c for c in components if c['id'].startswith('glm53-')]
        self.assertEqual([c['id'] for c in glm],[expected])
        self.assertEqual(len(glm[0]['artifacts']),4)
        self.assertFalse(glm[0]['required'])
        app=json.loads((ROOT/'ApplicationSources/Windows/PortalAI/Agent/streaming_downloads.json').read_text())
        choice=next(m for m in app['models'] if m['id']==expected)
        self.assertEqual([(a['url'],a['bytes'],a['sha256']) for a in glm[0]['artifacts']],[(a['url'],a['bytes'],a['sha256']) for a in choice['files']])
        release=apply_policy(dict(upgrade=dict(edition=edition),components=components))
        with tempfile.TemporaryDirectory() as temp:
            archive=Path(temp)/'synthetic.zip'
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('release.json',json.dumps(release))
                z.writestr('storage-plan.json',json.dumps(dict(components=[dict(id=c['id']) for c in components])))
            _,native=prepare(ROOT,archive,edition)
        self.assertFalse(any(c['id'].startswith(('glm53-','qwen36-moe')) for c in native['components']))

if __name__=='__main__':unittest.main()
