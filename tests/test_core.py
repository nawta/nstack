import copy
import json
import multiprocessing
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import budget, classify, config, policy, registry, router, state

ROOT=Path(__file__).resolve().parents[1]


def append_worker(root, task_id):
    for i in range(25):
        state.dotted_update(task_id,"test_results",{"pid":os.getpid(),"i":i},append=True,root=root)


class TempCase(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env=patch.dict(os.environ,{"HOME":self.temp.name,"NSTACK_HOME_OVERRIDE":self.temp.name,"NSTACK_STATE_ROOT":self.temp.name})
        self.env.start();self.addCleanup(self.env.stop)

    def task(self,request="Implement this issue",type=None):
        plan=router.build_plan(request,"engineering",{"providers":{"gstack":True,"pstack":True,"gbrain":True,"rstack":True,"builtin":True}},overrides={"type":type} if type else None)
        item=state.create(plan,request,root=self.temp.name)
        item["resource_budget"]["limits"]=config.load("engineering",Path(self.temp.name))["budget"]
        state.mutate(item["task_id"],lambda x:x["resource_budget"].update(item["resource_budget"]),root=self.temp.name)
        return item


class ClassifierTests(TempCase):
    def test_examples(self):
        cases={"このIssueを実装して。":"feature","このモデルの推論速度を改善して。精度は現在のモデルと同等以上に維持して。":"performance","この研究アイデアの新規性を確認して、実験計画を立て、実装と評価まで進めて。":"research","ログイン後に画面が真っ白になるバグを直して":"bug-fix","Refactor the payment module to remove the legacy adapter":"refactoring","Build a new product for tracking lab experiments from scratch":"product-development","Implement this overnight without me, land the stack":"autonomous","How does the cache invalidation work?":"investigation","Review my diff":"review-only"}
        for request,expected in cases.items():
            with self.subTest(request=request):self.assertEqual(classify.classify(request)["task_type"],expected)
    def test_flags_and_override(self):
        item=classify.classify("Review a payment UI paper spec", "feature")
        self.assertEqual(item["task_type"],"feature")
        self.assertEqual(item["risk"],"high")
        self.assertTrue(item["flags"]["touches_ui"])
        self.assertTrue(item["flags"]["paper"])
        self.assertTrue(item["flags"]["has_spec"])


class RouterTests(TempCase):
    def test_matrix(self):
        avail={"all":{"gstack":True,"pstack":True,"gbrain":True,"rstack":True,"builtin":True},"none":{"gstack":False,"pstack":False,"gbrain":False,"rstack":False,"builtin":True},"gstack-only":{"gstack":True,"pstack":False,"gbrain":False,"rstack":False,"builtin":True},"pstack-only":{"gstack":False,"pstack":True,"gbrain":False,"rstack":False,"builtin":True}}
        for kind in (*classify.TYPES, "kaggle-survey"):
            for profile in ("minimal","product","engineering","research","autonomous"):
                for name,providers in avail.items():
                    for host in ("claude","codex"):
                        with self.subTest(kind=kind,profile=profile,availability=name,host=host):
                            plan=router.build_plan("Implement a small change",profile,{"providers":providers},host,{"type":kind,"state_root":Path(self.temp.name)})
                            self.assertFalse(policy.check_conflicts(plan),plan["warnings"])
                            self.assertTrue(all(not registry.by_id(s["owner"])["orchestrator"] for s in plan["steps"] if s["owner"]))
    def test_bug_fix_scope(self):
        plan=router.build_plan("Fix login bug",overrides={"type":"bug-fix","state_root":Path(self.temp.name)})
        self.assertFalse({"product_discovery","architecture_review","design_review"} & {s["capability"] for s in plan["steps"]})
    def test_codex_pstack_fallback(self):
        plan=router.build_plan("Implement issue",availability={"providers":{"pstack":True,"builtin":True}},host="codex",overrides={"type":"feature","state_root":Path(self.temp.name)})
        step=next(s for s in plan["steps"] if s["id"]=="implement")
        self.assertEqual(step["owner"],"builtin.implement")
        self.assertEqual(step["status"],"degraded")
        self.assertTrue(step["fallback_used"])
    def test_minimal_review_skipped(self):
        plan=router.build_plan("Implement payment change",profile="minimal",overrides={"type":"feature","state_root":Path(self.temp.name)})
        self.assertEqual(next(s for s in plan["steps"] if s["id"]=="independent_review")["status"],"skipped")


class PolicyTests(TempCase):
    def test_conflict_and_stop_exemption(self):
        a={"id":"a","capability":"implementation","owner":"pstack.playbook.feature","status":"available","stop_before":["open_pr","push"]}
        b={"id":"b","capability":"open_pr","owner":"gstack.ship","status":"available","stop_before":["commit"]}
        plan={"steps":[a,b]}
        self.assertFalse(policy.check_conflicts(plan))
        b["stop_before"]=[]
        self.assertIn("commit",[x["capability"] for x in policy.check_conflicts(plan)])
    def test_lineage(self):
        top=self.task();child=copy.deepcopy(top);child["task_id"]="20261206-000000-abcdef";child["parent_task"]=top["task_id"];child["parent_step"]="implement";child["orchestrator_depth"]=1
        policy.check_lineage(top,"implement",[])
        with self.assertRaises(policy.PolicyConflict):policy.check_lineage(child,"implement",[])
        with self.assertRaises(policy.PolicyConflict):policy.check_lineage(top,"implement",[child])
        other=self.task();self.assertEqual(other["orchestrator_depth"],0)
    def test_protected(self):
        old=config.load(root=Path(self.temp.name));new=copy.deepcopy(old)
        new["execution"]["auto_push"]=True;new["budget"]["max_tokens"]=10;new["verification"]["require_tests"]=False
        self.assertEqual({v["key"] for v in policy.check_proposal(old,new)},{"execution.auto_push","budget.max_tokens","verification.require_tests"})
    def test_gate_exit(self):
        item=self.task()
        step=next(s["id"] for s in item["selected_skills"] if "push" in s["gates"])
        cmd=[sys.executable,"-m","nstack.cli","gate","check",item["task_id"],step,"--json"]
        env=os.environ.copy();env["PYTHONDONTWRITEBYTECODE"]="1"
        self.assertEqual(subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True).returncode,3)
        state.approve(item["task_id"],"push","user",root=self.temp.name)
        state.approve(item["task_id"],"open_pr","user",root=self.temp.name)
        self.assertEqual(subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True).returncode,0)


