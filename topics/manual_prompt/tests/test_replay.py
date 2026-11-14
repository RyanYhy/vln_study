import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

from topics.manual_prompt.controller import ManualAbort
from topics.manual_prompt.replay import ReplaySource
from topics.manual_prompt.studio import StudioController
from tools.experiment_viewer.build import build_report, fingerprint
import test_studio as studio


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        studio.V2LoopTests.setUpClass.__func__(cls)

    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.source=self.root/'source'
        self.replay_step=None
        self.fresh(self.source)

    def fresh(self,path):
        self.tmp=SimpleNamespace(name=str(path));type(self).env=studio.FakeV2Env()
        self.controller=StudioController('v4_simple',path);self.addCleanup(self.controller.abort)

    def evaluator(self):
        result=studio.V2LoopTests.evaluator(self)
        result.args.tag='v4_simple'
        if self.replay_step is not None:
            result.args.replay_from=str(self.source);result.args.replay_step=self.replay_step
            result.args.replay_repeat=1;result.args.output_path=self.tmp.name
        return result

    def run_episode(self,*args,**kwargs):
        return studio.V2LoopTests.run_episode(self,*args,**kwargs)

    def source_run(self,budget=False):
        def edit(state):
            state['editor']['instruction']['text']='Source instruction'
            if state['step']==2:
                state['editor']['prompt']['template']='Custom body\n{{instruction}}\nAction History: {{history}}\nStep: {{step}}'
                state['editor']['images']['items'].insert(0,dict(asset_id='step_000',description='Earlier doorway.'))
        self.run_episode([['MOVE_FORWARD','MOVE_FORWARD']] if budget else [['MOVE_FORWARD','MOVE_FORWARD'],['STOP']],before_submit=edit)
        self.source_hashes={str(p.relative_to(self.source)):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.source.rglob('*') if p.is_file()}

    def test_replay_at_decision_restores_inputs_without_prefix_api_calls_and_keeps_source(self):
        self.source_run();self.replay_step=2;self.fresh(self.root/'replay')
        def inspect(state):
            self.assertEqual(state['step'],2)
            self.assertEqual(self.env.actions,[1,1])
            self.assertEqual(state['round'],0)
            self.assertEqual(state['replay']['status'],'verified')
            self.assertEqual(state['editor']['instruction']['text'],'Source instruction')
            self.assertTrue(state['editor']['prompt']['template'].startswith('Custom body'))
            self.assertEqual([i['asset_id'] for i in state['editor']['images']['items']],['step_000','step_002'])
            self.assertNotIn('history',state['editor']);self.assertNotIn('system',state['editor']['prompt'])
            state['editor']['prompt']['template']='Modified module\n{{instruction}}\nAction History: [\'TURN_LEFT\']'
        _,_,payloads=self.run_episode([['STOP']],before_submit=inspect)
        self.assertEqual(len(payloads),1)
        self.assertEqual(self.env.actions,[1,1,0])
        folder=Path(self.tmp.name)/'episodes/scene_17'
        rows=[json.loads(p.read_text()) for p in sorted(folder.glob('steps/*/step.json'))]
        self.assertEqual([r['action_source'] for r in rows],['replay','replay','model'])
        self.assertEqual([r['call_id'] for r in rows],[None,None,'call_0000'])
        self.assertEqual(self.controller.state['result']['replay']['new_steps'],1)
        evidence=json.loads((folder/'interventions/replay.json').read_text())
        self.assertEqual(evidence['status'],'verified');self.assertTrue(all(c['verified'] for c in evidence['checks']))
        for relative,digest in self.source_hashes.items():self.assertEqual(hashlib.sha256((self.source/relative).read_bytes()).hexdigest(),digest)
        report=build_report(self.tmp.name,self.root/'reports')
        public=json.loads(next((report/'episodes').glob('*.json')).read_text())
        self.assertEqual(public['replay']['start_step'],2)
        self.assertEqual(public['total_steps'],3);self.assertEqual(len(public['calls']),1)

    def test_replay_step_zero_starts_with_source_input_and_no_prefix(self):
        self.source_run();self.replay_step=0;self.fresh(self.root/'replay')
        def inspect(state):
            self.assertEqual(state['step'],0);self.assertEqual(self.env.actions,[])
            self.assertEqual(state['editor']['instruction']['text'],'Source instruction')
        _,_,payloads=self.run_episode([['STOP']],before_submit=inspect)
        self.assertEqual(len(payloads),1);self.assertEqual(self.env.actions,[0])
        self.assertTrue(self.controller.state['result']['replay']['verified'])
        self.assertEqual(self.controller.state['result']['replay']['prefix_steps'],0)

    def test_baseline_current_image_and_history_update_after_replay_without_manual_metadata(self):
        self.source_run()
        folder=self.source/'episodes/scene_17/steps/step_000/calls/call_0000'
        call=json.loads((folder/'call.json').read_text());call['extra']={}
        call['images'][0]={k:v for k,v in call['images'][0].items() if k not in {'source_step','source_kind','description','source_sha256'}}
        call['images'][0]['slot_id']='current'
        (folder/'call.json').write_text(json.dumps(call))
        self.replay_step=0;self.fresh(self.root/'replay')
        def inspect(state):
            self.assertEqual(state['editor']['images']['items'][0]['asset_id'],'step_'+str(state['step']).zfill(3))
            if state['step']==1:self.assertIn('MOVE_FORWARD',json.dumps(state['preview_messages']))
        _,_,payloads=self.run_episode([['MOVE_FORWARD'],['STOP']],before_submit=inspect)
        self.assertEqual(len(payloads),2)
        self.assertIn("Action History: ['MOVE_FORWARD']",payloads[1]['messages'][0]['content'][0]['text'])

    def test_replay_inside_action_batch_creates_a_new_decision_at_exact_step(self):
        self.source_run();self.replay_step=1;self.fresh(self.root/'replay')
        def inspect(state):
            self.assertEqual(state['step'],1);self.assertEqual(self.env.actions,[1])
            self.assertEqual(state['editor']['instruction']['text'],'Source instruction')
            self.assertEqual(state['editor']['images']['items'][0]['asset_id'],'step_001')
        _,_,payloads=self.run_episode([['TURN_RIGHT'],['STOP']],before_submit=lambda s:inspect(s) if s['step']==1 else None)
        self.assertEqual(len(payloads),2);self.assertEqual(self.env.actions,[1,3,0])

    def test_replay_respects_original_100_step_budget(self):
        self.source_run(budget=True);self.replay_step=99;self.fresh(self.root/'replay')
        _,_,payloads=self.run_episode([['MOVE_FORWARD','MOVE_FORWARD']])
        self.assertEqual(len(payloads),1);self.assertEqual(len(self.env.actions),101)
        self.assertEqual(self.controller.state['result']['termination_source'],'step_limit')
        self.assertEqual(self.controller.state['result']['replay']['prefix_steps'],99)
        self.assertEqual(self.controller.state['result']['replay']['new_steps'],2)

    def test_replay_can_end_manually_after_one_new_batch(self):
        self.source_run();self.replay_step=1;self.fresh(self.root/'replay')
        def stop_after(state):
            if state['step']==3:self.controller.request_stop(state['request_id']);return False
        _,_,payloads=self.run_episode([['TURN_LEFT','TURN_RIGHT']],before_submit=stop_after)
        self.assertEqual(len(payloads),1);self.assertEqual(self.env.actions,[1,2,3,0])
        self.assertEqual(self.controller.state['result']['termination_source'],'manual_stop')

    def test_replay_mismatch_stops_before_api_and_preserves_pending_evidence(self):
        self.source_run();self.replay_step=2;self.fresh(self.root/'replay')
        original=self.env.rgb
        self.env.rgb=lambda:original()+10
        evaluator=self.evaluator();calls=[]
        evaluator.api_policy.http_post=lambda *a,**kw:calls.append(kw)
        with self.assertRaisesRegex(ValueError,'核对失败'):evaluator.eval_action()
        self.assertEqual(calls,[])
        folder=Path(self.tmp.name)/'episodes/scene_17'
        self.assertEqual(json.loads((folder/'interventions/replay.json').read_text())['status'],'failed')
        self.assertEqual(json.loads((folder/'episode.json').read_text())['execution_status'],'interrupted')

    def test_invalid_source_destination_step_and_changed_evidence_are_rejected(self):
        self.source_run()
        with self.assertRaises(ValueError):ReplaySource(self.source,17,100)
        with self.assertRaises(ValueError):ReplaySource(self.source,99,0)
        source=ReplaySource(self.source,17,1)
        args=self.evaluator().args;args.output_path=str(self.source)
        with self.assertRaisesRegex(ValueError,'独立输出'):source.validate(args)
        image=self.source/'episodes/scene_17/steps/step_001/observation.jpg';image.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'发生变化'):source.assert_unchanged()

    def test_engine_logs_do_not_change_report_fingerprint(self):
        self.source_run();before=fingerprint(self.source)
        logs=self.source/'logs';logs.mkdir();(logs/'runtime.log').write_text('Habitat chatter')
        self.assertEqual(before,fingerprint(self.source))


class ConsoleTests(unittest.TestCase):
    def test_native_and_python_noise_are_logged_but_terminal_messages_and_errors_remain(self):
        with tempfile.TemporaryDirectory() as folder:
            script="""import os,sys
from topics.manual_prompt.console import RunConsole
c=RunConsole(sys.argv[1])
try:
    with c.capture():
        print('python noise');os.write(2,b'native noise\\n');c.say('URL http://127.0.0.1:8773')
        raise ValueError('expected')
except ValueError:pass
print('restored terminal')
c.close()
"""
            result=subprocess.run([sys.executable,'-c',script,folder],text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(result.stdout,'URL http://127.0.0.1:8773\nrestored terminal\n')
            self.assertEqual(result.stderr,'')
            text=next((Path(folder)/'logs').glob('*.log')).read_text()
            self.assertIn('python noise',text);self.assertIn('native noise',text)


if __name__=='__main__':unittest.main()
