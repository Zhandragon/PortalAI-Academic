import concurrent.futures
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'ControlCenter'),str(Path(__file__).parent)]
import streaming_engine as engine
import chat_effort_ui as ui
from test_chat_effort_ui import controls


class HardwarePreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        exe=self.root/'Runtime/NativeStreaming/test/llama-server.exe';exe.parent.mkdir(parents=True);exe.write_bytes(b'fixture runtime')
        (self.root/'Agent').mkdir()
        self.record={'path':exe.relative_to(self.root).as_posix(),'core_sha256':{exe.name:hashlib.sha256(exe.read_bytes()).hexdigest()}}
        (self.root/'Agent/streaming_runtimes.json').write_text(json.dumps({'runtimes':{'windows-amd64-vulkan':self.record}}))
        self.exe=exe;self.hw={'system':'Windows','machine':'AMD64'};self.backend={'backend':'vulkan'}
        engine._verified.clear()

    def test_preview_does_not_hash_or_grant_integrity_admission(self):
        self.exe.write_bytes(b'tampered')
        with patch.object(engine.hashlib,'file_digest',side_effect=AssertionError('preview hashed runtime')):
            engine.runtime(self.root,self.hw,self.backend,verify=False)
        self.assertFalse(engine._verified)
        with self.assertRaisesRegex(RuntimeError,'checksum'):engine.runtime(self.root,self.hw,self.backend)

    def test_concurrent_loads_hash_each_identity_once(self):
        digest=hashlib.file_digest
        with patch.object(engine.hashlib,'file_digest',wraps=digest) as hashed:
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                results=list(pool.map(lambda _:engine.runtime(self.root,self.hw,self.backend),range(4)))
        self.assertEqual(hashed.call_count,1);self.assertEqual(len(results),4)
        self.exe.write_bytes(b'changed runtime')
        with self.assertRaisesRegex(RuntimeError,'checksum'):engine.runtime(self.root,self.hw,self.backend)

    def test_repeated_ui_refresh_coalesces_and_rechecks_latest_choice(self):
        c=controls();c._probe_serial=0;c.refresh_capabilities=ui.ChatEffortControls.refresh_capabilities.__get__(c)
        c.policy.capabilities=lambda *a,**kw:{'profiles':{},'choice':'current'}
        jobs=[]
        def thread(*a,**kw):
            jobs.append(kw['target']);return SimpleNamespace(start=lambda:None)
        with patch.object(ui.threading,'Thread',side_effect=thread):
            c.refresh_capabilities();c.refresh_capabilities();c.refresh_capabilities()
            self.assertEqual(len(jobs),1)
            jobs[0]();c.receive_capabilities(c.panel.ev.get_nowait()[1])
            self.assertEqual(len(jobs),2);c._render.assert_not_called()
            jobs[1]();c.receive_capabilities(c.panel.ev.get_nowait()[1])
        c._render.assert_called_once();self.assertIsNone(c._probe_active)

if __name__=='__main__':unittest.main()
