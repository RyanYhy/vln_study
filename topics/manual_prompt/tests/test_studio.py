import base64
import copy
import io
import json
from pathlib import Path
import shutil
import tempfile
import threading
from types import SimpleNamespace
import unittest
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener

import numpy as np
from PIL import Image
from topics.manual_prompt.studio import StudioController
from topics.manual_prompt.studio_policy import StudioPolicy
from topics.manual_prompt.studio_web import StudioUI
from topics.manual_prompt.controller import Conflict, ManualAbort
from topics.manual_prompt.inputs import compile_input, preview
from tools.experiment_io.recording import jpeg_bytes
from tools.experiment_viewer.build import build_report, fingerprint
import test_manual as legacy


class FakeV2Env(legacy.FakeEnv):
    def __init__(self):
        super().__init__()
        self.sim = SimpleNamespace(get_agent_state=lambda: SimpleNamespace(
            position=np.array([len(self.actions)*.25,0,0]), rotation=[1.,0.,0.,0.]))
        for episode in self.episodes:
            episode.start_position, episode.start_rotation = [0,0,0], [0,0,0,1]
            episode.goals, episode.info = [SimpleNamespace(position=[1,0,0])], {"geodesic_distance":1}


def choose(controller, step=0, history=None):
    path=controller.folder/"steps"/f"step_{step:03d}"/"observation.jpg"
    path.parent.mkdir(parents=True,exist_ok=True)
    content=jpeg_bytes(np.full((9,12,3),step,dtype=np.uint8));path.write_bytes(content);controller.observe(step,path)
    result={}
    def run():
        try: result["value"]=controller.choose_input("Original",content,history or [],step,
            "Instruction: {{instruction}}\nHistory: {{history}}\nStep: {{step}}")
        except BaseException as error: result["error"]=error
    thread=threading.Thread(target=run,daemon=True);thread.start()
    return thread,result,legacy.waiting(controller)


class InputTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.controller=StudioController("v2_context",self.tmp.name)
        self.controller.begin_episode(Path(self.tmp.name)/"episodes/scene_17","scene",17,1,"Original",2)
        self.addCleanup(self.controller.abort)

    def test_full_prompt_history_order_and_exact_image_bytes(self):
        thread,_,state=choose(self.controller);self.controller.submit_editor(state["request_id"],state["editor"],"");thread.join(3)
        thread,result,state=choose(self.controller,2,["MOVE_FORWARD","MOVE_FORWARD"])
        editor=state["editor"];editor["instruction"]["text"]="Keep {{history}} literal."
        editor["prompt"]={"template":"Full replacement\n{{instruction}}\nHistory: ['TURN_RIGHT']"}
        editor["images"]["items"]=[{"asset_id":"step_000","description":"Past doorway."},{"asset_id":"step_002","description":"Current room."}]
        self.controller.submit_editor(state["request_id"],editor,"PRIVATE NOTE");thread.join(3)
        compiled=result["value"]["compiled"];messages=compiled["messages"];blocks=messages[0]["content"]
        self.assertEqual([m["role"] for m in messages],["user"])
        self.assertEqual(blocks[0]["text"],"Full replacement\nKeep {{history}} literal.\nHistory: ['TURN_RIGHT']")
        for index,asset in [(2,"step_000"),(4,"step_002")]:
            self.assertEqual(base64.b64decode(blocks[index]["image_url"]["url"].split(",")[1]),self.controller.asset_bytes(asset)[0])
        self.assertIn("Image 1 [step_000]",blocks[1]["text"]);self.assertIn("Current room",blocks[3]["text"])
        self.assertNotIn("PRIVATE NOTE",json.dumps(messages));self.assertNotIn("base64",json.dumps(preview(compiled)))
        self.assertEqual(compiled["input_history"],["TURN_RIGHT"])
        self.assertTrue((self.controller.web_folder/"draft.json").exists())
        self.assertFalse((self.controller.folder/"manual_state.json").exists())

    def test_invalid_bindings_actions_and_captions_cannot_be_submitted(self):
        thread,_,state=choose(self.controller)
        for mutate in [lambda e:e["images"]["items"][0].update(asset_id="../../meta.json"),
                       lambda e:e["images"]["items"][0].update(description=""),
                       lambda e:e["prompt"].update(system="Hidden system")]:
            editor=copy.deepcopy(state["editor"]);mutate(editor)
            with self.assertRaises(ValueError):self.controller.submit_editor(state["request_id"],editor,"")
        self.controller.request_stop(state["request_id"]);thread.join(3)

    def test_uploaded_image_has_exact_bytes_and_no_invented_location(self):
        thread,result,state=choose(self.controller);output=io.BytesIO();Image.new("RGB",(12,9),"red").save(output,format="PNG")
        url="data:image/png;base64,"+base64.b64encode(output.getvalue()).decode()
        asset=self.controller.upload(state["request_id"],url,"door.png")
        editor=state["editor"];editor["images"]["items"]=[{"asset_id":asset["id"],"description":"Reference doorway."}]
        self.controller.submit_editor(state["request_id"],editor,"");thread.join(3)
        compiled=result["value"]["compiled"]
        self.assertIsNone(compiled["image_labels"][0]["source_step"])
        self.assertEqual(compiled["messages"][0]["content"][2]["image_url"]["url"],url)

    def test_draft_order_duplicate_protection_and_unreferenced_fields(self):
        thread,result,state=choose(self.controller,history=["TURN_LEFT"]);editor=state["editor"]
        editor["prompt"]["template"]="No placeholders."
        self.controller.save_editor(state["request_id"],editor,"",2)
        self.controller.save_editor(state["request_id"],state["baseline_editor"],"",1)
        self.assertEqual(self.controller.snapshot()["editor"]["prompt"]["template"],"No placeholders.")
        self.controller.submit_editor(state["request_id"],editor,"");thread.join(3)
        with self.assertRaises(Conflict):self.controller.submit_editor(state["request_id"],editor,"")
        self.assertEqual(result["value"]["compiled"]["input_history"],[])
        self.assertFalse(result["value"]["compiled"]["instruction_used"])

    def test_local_http_plugins_assets_origin_and_stale_requests(self):
        thread,_,state=choose(self.controller);ui=StudioUI(self.controller,0);url=ui.start();self.addCleanup(ui.close)
        opener=build_opener(ProxyHandler({}))
        def request(path,body=None,token=True,origin=None):
            headers={"X-Manual-Token":ui.token if token else "wrong","Content-Type":"application/json"}
            if origin:headers["Origin"]=origin
            return opener.open(Request(url+path,headers=headers,data=None if body is None else json.dumps(body).encode()),timeout=3)
        with request("/state") as response:visible=json.load(response)
        self.assertNotIn("goal_position",json.dumps(visible));self.assertNotIn("distance_to_goal",json.dumps(visible))
        with request("/asset/step_000") as response:self.assertEqual(response.read(),self.controller.asset_bytes("step_000")[0])
        with request("/static/plugins/images.mjs") as response:self.assertIn(b"class ImagesEditor",response.read())
        for removed in ("/select", "/trial"):
            with self.assertRaises(HTTPError) as missing:request(removed,{"request_id":state["request_id"]})
            self.assertEqual(missing.exception.code,404)
        with self.assertRaises(HTTPError):request("/report/")
        report=Path(self.tmp.name)/"report";report.mkdir();(report/"index.html").write_text("Local generated report")
        ui.report_folder=report
        with request("/report/",token=False) as response:self.assertEqual(response.read(),b"Local generated report")
        with self.assertRaises(HTTPError):request("/report/../episode.json",token=False)

        for path,token,origin in [("/state",False,None),("/state",True,"http://evil.invalid"),("/static/../../run.py",True,None)]:
            with self.assertRaises(HTTPError):request(path,token=token,origin=origin)
        body=dict(request_id=state["request_id"],editor=state["editor"],note="note")
        with request("/submit",body) as response:self.assertTrue(json.load(response)["ok"])
        thread.join(3)
        with self.assertRaises(HTTPError):request("/submit",body)


