import re
import tomllib

from .paths import repo_root

TYPES = ("product-development", "feature", "bug-fix", "performance", "autonomous", "refactoring", "research", "investigation", "review-only")
FLAGS = {
    "touches_ui": r"\b(ui|frontend|css|ios|page)\b|画面",
    "needs_measurement": r"\b(speed|latency|benchmark|accuracy)\b|速度|高速|精度",
    "unattended": r"\b(overnight|autonomous|while i sleep)\b|自律|寝",
    "paper": r"\b(paper|submission)\b|論文|投稿",
    "has_spec": r"\b(issue|spec)\b|仕様",
}


def classify(request, override=None):
    if override and override not in TYPES:
        raise ValueError(f"Unknown task type: {override}")
    rules = tomllib.loads((repo_root() / "config/routing.toml").read_text())["rules"]
    scores = {name: 0 for name in TYPES}
    matched = []
    for rule in rules:
        hits = [p for p in rule["patterns"] if re.search(p, request, re.I)]
        if hits:
            scores[rule["type"]] += rule["weight"] * len(hits)
            matched.append({"type": rule["type"], "patterns": hits, "weight": rule["weight"]})
    flags = {key: bool(re.search(pattern, request, re.I)) for key, pattern in FLAGS.items()}
    ranked = sorted(scores.values(), reverse=True)
    selected = override or max(TYPES, key=lambda name: scores[name])
    if override:
        confidence = "override"
    elif ranked[0] == 0:
        selected = "investigation"
        confidence = "none"
    elif ranked[0] == ranked[1] or ranked[0] - ranked[1] <= 2:
        confidence = "low"
    else:
        confidence = "high"
    risk = "high" if selected == "autonomous" or re.search(r"auth|payment|migration|delete|production|本番|認証", request, re.I) else "low" if selected in ("investigation", "review-only") else "medium"
    size = "large" if len(request) > 600 or (flags["unattended"] and selected != "investigation") else "small" if len(request) < 80 else "medium"
    return {"task_type": selected, "confidence": confidence, "risk": risk, "size": size, "flags": flags, "matched_rules": matched}
