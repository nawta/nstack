import re

from . import registry, words
from . import request as requests
from .words import DOCUMENT, EDITS

WRITING_TYPES = ("paper-draft", "paper-review", "paper-figures", "paper-revision", "prose-polish")
TYPES = ("product-development", "feature", "bug-fix", "performance", "autonomous", "refactoring", "research", "investigation", "review-only", *WRITING_TYPES)
FLAGS = {
    "touches_ui": r"\b(ui|frontend|css|ios|page)\b|画面",
    "needs_measurement": r"\b(speed|latency|benchmark|accuracy)\b|速度|高速|精度",
    "unattended": r"\b(overnight|autonomous|while i sleep)\b|自律|寝",
    "paper": r"\b(paper|submission)\b|論文|投稿",
    "has_spec": r"\b(issue|spec)\b|仕様",
}


def _writing_type(ask, reviews, prose_skills):
    """The writing type that a verb and its object make together, or None. The object decides first."""
    about, action = ask["about"], ask["action"]
    if about in ("reply", "reviews"):
        return "paper-revision"
    if about == "session":
        return "paper-review"
    if action == "work" or action == "tell" and not ask["fault"]:
        return None
    if about == "figure":
        return "paper-figures"
    if about in ("paper", "section"):
        if reviews and action in ("change", "refine", "answer", "propose"):
            return "paper-revision"
        if action == "polish" or action in EDITS and action != "write" and (ask["fluent"] or prose_skills & set(ask["skills"])):
            return "prose-polish"
        return {"review": "paper-review", "report": "paper-review", "tell": "paper-review", "answer": None}.get(action, "paper-draft")
    if about in ("prose", "language"):
        return "prose-polish" if action in ("change", "refine", "polish", "review", "report", "propose") else None
    # A README is a project file, so only a verb about language makes it a writing request.
    return "prose-polish" if action in ("polish", "refine") and about in ("docs", None) or about is None and ask["fluent"] and ask["name"] and action in EDITS else None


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
    routing, reading = words.load().table, reading or requests.read(request)
    scores = {name: 0 for name in TYPES}
    matched = []
    for rule in routing["rules"]:
        hits = [pattern for pattern in rule["patterns"] if re.search(pattern, request, re.I)]
        if hits:
            scores[rule["type"]] += rule["weight"] * len(hits)
            matched.append({"type": rule["type"], "patterns": hits, "weight": rule["weight"]})
    engineering = max(scores.values())
    asks = reading["asks"]
    prose_skills = {skill["upstream"] for skill in registry.query("prose_polish", "wstack") if skill["kind"] == "skill"}
    writing = [(ask, kind) for ask in asks if (kind := _writing_type(ask, reading["reviews"], prose_skills))]
    # A section with no paper around it belongs to the engineering rules when one of them matches, unless the verb is about text.
    writing = [(ask, kind) for ask, kind in writing if ask["sure"] or ask["text_only"] or not engineering]
    if any(ask["about"] == "research" for ask in asks):
        # Research that ends in a paper is a research project.
        writing = []
    for ask, kind in writing:
        # New text counts more than a change, and "list the typos" less than the review that it comes with.
        weight = routing["weights"][kind] + 20 * (kind == "paper-draft" and ask["action"] == "write") - 20 * (kind == "prose-polish" and ask["action"] not in EDITS)
        if weight > scores[kind]:
            scores[kind] = weight
        matched.append({"type": kind, "patterns": [f"{ask['verb']}: {ask['name'] or ask['about']}"], "weight": weight})
    flags = {key: bool(re.search(pattern, request, re.I)) for key, pattern in FLAGS.items()}
    ranked = sorted(scores.values(), reverse=True)
    selected = override or max(TYPES, key=lambda name: scores[name])
    other = [ask for ask in asks if ask not in [ask for ask, _ in writing]]
    software = any(ask["about"] in ("software", "docs") or ask["action"] == "work" and ask["about"] is None and engineering for ask in other)
    sure = any(ask["sure"] or ask["text_only"] and not engineering for ask, kind in writing if kind == selected)
    unclear = bool(writing) and (software or not sure)
    if override:
        confidence = "override"
    elif ranked[0] == 0:
        selected = "investigation"
        confidence = "none"
    elif ranked[0] - ranked[1] <= 2 or unclear or any(ask["about"] is None and ask["name"] for ask, _ in writing) or reading["paper"] and not asks and selected != "investigation":
        confidence = "low"
    else:
        confidence = "high"
    if selected in WRITING_TYPES:
        flags.update(_writing_flags(reading, selected, [ask for ask, _ in writing], prose_skills))
        risk = "low" if selected == "paper-review" else "medium"
    else:
        risk = "high" if selected == "autonomous" or re.search(r"auth|payment|migration|delete|production|本番|認証", request, re.I) else "low" if selected in ("investigation", "review-only") else "medium"
    size = "large" if len(request) > 600 or (flags["unattended"] and selected != "investigation") else "small" if len(request) < 80 else "medium"
    return {"task_type": selected, "confidence": confidence, "risk": risk, "size": size, "flags": flags, "matched_rules": matched}
