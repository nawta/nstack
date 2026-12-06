from .hosts import render_invoke


def invoke(entry, host):
    if entry["provider"] != "gstack" or entry["orchestrator"]:
        raise ValueError("Only gstack leaf skills may be invoked")
    return render_invoke(entry, host)