class StateTests(TempCase):
    def test_concurrent_appends(self):
        item=self.task();procs=[multiprocessing.Process(target=append_worker,args=(self.temp.name,item["task_id"])) for _ in range(4)]
        for proc in procs:proc.start()
        for proc in procs:proc.join(15);self.assertEqual(proc.exitcode,0)
        self.assertEqual(len(state.get(item["task_id"],self.temp.name)["test_results"]),100)
        json.loads((state.task_dir(item["task_id"],self.temp.name)/"state.json").read_text())
    def test_failure_checkpoint_and_resume(self):
        item=self.task();tid=item["task_id"]
        state.step_transition(tid,"start","implement",note="fixture bypasses recall",force=True,root=self.temp.name)
        state.step_transition(tid,"fail","implement",root=self.temp.name)
        state.step_transition(tid,"start","implement",note="fixture bypasses recall",force=True,root=self.temp.name)
        result=state.step_transition(tid,"fail","implement",root=self.temp.name)
        self.assertEqual(result["status"],"blocked")
        self.assertTrue(state.summary(tid,self.temp.name)["last_checkpoint"])
    def test_stale(self):
        item=self.task();tid=item["task_id"]
        path=state.task_dir(tid,self.temp.name)/"events.jsonl"
        events=[json.loads(x) for x in path.read_text().splitlines()]
        events[-1]["ts"]="2020-01-01T00:00:00+00:00"
        path.write_text("\n".join(json.dumps(x) for x in events)+"\n")
        self.assertTrue(state.list_tasks(24,self.temp.name)[0]["stale"])
    def test_budget_exit(self):
        item=self.task();tid=item["task_id"]
        state.mutate(tid,lambda s:s["resource_budget"]["limits"].update(max_tokens=5),root=self.temp.name)
        budget.record(tid,{"tokens":6},self.temp.name)
        cmd=[sys.executable,"-m","nstack.cli","budget","check",tid,"--json"]
        self.assertEqual(subprocess.run(cmd,cwd=ROOT,env=os.environ.copy(),capture_output=True).returncode,4)


class RegistryTests(TempCase):
    def test_profiles_keep_publication_manual(self):
        for profile in ("minimal","product","engineering","research","autonomous"):
            with self.subTest(profile=profile):
                execution=config.load(profile,Path(self.temp.name))["execution"]
                self.assertFalse(execution["auto_push"])
                self.assertFalse(execution["auto_merge"])
                self.assertFalse(execution["auto_deploy"])
        project=Path(self.temp.name)/"config.toml"
        project.write_text('[unknown]\nvalue = 1\n')
        with self.assertRaises(ValueError):config.load(root=Path(self.temp.name))

    def test_registry_and_cli(self):
        self.assertTrue(registry.validate()["valid"])
        cmd=[sys.executable,str(ROOT/"bin/nstack"),"plan","Implement this issue","--json"]
        completed=subprocess.run(cmd,cwd=ROOT,env=os.environ.copy(),capture_output=True,text=True)
        self.assertEqual(completed.returncode,0,completed.stderr)
        self.assertIn("task_id",json.loads(completed.stdout))


if __name__=="__main__":unittest.main()
