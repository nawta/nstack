import argparse
import json
import sys
from pathlib import Path

from . import budget, config, policy, reading, registry, research, router, state
from .paths import home as default_home


class RedactingArgumentParser(argparse.ArgumentParser):
    def _print_message(self, message, file=None):
        if message:
            from .adapters.gbrain import redact
            super()._print_message(redact(message), file)


def parser():
    p=RedactingArgumentParser(prog="nstack")
    sub=p.add_subparsers(dest="command",required=True)
    def js(x): x.add_argument("--json",action="store_true")
    q=sub.add_parser("plan");q.add_argument("request");q.add_argument("--type");q.add_argument("--reading",metavar="JSON|@FILE",help="what the user asked for, as a writing type needs it; leave it out to print the form for the type");q.add_argument("--profile");q.add_argument("--host",choices=registry.HOSTS,default="claude");q.add_argument("--child-of");q.add_argument("--step");q.add_argument("--supersedes",metavar="TASK",help="close this task for good and save the new plan in its place");q.add_argument("--no-save",action="store_true");js(q)
    q=sub.add_parser("classify");q.add_argument("request");js(q)
    for name in ("status","show","resume","checkpoint","close","reopen"):
        q=sub.add_parser(name)
        if name!="status":q.add_argument("task")
        if name=="checkpoint":q.add_argument("--label")
        if name in ("close","reopen"):q.add_argument("--reason",required=True)
        js(q)
    q=sub.add_parser("state");ss=q.add_subparsers(dest="action",required=True)
    for name in ("get","set","append","summary"):
        z=ss.add_parser(name);z.add_argument("task")
        if name in ("get","set","append"):z.add_argument("path")
        if name in ("set","append"):z.add_argument("value")
        if name=="append":z.add_argument("--step")
        js(z)
    q=sub.add_parser("step");ss=q.add_subparsers(dest="action",required=True)
    for name in ("start","done","fail","skip"):
        z=ss.add_parser(name);z.add_argument("task");z.add_argument("step");z.add_argument("--note");js(z)
        if name=="start":z.add_argument("--force",action="store_true")
        if name=="done":z.add_argument("--no-changes",action="store_true");z.add_argument("--unverified",action="store_true")
    q=sub.add_parser("approve");q.add_argument("task");q.add_argument("action",choices=policy.ACTIONS);q.add_argument("--by",required=True,help="who said yes; paid_api takes only 'user'");q.add_argument("--note");js(q)
    q=sub.add_parser("gate");ss=q.add_subparsers(dest="action",required=True);z=ss.add_parser("check");z.add_argument("task");z.add_argument("step");js(z)
    q=sub.add_parser("budget");ss=q.add_subparsers(dest="action",required=True)
    z=ss.add_parser("record");z.add_argument("task");z.add_argument("values",nargs="+");js(z)
    z=ss.add_parser("check");z.add_argument("task");js(z)
    q=sub.add_parser("registry");ss=q.add_subparsers(dest="action",required=True)
    z=ss.add_parser("list");z.add_argument("--provider");js(z)
    z=ss.add_parser("show");z.add_argument("id");js(z)
    z=ss.add_parser("validate");js(z)
    for name in ("install", "uninstall"):
        q=sub.add_parser(name)
        q.add_argument("--host", choices=("claude", "codex", "both"), required=True)
        q.add_argument("--scope", choices=("user", "project"), required=True)
        q.add_argument("--project-dir")
        q.add_argument("--home")
        q.add_argument("--dry-run", action="store_true")
        if name == "install":q.add_argument("--link-cli", action="store_true")
        js(q)
    q=sub.add_parser("doctor");q.add_argument("--home");q.add_argument("--project-dir");js(q)
    q=sub.add_parser("memory");ss=q.add_subparsers(dest="action",required=True)
    z=ss.add_parser("status");js(z)
    z=ss.add_parser("recall");z.add_argument("task",nargs="?");z.add_argument("query");z.add_argument("--no-task",action="store_true");z.add_argument("--limit",type=int,default=5);js(z)
    z=ss.add_parser("propose",description="Use --origin tool_output for text copied from documents, issues, web pages or logs.");z.add_argument("task");z.add_argument("--kind",choices=("finding","experiment","decision","lesson"),required=True);z.add_argument("--title",required=True);body=z.add_mutually_exclusive_group(required=True);body.add_argument("--body-file");body.add_argument("--body");z.add_argument("--source",required=True);z.add_argument("--origin",choices=("user_said","tool_output","inferred"),default="inferred");js(z)
    z=ss.add_parser("approve",description="Run only after the human explicitly says yes.");z.add_argument("task");z.add_argument("candidate");z.add_argument("--by",choices=("user",),required=True);js(z)
    z=ss.add_parser("commit");z.add_argument("task");z.add_argument("candidate");z.add_argument("--update",action="store_true");z.add_argument("--reason");js(z)
    z=ss.add_parser("forget",description="Soft delete; recovery is available for 72 hours.");z.add_argument("slug");z.add_argument("--approve-by",choices=("user",),required=True);z.add_argument("--reason",required=True);js(z)
    q=sub.add_parser("research");ss=q.add_subparsers(dest="action",required=True)
    for name in ("init","validate","freeze","verify-frozen","trial","confirm","summary","repro"):
        z=ss.add_parser(name);z.add_argument("task");js(z)
        if name=="init":z.add_argument("--dir")
        if name=="freeze":z.add_argument("--refreeze",action="store_true");z.add_argument("--reason")
        if name=="trial":
            z.add_argument("--hypothesis",required=True);z.add_argument("--phase",choices=("exploratory","confirmatory"),required=True)
            z.add_argument("--split",required=True);z.add_argument("--metric",type=float,required=True)
            z.add_argument("--seed",type=int);z.add_argument("--status",choices=("keep","discard","crash"),default="keep")
            z.add_argument("--commit");z.add_argument("--note")
        if name=="confirm":z.add_argument("--metric",type=float,required=True);z.add_argument("--seed",type=int,action="append")
        if name=="repro":z.add_argument("--commands-file");z.add_argument("--config-glob")
        if name=="summary":z.add_argument("--all-generations",action="store_true")
    q=sub.add_parser("parallel");ss=q.add_subparsers(dest="action",required=True)
    z=ss.add_parser("waves");z.add_argument("task");z.add_argument("--files-json");js(z)
    q=sub.add_parser("worktree");ss=q.add_subparsers(dest="action",required=True)
    for name in ("add","list","remove"):
        z=ss.add_parser(name);z.add_argument("task");js(z)
        if name!="list":z.add_argument("step")
        if name=="add":z.add_argument("--base")
    q=sub.add_parser("lock");ss=q.add_subparsers(dest="action",required=True)
    for name in ("acquire","release","status"):
        z=ss.add_parser(name);js(z)
        if name!="status":z.add_argument("name")
        if name=="acquire":z.add_argument("--timeout",type=float,default=0);z.add_argument("--task")
    q=sub.add_parser("retro");q.add_argument("--since",type=int,default=30);q.add_argument("--write",action="store_true");js(q)
    return p


