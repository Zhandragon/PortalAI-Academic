from pathlib import Path
import sys,unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'Agent'))
import streaming_host_memory as memory
import runtime_policy
G=1024**3

class Function:
    def __init__(self,callback):self.callback=callback
    def __call__(self,*args):return self.callback(*args)

class HostBudget(unittest.TestCase):
    def test_budget_tracks_current_free_ram_not_total_capacity(self):
        self.assertEqual(memory.working_set_budget(16*G),9*G)
        self.assertEqual(memory.working_set_budget(120*G),113*G)
        with self.assertRaises(RuntimeError):memory.working_set_budget(7*G)
    def test_non_windows_is_unchanged(self):
        process=Mock()
        with patch.object(memory,'os',SimpleNamespace(name='posix')):
            self.assertIsNone(memory.apply_owned_budget(process,ROOT))
        process.terminate.assert_not_called()
    def test_old_engine_and_other_workers_are_unchanged(self):
        for args in ([str(ROOT/'Runtime/NativeStreaming/Windows-x64/llama-server.exe')],['python','task.py'],'python task.py'):
            process=Mock(args=args)
            with patch.object(memory,'os',SimpleNamespace(name='nt')):
                self.assertIsNone(memory.apply_owned_budget(process,ROOT))
            process.terminate.assert_not_called()
    def exercise(self,success=True,wrong_image=False):
        expected=ROOT/'Runtime/NativeStreamingV2/Windows-x64/llama-server.exe'
        process=Mock(args=[str(expected)],_handle=42);process.poll.return_value=None
        applied=[]
        def query(handle,flags,name,length):
            name.value=str(ROOT/'other.exe' if wrong_image else expected);return 1
        def limit(handle,minimum,maximum,flags):applied.append((handle,minimum,maximum,flags));return int(success)
        kernel=SimpleNamespace(QueryFullProcessImageNameW=Function(query),SetProcessWorkingSetSizeEx=Function(limit))
        with patch.object(memory,'os',SimpleNamespace(name='nt')),patch.object(memory.ctypes,'WinDLL',return_value=kernel,create=True),patch.object(runtime_policy,'_windows_memory_status',return_value=SimpleNamespace(available=16*G)):
            if not success:
                with self.assertRaisesRegex(RuntimeError,'Could not enforce'):memory.apply_owned_budget(process,ROOT)
            else:
                self.assertEqual(memory.apply_owned_budget(process,ROOT),None if wrong_image else 9*G)
        return process,applied
    def test_original_handle_and_hard_max_with_no_minimum_reservation(self):
        process,applied=self.exercise()
        self.assertEqual(applied,[(42,1024**2,9*G,6)]);process.terminate.assert_not_called()
    def test_actual_executable_must_match(self):
        process,applied=self.exercise(wrong_image=True)
        self.assertEqual(applied,[]);process.terminate.assert_not_called()
    def test_failed_limit_stops_only_the_owned_worker(self):
        process,applied=self.exercise(success=False)
        process.terminate.assert_called_once();process.wait.assert_called_once_with(timeout=10)

if __name__=='__main__':unittest.main()
