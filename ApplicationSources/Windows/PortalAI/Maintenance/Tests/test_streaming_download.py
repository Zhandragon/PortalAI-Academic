import hashlib,json,sys,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'Tools')]
import install_native_streaming as install
import installer_core
import runtime_policy

class DownloadIntegrity(unittest.TestCase):
    def test_qwen4_runtime_is_selected_without_installing_legacy_runtime(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'Agent').mkdir()
            new={'directory':'Runtime/NativeQwen4/Test'}
            data={'runtimes':{install.runtime_key():{'directory':'Runtime/NativeStreaming/Old'}},
                  'runtimes_qwen4':{install.runtime_key():new},
                  'models':[{'id':'qwen4-test','license_url':'https://example.com/license','runtime_family':'qwen4','files':[]}]}
            (root/'Agent/streaming_downloads.json').write_text(json.dumps(data))
            with patch.object(install,'install_runtime_record') as activate,patch.object(runtime_policy,'require_space'):
                install.install_selection({'models':['qwen4-test'],'accepted':True},root)
                activate.assert_called_once_with(new,root)
            with self.assertRaisesRegex(ValueError,'runtime family'):install.install_runtime(root,family='unexpected')
    def test_native_archive_verified_before_activation_and_reused(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'Agent').mkdir();archive=root/'download.zip'
            payload=b'synthetic executable; never run'
            with zipfile.ZipFile(archive,'w') as z:z.writestr('llama-server.exe',payload)
            record={'directory':'Runtime/NativeStreaming/Test','bytes':archive.stat().st_size,
                    'members':[{'path':'llama-server.exe','bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest()}]}
            (root/'Agent/streaming_downloads.json').write_text(json.dumps({'runtimes':{install.runtime_key():record}}))
            with patch.object(installer_core,'fetch',return_value=archive),patch.object(runtime_policy,'require_space'):
                self.assertFalse(install.install_runtime(root)['reused'])
                self.assertTrue(install.install_runtime(root)['reused'])
            self.assertFalse(archive.exists())
            target=root/record['directory']/'llama-server.exe';target.write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError,'differs'):install.install_runtime(root)
            self.assertEqual(target.read_bytes(),b'changed')

    def test_model_requires_review_and_moves_verified_file_without_duplicate(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'Agent').mkdir();payload=b'synthetic gguf fixture'
            row={'id':'fixture','path':'LLM/models/fixture.gguf','bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest()}
            catalog={'models':[{'id':'fixture','license_url':'https://example.com/license','files':[row]}]}
            (root/'Agent/streaming_downloads.json').write_text(json.dumps(catalog))
            with self.assertRaisesRegex(ValueError,'license'):install.install_model('fixture',root=root)
            cache=root/'verified.download';cache.write_bytes(payload)
            with patch.object(install,'install_runtime'),patch.object(installer_core,'fetch',return_value=cache),patch.object(runtime_policy,'require_space'):
                result=install.install_model('fixture',accepted=True,root=root)
            self.assertTrue(result['verified']);self.assertFalse(result['automatic_selection'])
            self.assertFalse(cache.exists());self.assertEqual((root/row['path']).read_bytes(),payload)

if __name__=='__main__':unittest.main()
