"""Task-independent provenance and qualifier preservation; synthetic content only."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Agent'),str(ROOT/'ControlCenter'),str(Path(__file__).parent)]
import chat_provenance as provenance
from test_chat_reasoning_continuation import fixture,responses
from test_chat_context_budget import panel


class ProvenanceTests(unittest.TestCase):
    def test_persistent_capsules_label_claims_and_keep_source_qualifiers(self):
        from persistent_memory import PersistentMemory
        with tempfile.TemporaryDirectory() as folder:
            memory=PersistentMemory(Path(folder))
            request='Draft a plan only. '+('supporting detail '*650)+' Do not publish; keep all original files.'
            session={'id':'synthetic-source','title':'Synthetic task','messages':[
                {'role':'user','content':request},
                {'role':'assistant','content':'I assume publication is desired.'}]}
            before=copy.deepcopy(session)
            memory._chat_state(session['id']).update(capsule='A previous model assumed publication.',cursor=0)
            answer=json.dumps({'capsule':'Draft only; preserve originals.', 'upserts':[
                {'key':'project.scope','value':'Draft only; do not publish.','kind':'constraint','importance':3}]})
            with patch.object(memory,'_complete',return_value=answer) as complete:
                self.assertTrue(memory.distill_session(session)['updated'])
            system,user=complete.call_args.args[0]
            self.assertIn(provenance.SUMMARY_RULES,system['content'])
            self.assertIn('derivative, not independent evidence',user['content'])
            self.assertIn('message_id=0; source_role=user',user['content'])
            self.assertIn('omitted',user['content'])
            self.assertIn('Do not publish; keep all original files.',user['content'])
            self.assertIn('claims and interpretations',user['content'])
            observation=memory.data['facts']['project.scope']['observations'][0]
            self.assertEqual(observation['origin'],'model_extraction')
            self.assertEqual(observation['source_message_range'],[0,2])
            self.assertEqual(session,before)

    def test_requests_remain_verbatim_across_false_model_notes_for_different_tasks(self):
        requests=['Revise the parser, but preserve the public API and do not change stored files.',
                  'Summarize both reports; distinguish correlation from causation. Do not contact authors.',
                  'Draft an invitation for Tuesday only; do not send it.',
                  'Draw a blue circle without text. Keep the background white.']
        for request in requests:
            with self.subTest(request=request):
                p=fixture();p.session['messages'][0]['content']=request;before=copy.deepcopy(p.session['messages']);seen=[]
                with patch.object(p,'_single_completion',return_value='Confirmed: user requested a different outcome and the job finished.'), \
                     patch.object(p,'stream_completion',side_effect=responses(p,[
                         ('length','','An unsupported interpretation. '*600,[]),('stop','Complete.','',[])],seen)):
                    p._completion_with_continuation(before,4000,{})
                self.assertEqual(seen[1]['api'][:len(before)],before)
                final_control=seen[1]['api'][-1]['content']
                self.assertIn(request,final_control)
                note=next(row for row in seen[1]['api'] if 'Unfinished ASSISTANT hypotheses' in str(row.get('content')))
                self.assertIn('Do not attribute assistant ideas to the user',note['content'])
                self.assertIn('chat_history message_id=',note['content'])
                self.assertEqual(p.session['messages'][0]['content'],request)
                p.tool_runtime.execute.assert_not_called()

    def test_reasoning_summary_has_no_confirmed_facts_category(self):
        self.assertIn('hypotheses (unverified)',provenance.REASONING_RULES)
        self.assertIn('proposed next step (not executed)',provenance.REASONING_RULES)

    def test_history_summary_is_not_promoted_to_factual_memory(self):
        p=panel();p.session['messages'][0]['content']='Keep the original scope; change only the title.'
        p.session['context_state']={'summary':'User requested unrelated changes.','cursor':1}
        plan=p._context_plan()
        self.assertNotIn('Treat this as factual conversation memory',plan['summary_row']['content'])
        self.assertIn('Keep the original scope; change only the title.',plan['summary_row']['content'])
        self.assertIn('model-written, fallible',plan['summary_row']['content'])
        self.assertEqual(plan['summary_row']['role'],'assistant')
        api,_=p.api_messages()
        self.assertNotIn('User requested unrelated changes.',api[0]['content'])

    def test_source_index_labels_omissions_instead_of_fabricating_completion(self):
        messages=[{'role':'user','content':'Original objective; do not publish. '+('detail '*900)+'End condition: retain backups.'}]
        messages += [{'role':'user','content':f'Clarification {i}: change only parameter {i}.'} for i in range(7)]
        before=copy.deepcopy(messages)
        view=provenance.source_index(messages,max_chars=1000)
        self.assertIn('Original objective; do not publish.',view)
        self.assertIn('complete=false',view);self.assertIn('not cancelled',view)
        self.assertIn('Clarification 6',view)
        refs=provenance.user_sources(messages)
        self.assertEqual(len(refs),8)
        self.assertEqual(refs[0]['sha256'],hashlib.sha256(messages[0]['content'].encode()).hexdigest())
        self.assertEqual(messages,before)

if __name__=='__main__':unittest.main()
