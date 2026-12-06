import argparse
import json
import sys

from . import budget, config, policy, registry, router, state


def parser():
    p=argparse.ArgumentParser(prog="nstack")
    sub=p.add_subparsers(dest="command",required=True)
    def js(x): x.add_argument("--json",action="store_true")
    q=sub.add_parser("plan");q.add_argument("request");q.add_argument("--type");q.add_argument("--profile");q.add_argument("--host",choices=registry.HOSTS,default="claude");q.add_argument("--child-of");q.add_argument("--step");q.add_argument("--no-save",action="store_true");js(q)
    q=sub.add_parser("classify");q.add_argument("request");js(q)
    for name in ("status","show","resume","checkpoint","close"):
        q=sub.add_parser(name)
        if name!="status":q.add_argument("task")
        if name=="checkpoint":q.add_argument("--label")
        if name=="close":q.add_argument("--reason",required=True)
        js(q)
    q=sub.add_parser("state");ss=q.add_subparsers(dest="action",required=True)
    for name in ("get","set","append","summary"):
        z=ss.add_parser(name);z.add_argument("task")
        if name in ("get","set","append"):z.add_argument("path")
        if name in ("set","append"):z.add_argument("value")
        js(z)
    q=sub.add_parser("step");ss=q.add_subparsers(dest="action",required=True)
    for name in ("start","done","fail","skip"):
        z=ss.add_parser(name);z.add_argument("task");z.add_argument("step");z.add_argument("--note");js(z)
    q=sub.add_parser("approve");q.add_argument("task");q.add_argument("action",choices=policy.ACTIONS);q.add_argument("--by",required=True);q.add_argument("--note");js(q)
    q=sub.add_parser("gate");ss=q.add_subparsers(dest="action",required=True);z=ss.add_parser("check");z.add_argument("task");z.add_argument("step");js(z)
    q=sub.add_parser("budget");ss=q.add_subparsers(dest="action",required=True)
    z=ss.add_parser("record");z.add_argument("task");z.add_argument("values",nargs="+");js(z)
    z=ss.add_parser("check");z.add_argument("task");js(z)
    q=sub.add_parser("registry");ss=q.add_subparsers(dest="action",required=True)
    z=ss.add_parser("list");z.add_argument("--provider");js(z)
    z=ss.add_parser("show");z.add_argument("id");js(z)
    z=ss.add_parser("validate");js(z)
    return p


def _emit(value,as_json=False):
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
        if args.child_of:
            parent=state.get(args.child_of)
            policy.check_lineage(parent,args.step,[state.get(x["task_id"]) for x in state.list_tasks() if x["status"]=="active"])
        plan=router.build_plan(args.request,args.profile,host=args.host,overrides={"type":args.type})
        if any(isinstance(w,dict) and "policy_conflicts" in w for w in plan["warnings"]):return plan,2
        if args.no_save:return plan,0
        created=state.create(plan,args.request,parent,args.step)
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
    if cmd=="state":
        if args.action=="summary":return state.summary(args.task),0
        if args.action=="get":return state.dotted_get(state.get(args.task),args.path),0
        value=json.loads(args.value)
        return state.dotted_update(args.task,args.path,value,args.action=="append"),0
    if cmd=="step":return state.step_transition(args.task,args.action,args.step,args.note),0
    if cmd=="approve":return state.approve(args.task,args.action,args.by,args.note),0
    if cmd=="gate":
        item=state.get(args.task); missing=policy.gate_check(item,args.step)
        if missing:
            state.mutate(args.task,lambda s:s.update(status="blocked"),"gate_failed",args.step,{"missing":missing})
            state.checkpoint(args.task,"gate failed")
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
            state.mutate(args.task,lambda s:s.update(status="blocked"),"budget_exceeded",data={"exceeded":result["exceeded"]})
            state.checkpoint(args.task,"budget exceeded")
        return result,4 if result["exceeded"] else 0
    if cmd=="registry":
        if args.action=="validate":return registry.validate(),0
        if args.action=="list":return registry.query(provider=args.provider),0
        result=registry.by_id(args.id)
        if not result:raise ValueError(f"Unknown registry id: {args.id}")
        return result,0
    raise NotImplementedError(f"Command not implemented: {cmd}")


def main(argv=None):
    args=parser().parse_args(argv)
    try:
        result,code=run(args)
        _emit(result,args.json)
        return code
    except policy.PolicyConflict as error:
        print(f"Policy refusal: {error}",file=sys.stderr);return 2
    except (ValueError,KeyError,FileNotFoundError,NotImplementedError,json.JSONDecodeError) as error:
        print(f"nstack: {error}",file=sys.stderr);return 1


if __name__=="__main__":sys.exit(main())
