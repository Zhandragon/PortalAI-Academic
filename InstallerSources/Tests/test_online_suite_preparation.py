"""Exercise the real staging child without network, accounts or installations."""
from pathlib import Path
import importlib.util,tempfile,threading,unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('online_suite',Path(__file__).resolve().parents[1]/'Windows/suite_installer.py')
suite=importlib.util.module_from_spec(spec);spec.loader.exec_module(suite)

class OnlinePreparation(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.kit=self.root/'kit';self.kit.mkdir()
        self.work=self.root/'work';self.work.mkdir();self.stop=threading.Event()
        (self.kit/'KIT-SHA256.json').write_text('[]')
    def script(self,body):
        (self.kit/'prepare.py').write_text(body)
    def run_child(self):
        return suite.prepare_online_application(self.kit,'Windows',self.work,self.stop,lambda *a:None)
    def test_child_only_prepares_and_does_not_publish(self):
        self.script("import sys;from pathlib import Path;assert '--install' not in sys.argv;p=Path(sys.argv[sys.argv.index('--output')+1]);p.mkdir();(p/'verified.txt').write_text('staged')")
        result=self.run_child();self.assertEqual((result/'verified.txt').read_text(),'staged')
        self.assertTrue((self.work/'online-preparation.log').is_file())
    def test_failed_child_retains_log_and_does_not_return_package(self):
        self.script("print('synthetic download failure');raise SystemExit(7)")
        with self.assertRaisesRegex(suite.SuiteError,'preparation failed'):self.run_child()
        self.assertIn('synthetic download failure',(self.work/'online-preparation.log').read_text())
    def test_cancel_before_start_does_not_spawn(self):
        self.script('raise RuntimeError');self.stop.set()
        with patch.object(suite.subprocess,'Popen') as child,self.assertRaisesRegex(suite.SuiteError,'cancelled'):self.run_child()
        child.assert_not_called()
    def test_cancel_running_staging_child_preserves_other_files(self):
        self.script('import time;time.sleep(30)');keep=self.root/'existing-account';keep.write_text('untouched')
        timer=threading.Timer(0.3,self.stop.set);timer.start()
        try:
            with self.assertRaisesRegex(suite.SuiteError,'cancelled'):self.run_child()
        finally:timer.cancel()
        self.assertEqual(keep.read_text(),'untouched')
    def test_missing_or_ambiguous_kit_refuses_execution(self):
        with self.assertRaisesRegex(suite.SuiteError,'Expected one'):self.run_child()
        self.script('raise RuntimeError');other=self.kit/'other';other.mkdir();(other/'prepare.py').write_text('raise RuntimeError');(other/'KIT-SHA256.json').write_text('[]')
        with self.assertRaisesRegex(suite.SuiteError,'Expected one'):self.run_child()

if __name__=='__main__':unittest.main()
