import json
from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'Payhip'))
import json_patch

class MetadataDelta(unittest.TestCase):
    def test_component_insert_reuses_large_unchanged_inventory(self):
        shared={'id':'shared','members':[{'path':str(i),'sha256':'a'*64} for i in range(1000)]}
        before={'components':[shared,{'id':'old','required':False}],'version':'old'}
        after={'version':'new','components':[{'id':'new','required':False},shared]}
        change=json_patch.delta(before,after)
        self.assertLess(len(json.dumps(change)),1000)
        actual=json_patch.apply(before,change)
        self.assertEqual(json.dumps(actual),json.dumps(after))
        self.assertEqual(before['version'],'old')
        actual['components'][1]['members'][0]['path']='changed'
        self.assertEqual(before['components'][0]['members'][0]['path'],'0')
    def test_preserves_negations_null_values_order_and_unicode(self):
        before={'a':True,'drop':'old','items':[1,2,3]}
        after={'items':[3,None,False],'a':False,'text':'音声'}
        self.assertEqual(json.dumps(json_patch.apply(before,json_patch.delta(before,after))),json.dumps(after))
    def test_malformed_delta_never_evaluates_paths_or_indices(self):
        for change in ({'list':[-1]},{'list':[True]},{'list':[100]}, {'list':[{'base':0,'delta':{'exec':'bad'}}]}, {'object':{},'keys':['missing']}, {'object':{},'keys':['x','x']}):
            with self.subTest(change=change),self.assertRaises(ValueError):json_patch.apply([1] if 'list' in change else {'x':1},change)
    def test_nested_limit(self):
        change={'value':0}
        for _ in range(66):change={'object':{'x':change},'keys':['x']}
        with self.assertRaises(ValueError):json_patch.apply({},change)

if __name__=='__main__':unittest.main()
