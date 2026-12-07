from .hosts import render_invoke

GUARD = "Run only the named playbook. Do not invoke /nstack, /gstack, /autoplan, or unqualified poteto-mode inside this step."


def render(entry, host, paths, stop_before=()):
    if entry["provider"] != "pstack" or entry["orchestrator"]:
        raise ValueError("Only named pstack entries may be invoked")
    if host == "codex":
        return {"status": "degraded", "invoke": "Do this step directly as builtin work.", "brief": "Done criteria: " + "; ".join(entry["done_when"])}
    invoke = render_invoke(entry, host, paths)
    if host == "claude" and ("<installed" in invoke or not paths.get("poteto_mode")):
        raise ValueError("pstack paths were not detected")
    return {"status": "available", "invoke": invoke, "brief": GUARD + " Stop before " + ", ".join(stop_before) + " unless approved."}
