"""Optional legacy shortcuts route to a sibling utility without starting it in tests."""
from pathlib import Path
import os,subprocess,tempfile,unittest

ROOT=Path(__file__).resolve().parents[2]
NAMES=('Configure_Public_Tunnel.bat','Start_OpenWebUI_Local.bat','Start_OpenWebUI_Public.bat',
       'Start_OpenWebUI_QuickShare_TEST_ONLY.bat','Stop_OpenWebUI.bat')
PYTHON='python/cpython-3.11.16-windows-x86_64-none/python.exe'

class OptionalOpenWebUILaunchers(unittest.TestCase):
    def test_no_stale_virtual_environment_or_installer_routes(self):
        for name in NAMES:
            text=(ROOT/'Launchers'/name).read_text()
            self.assertIn('set "OW=%~dp0..\\OpenWebUI"',text)
            self.assertIn('set "ENTRY=%OW%\\'+name+'"',text)
            self.assertIn('open_webui_portable.py',text)
            self.assertNotIn('%~dp0venv',text)
            self.assertNotIn('Install_OpenWebUI_Remote',text)
            self.assertIn('PortalAI Native Chat does not require it',text)

    @unittest.skipUnless(os.name=='nt','Windows batch integration test')
    def test_real_cmd_dispatches_each_sibling_and_preserves_exit_code(self):
        with tempfile.TemporaryDirectory(prefix='PortalAI shortcuts & (spaces) ') as t:
            root=Path(t);launch=root/'Launchers';launch.mkdir();ow=root/'OpenWebUI';ow.mkdir()
            for name in ('open_webui_portable.py','portal_manager.py',PYTHON):
                p=ow/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'')
            sentinel=root/'called.txt'
            for name in NAMES:
                shortcut=launch/name;shortcut.write_bytes((ROOT/'Launchers'/name).read_bytes())
                # The actual utility script and interpreter are never executed.
                (ow/name).write_bytes(('@echo off\r\n>"'+str(sentinel)+'" echo '+name+'\r\nexit /b 42\r\n').encode())
                result=subprocess.run('cmd.exe /d /c call "'+str(shortcut)+'"',capture_output=True,text=True,timeout=10)
                self.assertEqual(result.returncode,42,result.stdout+result.stderr)
                self.assertEqual(sentinel.read_text().strip(),name)

    @unittest.skipUnless(os.name=='nt','Windows batch integration test')
    def test_missing_or_unrepaired_utility_gives_optional_guidance(self):
        with tempfile.TemporaryDirectory(prefix='PortalAI missing utility ') as t:
            root=Path(t);launch=root/'Launchers';launch.mkdir()
            shortcut=launch/NAMES[1];shortcut.write_bytes((ROOT/'Launchers'/NAMES[1]).read_bytes())
            for present in (False,True):
                if present:
                    ow=root/'OpenWebUI';ow.mkdir();(ow/NAMES[1]).write_text('@echo SHOULD_NOT_RUN\n')
                result=subprocess.run('cmd.exe /d /c call "'+str(shortcut)+'"',input='\n',capture_output=True,text=True,timeout=10)
                self.assertEqual(result.returncode,1,result.stdout+result.stderr)
                self.assertIn('optional legacy utility',result.stdout)
                self.assertIn('Check Legacy Runtime.cmd',result.stdout)
                self.assertNotIn('SHOULD_NOT_RUN',result.stdout)

if __name__=='__main__':unittest.main()