class V2LoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        legacy.ManualLoopTests.setUpClass.__func__(cls)

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        type(self).env=FakeV2Env();self.controller=StudioController("v2_context",self.tmp.name)
        self.addCleanup(self.controller.abort)

    def evaluator(self):
        evaluator=legacy.ManualLoopTests.evaluator(self)
        evaluator.args.record_format="v2";evaluator.args.description="Fake API verification"
        evaluator.args.no_report=True;evaluator.args.tag="v2_context";evaluator.output_tier="standard"
        evaluator.api_policy=StudioPolicy("fake","key","fake",max_actions=2,retry=0)
        evaluator.api_policy.controller=self.controller
        return evaluator

    def run_episode(self,batches,before_submit=None,during_call=None):
        evaluator=self.evaluator();payloads,errors=[],[]
        def human():
            try:
                while True:
                    with self.controller.condition:
                        ready=self.controller.condition.wait_for(lambda:self.controller.state["phase"] in
                            {"waiting","finished","interrupted","aborting"},timeout=10)
                        if not ready:return
                        state=self.controller.snapshot()
                        if state["phase"]!="waiting":return
                        if before_submit and before_submit(state) is False:continue
                        self.controller.submit_editor(state["request_id"],state["editor"],"PRIVATE NOTE")
            except BaseException as error:errors.append(error);self.controller.abort()
        def post(url,**kwargs):
            payloads.append(kwargs["json"])
            if during_call:during_call()
            actions=batches[min(len(payloads)-1,len(batches)-1)]
            return SimpleNamespace(status_code=200,raise_for_status=lambda:None,json=lambda:{"actions":actions,"reason":"fake"})
        evaluator.api_policy.http_post=post
        thread=threading.Thread(target=human,daemon=True);thread.start()
        watchdog=threading.Timer(15,self.controller.abort);watchdog.daemon=True;watchdog.start()
        try:
            summary=evaluator.eval_action();self.assertFalse(errors,errors);return evaluator,summary,payloads
        finally:watchdog.cancel();thread.join(2)

    def test_steps_calls_full_context_report_and_disposable_web(self):
        def edit(state):
            if state["step"]==2:
                state["editor"]["prompt"]["template"]="Edited full prompt\n{{instruction}}\nHistory: ['TURN_RIGHT']"
                state["editor"]["images"]["items"]=[{"asset_id":"step_000","description":"Earlier doorway."},{"asset_id":"step_002","description":"Current room."}]
        _,summary,payloads=self.run_episode([["MOVE_FORWARD","MOVE_FORWARD"],["STOP"]],before_submit=edit)
        folder=Path(self.tmp.name)/"episodes/scene_17";steps=[json.loads(p.read_text()) for p in sorted(folder.glob("steps/*/step.json"))]
        self.assertEqual(self.env.actions,[1,1,0]);self.assertEqual(summary["episodes_completed"],1)
        self.assertEqual([s["call_id"] for s in steps],["call_0000","call_0000","call_0001"])
        self.assertEqual([s["action_index_in_call"] for s in steps],[0,1,0]);self.assertEqual(steps[1]["calls"],[])
        call=json.loads((folder/"steps/step_002/calls/call_0001/call.json").read_text())
        self.assertEqual(call["input_history"],["TURN_RIGHT"]);self.assertEqual([i["source_step"] for i in call["images"]],[0,2])
        self.assertNotIn("PRIVATE NOTE",json.dumps(payloads))
        self.assertFalse((folder/"episode_summary.json").exists());self.assertFalse(list(folder.glob("**/turn")))
        self.assertFalse(list(folder.glob("**/frame.jpg")));self.assertTrue((self.controller.web_folder/"final_frame.jpg").exists())
        self.assertTrue((folder/"steps/step_002/after_observation.jpg").exists())
        report_root=Path(self.tmp.name).parent/(Path(self.tmp.name).name+"-reports");self.addCleanup(shutil.rmtree,report_root,True)
        report=build_report(self.tmp.name,report_root);self.assertEqual(json.loads((report/"report.json").read_text())["plugin"],"manual")
        before=fingerprint(self.tmp.name);(self.controller.web_folder/"preview.json").write_text("temporary")
        self.assertEqual(before,fingerprint(self.tmp.name));self.assertNotIn("web/",json.dumps(before))
        shutil.rmtree(Path(self.tmp.name)/"web");self.assertEqual(before,fingerprint(self.tmp.name))

    def test_stop_waiting_has_no_fake_call(self):
        def stop(state):self.controller.request_stop(state["request_id"],"stop");return False
        _,summary,payloads=self.run_episode([["MOVE_FORWARD"]],before_submit=stop)
        folder=Path(self.tmp.name)/"episodes/scene_17";step=json.loads((folder/"steps/step_000/step.json").read_text())
        self.assertEqual(payloads,[]);self.assertEqual(self.env.actions,[0]);self.assertEqual(summary["episodes_completed"],1)
        self.assertEqual(step["action_source"],"manual");self.assertIsNone(step["call_id"])
        self.assertEqual(json.loads((folder/"conversations.json").read_text()),[])

    def test_stop_during_api_retains_unused_plan(self):
        _,summary,calls=self.run_episode([["MOVE_FORWARD","MOVE_FORWARD"]],during_call=lambda:self.controller.request_stop(self.controller.snapshot()["request_id"]))
        folder=Path(self.tmp.name)/"episodes/scene_17";call=json.loads((folder/"steps/step_000/calls/call_0000/call.json").read_text())
        self.assertEqual(self.env.actions,[0]);self.assertEqual(len(calls),1);self.assertEqual(call["actions"],["MOVE_FORWARD","MOVE_FORWARD"])
        step=json.loads((folder/"steps/step_000/step.json").read_text());self.assertIsNone(step["call_id"]);self.assertEqual(step["calls"],["call_0000"])
        self.assertEqual(summary["episodes_completed"],1)

    def test_stop_between_actions_discards_second_movement(self):
        original=self.controller.action_executed
        def action(action,total):
            original(action,total)
            if total==1:self.controller.request_stop(self.controller.snapshot()["request_id"])
        self.controller.action_executed=action
        _,_,calls=self.run_episode([["MOVE_FORWARD","MOVE_FORWARD"]]);self.assertEqual(self.env.actions,[1,0]);self.assertEqual(len(calls),1)

    def test_budget_legacy_format_guard_and_completed_noop(self):
        _,_,calls=self.run_episode([["MOVE_FORWARD","MOVE_FORWARD"]])
        self.assertEqual(len(calls),50);self.assertEqual(len(self.env.actions),101);self.assertEqual(self.controller.state["result"]["termination_source"],"step_limit")
        self.assertEqual(self.controller.state["result"]["manual_context_edited_rounds"],0)
        evaluator=self.evaluator();evaluator.args.record_format="legacy"
        before=(Path(self.tmp.name)/"meta.json").read_bytes()
        with self.assertRaisesRegex(ValueError,"混合续跑"):evaluator.eval_action()
        self.assertEqual(before,(Path(self.tmp.name)/"meta.json").read_bytes())
        evaluator=self.evaluator()
        evaluator.config_env=lambda:(_ for _ in ()).throw(AssertionError("completed run must not load Habitat"))
        self.assertEqual(evaluator.eval_action()["episodes_completed"],1)
        self.assertEqual(len((Path(self.tmp.name)/"launches.jsonl").read_text().splitlines()),2)

    def test_late_stop_request_cannot_relabel_executed_model_stop(self):
        original=self.controller.action_executed
        def action(action,total):
            original(action,total)
            if action=="STOP":self.controller.request_stop(self.controller.snapshot()["request_id"])
        self.controller.action_executed=action
        self.run_episode([["STOP"]])
        self.assertEqual(self.controller.state["result"]["termination_source"],"model_stop")
        folder=Path(self.tmp.name)/"episodes/scene_17"
        self.assertTrue((folder/"interventions/stop.json").exists())
        self.assertEqual(json.loads((folder/"steps/step_000/step.json").read_text())["action_source"],"model")

    def test_invalid_reply_retry_archives_interventions(self):
        _,summary,_=self.run_episode([[]]);self.assertEqual(summary["episodes_pending"],1)
        type(self).env=FakeV2Env();self.controller=StudioController("v2_context",self.tmp.name)
        _,summary,_=self.run_episode([["STOP"]]);self.assertEqual(summary["episodes_completed"],1)
        self.assertEqual(len(list((Path(self.tmp.name)/"attempts").glob("*/*/*/interventions/edits.jsonl"))),1)

    def test_interrupt_preserves_pending_evidence(self):
        evaluator=self.evaluator();errors=[]
        def run():
            try:evaluator.eval_action()
            except BaseException as error:errors.append(error)
        thread=threading.Thread(target=run,daemon=True);thread.start();legacy.waiting(self.controller)
        self.controller.abort();thread.join(3);self.assertFalse(thread.is_alive());self.assertIsInstance(errors[0],ManualAbort)
        self.assertEqual(self.env.actions,[]);folder=Path(self.tmp.name)/"episodes/scene_17"
        self.assertEqual(json.loads((folder/"episode.json").read_text())["execution_status"],"interrupted")
        self.assertTrue((folder/"interventions/interruption.json").exists());self.assertTrue(self.env.closed)


if __name__=="__main__":unittest.main()
