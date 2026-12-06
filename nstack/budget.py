from datetime import datetime, timezone

from . import state

KEYS = {"runtime_minutes":"max_runtime_minutes","experiments":"max_experiments","gpu_hours":"max_gpu_hours","api_usd":"max_api_usd","tokens":"max_tokens"}


def record(task_id, values, root=None):
    for key in values:
        if key not in ("gpu_hours","api_usd","tokens","runtime_minutes","experiments"):
            raise ValueError(f"Unknown budget key: {key}")
        if values[key] < 0: raise ValueError(f"Negative budget value: {key}")
    def change(item):
        used=item["resource_budget"]["used"]
        for key,value in values.items(): used[key]=used.get(key,0)+value
    return state.mutate(task_id,change,"budget_record",data=values,root=root)


def check(task_id,root=None):
    item=state.get(task_id,root); b=item["resource_budget"]
    used=b["used"]
    measured={"runtime_minutes":(datetime.now(timezone.utc)-datetime.fromisoformat(item["created_at"])).total_seconds()/60,"experiments":len(item["experiment_results"])}
    measured.update(used)
    limits=b["limits"]
    exceeded=[key for key,limit_key in KEYS.items() if limits.get(limit_key,0)>0 and key in measured and measured[key]>limits[limit_key]]
    unmeasured=[key for key in ("gpu_hours","api_usd","tokens") if limits.get(KEYS[key],0)>0 and key not in measured]
    return {"exceeded":exceeded,"measured":measured,"unmeasured":unmeasured}
