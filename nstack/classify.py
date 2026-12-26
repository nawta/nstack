import re
import tomllib
import unicodedata

from . import registry
from .adapters import wstack
from .paths import repo_root

WRITING_TYPES = ("paper-draft", "paper-review", "paper-figures", "paper-revision", "prose-polish")
TYPES = ("product-development", "feature", "bug-fix", "performance", "autonomous", "refactoring", "research", "investigation", "review-only", *WRITING_TYPES)
ASCII_WORDS = re.I | re.A
FLAGS = {
    "touches_ui": r"\b(ui|frontend|css|ios|page)\b|画面",
    "needs_measurement": r"\b(speed|latency|benchmark|accuracy)\b|速度|高速|精度",
    "unattended": r"\b(overnight|autonomous|while i sleep)\b|自律|寝",
    "paper": r"\b(paper|submission)\b|論文|投稿",
    "has_spec": r"\b(issue|spec)\b|仕様",
}


def _routing():
    """Load config/routing.toml with every {{term}} written out. A term may use the terms above it."""
    routing = tomllib.loads((repo_root() / "config/routing.toml").read_text())
    terms = {"writing_skills": wstack.spelled(wstack.upstreams()),
             "prose_skills": wstack.spelled({s["upstream"] for s in registry.query("prose_polish", "wstack") if s["kind"] == "skill"})}

    def expand(pattern):
        return re.sub(r"\{\{(\w+)\}\}", lambda match: terms[match[1]], pattern)

    for name, pattern in routing.get("terms", {}).items():
        terms[name] = expand(pattern)
    for rule in routing["rules"]:
        rule["unless"] = [expand(pattern) for pattern in rule.get("unless", [])]
        # The report shows a pattern as it is written in the file.
        rule["patterns"] = {pattern: expand(pattern) for pattern in rule["patterns"]}
    for table in ("refusals", "writing_flags", "writing_facts"):
        routing[table] = {name: [expand(pattern) for pattern in ([value] if isinstance(value, str) else value)] for name, value in routing[table].items()}
    return routing


def _split(request, refusals):
    refused = []
    asked = re.sub("|".join(pattern for patterns in refusals.values() for pattern in patterns), lambda match: refused.append(match[0]) or " ", request, flags=ASCII_WORDS)
    return asked, refused


def split(request):
    """The text of a request without the parts that rule something out, and a list of those parts."""
    return _split(_plain(request), _routing()["refusals"])


def _plain(request):
    """Full-width letters, digits and spaces as ASCII, which is what the writing patterns are written for."""
    return unicodedata.normalize("NFKC", request)


def _flags(table, text):
    return {name: any(re.search(pattern, text, ASCII_WORDS) for pattern in patterns) for name, patterns in table.items()}


def classify(request, override=None):
    if override and override not in TYPES:
        raise ValueError(f"Unknown task type: {override}")
    routing = _routing()
    whole = _plain(request)
    asked, _ = _split(whole, routing["refusals"])
    scores = {name: 0 for name in TYPES}
    matched = []
    for rule in routing["rules"]:
        text, mode = (asked, ASCII_WORDS) if rule["type"] in WRITING_TYPES else (request, re.I)
        hits = [source for source, pattern in rule["patterns"].items() if re.search(pattern, text, mode)]
        if hits and not any(re.search(p, text, mode) for p in rule["unless"]):
            scores[rule["type"]] += rule["weight"] * (1 if rule.get("once") else len(hits))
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
    if selected in WRITING_TYPES:
        flags.update({**_flags(routing["writing_flags"], asked), **_flags(routing["writing_facts"], whole)})
        # Every type but prose-polish works on a manuscript, whether or not the request says so.
        flags["manuscript"] = flags["manuscript"] or selected != "prose-polish"
        risk = "low" if selected == "paper-review" else "medium"
    else:
        risk = "high" if selected == "autonomous" or re.search(r"auth|payment|migration|delete|production|本番|認証", request, re.I) else "low" if selected in ("investigation", "review-only") else "medium"
    size = "large" if len(request) > 600 or (flags["unattended"] and selected != "investigation") else "small" if len(request) < 80 else "medium"
    return {"task_type": selected, "confidence": confidence, "risk": risk, "size": size, "flags": flags, "matched_rules": matched}
