import re
import tomllib

from . import registry
from . import request as requests
from .adapters import wstack
from .paths import repo_root
from .words import DOCUMENT, EDITS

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
    return routing


def _writing_flags(reading, selected, writing, prose_skills):
    asks, forbids = reading["asks"], reading["forbids"]
    edits = [ask for ask in asks if ask["action"] in EDITS and ask["about"] != "software"]
    replies = [ask for ask in asks if ask["about"] == "reply" or ask["about"] == "reviews" and ask["action"] in ("answer", "propose", "write")]
    revise = any(ask["about"] in ("paper", "section", "figure") or ask["about"] == "reviews" and ask["action"] in ("change", "refine") for ask in edits) or any(ask["about"] == "reviews" and ask["action"] in ("answer", "work") and ask["place"] for ask in asks)
    concerns_only = any(ask["about"] == "reviews" for ask in asks) and not replies and not revise
    drafts_reply = any(ask["action"] in ("write", "answer", "propose") for ask in replies)
    manuscript = reading["paper"] or reading["reviews"] or any(ask["about"] in DOCUMENT for ask in asks)
    named = bool(reading["languages"])
    return {
        # What the request gives permission for. A step that would do more is skipped or only reports.
        "edits": bool(edits or revise) and not forbids["edit"],
        "figure_design": any(ask["about"] == "figure" and ask["action"] in (*EDITS, "propose") for ask in asks) and not forbids["design"],
        "revise": revise,
        "reply": not forbids["reply"] and not concerns_only,
        "reply_exists": bool(replies) and not drafts_reply,
        # What it names.
        "manuscript": manuscript or selected != "prose-polish",
        "section_only": bool(writing) and all(ask["about"] in ("section", "prose") for ask in writing) and not reading["figures"],
        "figures": reading["figures"],
        "compare": any(ask["verb"] in ("compare", "比較", "比べ") for ask in asks),
        "peer": any(ask["about"] == "session" for ask in asks),
        "prose_skill_named": reading["polish_with_skill"] or bool(prose_skills & set(reading["names"])),
        # The language of the text. A Japanese request about a paper leaves it open, because the paper may be in English.
        "japanese": "japanese" in reading["languages"] if named else reading["japanese"] and not manuscript,
        "english": "english" in reading["languages"] if named else not reading["japanese"],
    }


def classify(request, override=None, reading=None):
    if override and override not in TYPES:
        raise ValueError(f"Unknown task type: {override}")
    routing, reading = _routing(), reading or requests.read(request)
    asked = reading["asked"]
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
        prose_skills = {skill["upstream"] for skill in registry.query("prose_polish", "wstack") if skill["kind"] == "skill"}
        flags.update(_writing_flags(reading, selected, [ask for ask in reading["asks"] if ask["about"]], prose_skills))
        risk = "low" if selected == "paper-review" else "medium"
    else:
        risk = "high" if selected == "autonomous" or re.search(r"auth|payment|migration|delete|production|本番|認証", request, re.I) else "low" if selected in ("investigation", "review-only") else "medium"
    size = "large" if len(request) > 600 or (flags["unattended"] and selected != "investigation") else "small" if len(request) < 80 else "medium"
    return {"task_type": selected, "confidence": confidence, "risk": risk, "size": size, "flags": flags, "matched_rules": matched}