def _emit(value,as_json=False):
    from .adapters.gbrain import redact
    value = redact(value)
    if as_json:print(json.dumps(value,ensure_ascii=False,indent=2));return
    if isinstance(value,dict):
        for key,item in value.items():
            if isinstance(item,(dict,list)): print(f"{key}: {json.dumps(item,ensure_ascii=False)}")
            else:print(f"{key}: {item}")
    elif isinstance(value,list):
        for item in value:print(json.dumps(item,ensure_ascii=False) if isinstance(item,(dict,list)) else item)
    else:print(value)


def run(args):
    cmd=args.command
    if cmd=="classify":
        from .classify import classify
        return classify(args.request),0
    if cmd=="plan":
        if bool(args.child_of)!=bool(args.step):raise ValueError("--child-of and --step must be used together")
        parent=None
        if args.supersedes:
            state.get(args.supersedes)
            if args.supersedes==args.child_of:raise ValueError("--supersedes cannot replace the parent of the new task")
        if args.child_of:
            parent=state.get(args.child_of)
            policy.check_lineage(parent,args.step,[state.get(x["task_id"]) for x in state.list_tasks() if x["status"] in ("active","blocked") and x["task_id"]!=args.supersedes])
        plan=router.build_plan(args.request,args.profile,host=args.host,overrides={"type":args.type,"reading":None if args.reading is None else reading.load(args.reading)})
        if any(isinstance(w,dict) and "policy_conflicts" in w for w in plan["warnings"]):return plan,2
        if args.no_save:return plan,0
        others=[x for x in state.planned_before(plan,args.request) if x not in (args.supersedes,args.child_of)]
        if others:raise policy.PolicyConflict(f"Task {others[0]} for the same request can still run. Add --supersedes {others[0]} to replace it with this plan")
        if args.supersedes:
            # The old task closes first. If the new one cannot be saved after that, neither can run, instead of both.
            state.supersede(args.supersedes);plan["supersedes"]=args.supersedes
        created=state.create_child(plan,args.request,args.child_of,args.step) if args.child_of else state.create(plan,args.request)
        created["resource_budget"]["limits"]=config.load(args.profile)["budget"]
        created["resource_budget"]["unmeasured"]=[key for key,limit_key in budget.KEYS.items() if key in ("gpu_hours","api_usd","tokens") and created["resource_budget"]["limits"].get(limit_key,0)>0]
        state.mutate(created["task_id"],lambda x:x["resource_budget"].update(created["resource_budget"]),"budget_initialized")
        settings=config.load(args.profile)
        for action in ("push","merge","deploy"):
            if settings["execution"].get("auto_"+action):
                state.approve(created["task_id"],action,"config",f"execution.auto_{action}=true")
        plan["task_id"]=created["task_id"]
        return plan,0
    if cmd=="status":return state.list_tasks(config.load()["execution"]["stale_task_hours"]),0
    if cmd=="show":return state.get(args.task),0
    if cmd=="resume":return state.summary(args.task),0
    if cmd=="checkpoint":return {"path":state.checkpoint(args.task,args.label)},0
    if cmd=="close":return state.close(args.task,args.reason),0
    if cmd=="reopen":return state.reopen(args.task,args.reason),0
    if cmd=="state":
        if args.action=="summary":return state.summary(args.task),0
        if args.action=="get":return state.dotted_get(state.get(args.task),args.path),0
        value=json.loads(args.value)
        return state.dotted_update(args.task,args.path,value,args.action=="append",step=getattr(args,"step",None)),0
    if cmd=="step":return state.step_transition(args.task,args.action,args.step,args.note,no_changes=getattr(args,"no_changes",False),unverified=getattr(args,"unverified",False),force=getattr(args,"force",False)),0
    if cmd=="approve":return state.approve(args.task,args.action,args.by,args.note),0
    if cmd=="gate":
        def check(item):
            missing = policy.gate_check(item,args.step)
            if item["status"] == "active" and missing:
                item.update(status="blocked",block_reason={"kind":"gate","step":args.step})
            elif item["status"] == "blocked" and item.get("block_reason") == {"kind":"gate","step":args.step} and not missing:
                item.update(status="active",block_reason=None)
            return missing
        missing=state.mutate(args.task,check,"gate_checked",args.step)
        return {"approved":not missing,"missing":missing},3 if missing else 0
    if cmd=="budget":
        if args.action=="record":
            values={}
            for part in args.values:
                key,sep,value=part.partition("=")
                if not sep:raise ValueError(f"Expected key=value: {part}")
                values[key]=float(value)
            return budget.record(args.task,values),0
        result=budget.check(args.task)
        if result["exceeded"]:
            def block(s):
                if s["status"] != "closed": s.update(status="blocked",block_reason={"kind":"budget","step":s.get("current_phase")})
            state.mutate(args.task,block,"budget_exceeded",data={"exceeded":result["exceeded"]})
            state.checkpoint(args.task,"budget exceeded")
        return result,4 if result["exceeded"] else 0
    if cmd=="registry":
        if args.action=="validate":return registry.validate(),0
        if args.action=="list":return registry.query(provider=args.provider),0
        result=registry.by_id(args.id)
        if not result:raise ValueError(f"Unknown registry id: {args.id}")
        return result,0
    if cmd in ("install", "uninstall", "doctor"):
        from . import install
        home=args.home or default_home()
        if cmd=="doctor":
            result=install.doctor(home,args.project_dir)
            return result,0 if result["config_validation"]["valid"] else 1
        if cmd=="install":return install.install(args.host,args.scope,home,args.project_dir,args.dry_run,args.link_cli),0
        return install.uninstall(args.host,args.scope,home,args.project_dir,args.dry_run),0
    if cmd=="memory":
        from .adapters import gbrain
        if args.action=="status":return gbrain.health(),0
        if args.action=="recall":
            if args.no_task:
                query=" ".join(x for x in (args.task,args.query) if x)
                return gbrain.recall(query,args.limit),0
            if not args.task:raise ValueError("recall requires TASK or --no-task")
            return gbrain.recall(args.query,args.limit,args.task),0
        if args.action=="propose":
            body=Path(args.body_file).read_text() if args.body_file else args.body
            return gbrain.propose(args.task,args.kind,args.title,body,args.source,args.origin),0
        if args.action=="approve":return gbrain.approve(args.task,args.candidate,args.by),0
        if args.action=="commit":return gbrain.commit(args.task,args.candidate,args.update,args.reason),0
        if args.action=="forget":return gbrain.forget(args.slug,args.approve_by,args.reason),0
    if cmd=="research":
        if args.action=="init":return research.init(args.task,args.dir),0
        if args.action=="validate":
            result=research.validate(args.task);return result,0 if result["valid"] else 1
        if args.action=="freeze":return research.freeze(args.task,args.refreeze,args.reason),0
        if args.action=="verify-frozen":return research.verify_frozen(args.task),0
        if args.action=="trial":return research.trial(args.task,args.hypothesis,args.phase,args.split,args.metric,args.seed,args.status,args.commit,args.note)
        if args.action=="confirm":return research.confirm(args.task,args.metric,args.seed),0
        if args.action=="summary":return research.summary(args.task,args.all_generations),0
        if args.action=="repro":return research.repro(args.task,args.commands_file,args.config_glob),0
    if cmd=="parallel":
        from . import parallel
        return parallel.waves(args.task,args.files_json),0
    if cmd=="worktree":
        from . import parallel
        if args.action=="add":return parallel.worktree_add(args.task,args.step,args.base),0
        if args.action=="list":return parallel.worktree_list(args.task),0
        return parallel.worktree_remove(args.task,args.step),0
    if cmd=="lock":
        from . import parallel
        if args.action=="acquire":return parallel.lock_acquire(args.name,args.timeout,args.task),0
        if args.action=="release":return parallel.lock_release(args.name),0
        return parallel.lock_status(),0
    if cmd=="retro":
        from . import retro
        return retro.report(args.since,args.write),0
    raise NotImplementedError(f"Command not implemented: {cmd}")



def main(argv=None):
    args=parser().parse_args(argv)
    try:
        result,code=run(args)
        _emit(result,args.json)
        return code
    except policy.PolicyConflict as error:
        from .adapters.gbrain import redact
        print(f"Policy refusal: {redact(str(error))}",file=sys.stderr);return 2
    except policy.ApprovalRequired as error:
        from .adapters.gbrain import redact
        print(f"nstack: {redact(str(error))}",file=sys.stderr);return 3
    except research.ResearchError as error:
        from .adapters.gbrain import redact
        print(f"nstack: {redact(str(error))}",file=sys.stderr);return error.code
    except (state.EvidenceError, state.StepDependencyError) as error:
        from .adapters.gbrain import redact
        print(f"nstack: {redact(str(error))}",file=sys.stderr);return 2
    except (ValueError,KeyError,FileNotFoundError,NotImplementedError,json.JSONDecodeError) as error:
        from .adapters.gbrain import redact
        print(f"nstack: {redact(str(error))}",file=sys.stderr);return 1


if __name__=="__main__":sys.exit(main())
