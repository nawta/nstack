import copy
import tomllib
import subprocess
import sys
from pathlib import Path

from . import config, registry, policy, reading
from .adapters import separate_skills
from .classify import WRITING_TYPES, classify
from .paths import repo_root

GUARD = "Run only the named playbook. Do not invoke /nstack, /gstack, /autoplan, or poteto-mode routing to other playbooks inside this step."

REPORT_ONLY = " Report only: leave the manuscript and its files unchanged."
EDITS_FILES = " This step edits files. Change only {}, and only what the request covers."
PROPOSES = " The user did not allow this step to edit. Report the proposed text and leave every file unchanged."
TARGET = " Work on: {}."
STAGE = "The work is at the stage {}."
LIMITS = " The user set these limits: {}."
AROUND = " Around them the user wrote: {}."
SENDS_TEXT = " This skill can hand the text to another model. Run `nstack gate check` for this step first. If the user says no, plan the request again with `--supersedes` and this task, and put {} in `skills.refuse`."
SENDS_PAPER = (" This step sends the paper to the services behind the command lines of {}, as pictures of its pages, or as the whole text file with its comments if the draft has no PDF. Run `nstack gate check` for this step first. "
               "When you ask the user, name these services, say that each reviewer gets the paper twice, once with a review form and once with one line, and that the user can take one of the two, and ask too whether every co-author agrees that this version of the paper goes to them, and whether an employer, a sponsor, a data agreement or the venue forbids it. "
               "Do not ask a second time if the user said yes to all of this before the plan and the paper did not change since. Item 5 of the nstack skill says when such a yes counts and how to record it. Ask in every other case. "
               "If the user says no, plan the request again with `--supersedes` and this task, and with `panel` = `[]` or the reviewers that the user agrees to.")
# The effort of a reviewer that has none of its own. Codex starts without the settings of the user, and then it runs without reasoning effort, so the upstream says to give it one.
EFFORTS = {"codex": "high"}
# What the upstream demands of a panel. These sentences stand in the invocation of its step, whoever owns the step. The braces take the switches for the reviewers that the reading names.
PANEL_DEMANDS = (
    "Send nothing if someone gave the user this paper to review.",
    "Build two packets of the same paper first, one with the review form or the venue's own form and one with `--prompt short`, unless the user took one of the two, and then build that one alone. Read what each prints before anything is sent.",
    "Send each packet only with `panel.py run DIR --send {}`, where DIR is the folder of that packet, to no reviewer that this command does not name, and without panel.py send nothing.",
    "Give a reviewer another effort with `--effort REVIEWER=LEVEL`, or a model with `--model REVIEWER=MODEL`, only as the user asked, and the same ones for both packets.",
    "The user's yes covers exactly the sendings that the question named, each of them once: this version of the paper, these reviewers and these prompts. Ask again before any other.",
    "Add nothing to a packet, and add no text for models to the paper.",
    "Keep the folders of the panel outside the folder of the paper.",
    "Report a score as one model's answer to one prompt, and never as a forecast.",
)
# The files that have a step read a draft by the rates of wording.py: the page of the plain mode, and the script that runs every check of a draft.
READS_BY_RATES = {"skills/paper-writing/references/plain.md", "skills/paper-writing/scripts/validate.py"}
# A step that a Kaggle skill would own names the competition in the same way for every owner. The built-in agent, which does it without the skill, also gets limits.
# RAN and FOUND_BY_HAND are the done criteria that only a run of the skill or only work by hand can meet.
COMPETITION = " The competition is the one that the request names. If the request names none, ask the user which one it is before you start."
BY_HAND = (" No Kaggle skill does this step, so do it by hand. Write no file. For Kaggle, use only its official API, command line or MCP endpoint, and fetch no Kaggle page with a browser, a scraper or any other tool, "
           "also not one that a search finds, because section 4 of Kaggle's Terms forbids scraping. For Hugging Face, use only the Hub API. Search the web only where this brief tells you to. Report what you could not get in this way as incomplete.")
ASK_BEFORE_INSTALL = " Install no library and no command-line tool without a yes of the user."
# The README, the changelog and the nstack skill name the same ends of a run as the first of them, and no other one.
RAN = ("The run ended with exit code 0, also when nothing was new, nothing was found or everything was unchanged, and the finding gives the counts. Or it ended with exit code 1 and a result of this run, which it saved or checked and found unchanged, and the finding says what failed. "
       "After exit code 1 and no result of this run, after exit code 2 or 3, and after a run that ended without one of the exit codes 0 to 3, for example because a time limit or a signal ended it, run `nstack step fail` for this step with the exit code, if there is one, and the reason in the note. Then append no finding of that run, use no file that it left, and use no report that lies in the folder. There is no result of this run if the output has a line with [FATAL] or a traceback, or if every item failed. If the output says that the skill `needs Python`, show the user that message and run the command in its last line only after a yes, because it installs libraries.",
       "The finding holds the command with its options, the exit code, the commit of the copy of the skill, the path of the report, the time that the report gives for itself if it gives one, and what is incomplete. The commit is the answer of `git -C <folder> rev-parse HEAD` for the folder of the skill, or \"unknown\" if that folder has no .git of its own. "
       "The finding also names each item of this run that succeeded: the topics, the write-ups or the report file. A file that only an earlier run left in the folder is no such item.")
FOUND_BY_HAND = ("The finding says that the step was done by hand, and holds what was found, the address of each source, the time and what is incomplete. It has no exit code, because no skill ran. No file was written.",)
PROPOSED = "No file was changed. Your answer shows the proposed text next to the passage it would replace, if there is one, and review_findings records it."


def _bounds(kind, facts, capability, owner, edits):
    """The sentences that end the invocation of every step of a writing plan, whoever owns the step and on every host.

    The modes of paper-writing do some work that nobody asked them for. Each sentence rules out one piece of it, unless the
    reading asks for it or the step is the one that does it. The step of the panel also gets the demands of its upstream.
    wording.py picks the lines of an English draft to read again by the rates of award papers, so a step that runs it keeps them.
    """
    by_rates = not READS_BY_RATES.isdisjoint((owner["upstream_path"], *owner.get("needs", [])))
    measures = capability in ("draft_record", "draft_improvement")
    refused = facts["skills"]["refuse"]
    packet = capability == "review_packet" and "paper-writing" not in refused
    switches = " ".join([*(f"--reviewer {name}" for name in facts["panel"]), *(f"--effort {name}={EFFORTS[name]}" for name in facts["panel"] if name in EFFORTS)])
    return [sentence for sentence, allowed in (
        # A plan with the layout comparison has one step for the script, or it has the comparison in the record of its checks.
        ("Do not run layout.py, and give validate.py no --pdf.", capability == "layout_comparison" or measures and facts["layout"] == "yes"),
        ("Use no measured conventions of award papers, such as those in exemplars.md" + (", except the rates by which wording.py picks the lines to read again." if by_rates else "."), facts.get("layout") == "yes"),
        ("Do not compare the writing with other papers" + (", except by the rates of wording.py." if by_rates else "."), facts.get("compare") == "yes"),
        # A plan that may change figures has one step that draws.
        ("Draw no plot.", capability == "figure_drawing"),
        *((sentence, name not in refused) for name, sentence in reading.RULED_OUT.items()),
        # The host makes the offer before the reading, which holds the answer. The page of the review mode tells an agent to make it too.
        # The step of the panel runs it, and its page offers nothing.
        ("Do not offer the panel.", capability == policy.PANEL),
        ("Do not run panel.py.", packet or capability == policy.PANEL),
        ("Run only the packet command of panel.py, which sends nothing.", not packet),
        *((sentence.format(switches), capability != policy.PANEL) for sentence in PANEL_DEMANDS),
        ("Write no reply to the reviewers.", kind != "paper-revision" or capability.startswith("reviewer_response")),
        ("Return the result in your answer and change no file.", edits),
    ) if not allowed]


def _services(names):
    """The services behind these reviewers, as the end of a sentence."""
    *first, last = (reading.REVIEWERS[name] for name in names)
    return f"{', '.join(first)} and {last}" if first else last


def _condition(expr, classification, cfg, facts=None):
    """A table is a condition on the host's reading, by field and accepted values. A list of names meets it when one of them is accepted. A text is a condition on the request or the settings."""
    if not expr:
        return True
    if isinstance(expr, dict):
        said = {field: facts[field] if isinstance(facts[field], list) else [facts[field]] for field in expr}
        return all(set(said[field]).intersection(values) for field, values in expr.items())
    if expr == "independent_review":
        setting = cfg["verification"]["independent_review"]
        return setting == "always" or (setting == "adaptive" and (classification["risk"] == "high" or classification["size"] == "large"))
    if expr == "memory_enabled":
        return cfg["memory"]["enabled"]
    if expr == "risk>=high":
        return classification["risk"] == "high"
    if expr.startswith("not "):
        return not classification["flags"].get(expr[4:], False)
    if expr in classification["flags"]:
        return classification["flags"][expr]
    raise ValueError(f"Unknown workflow condition: {expr}")


def build_plan(request, profile=None, availability=None, host="claude", overrides=None):
    overrides = overrides or {}
    if host not in registry.HOSTS:
        raise ValueError(f"Unknown host: {host}")
    cfg = config.load(profile, overrides.get("state_root"))
    classification = classify(request, overrides.get("type"))
    # The plan keeps a copy, because its steps are rendered from the reading as it is now.
    kind, given, facts = classification["task_type"], copy.deepcopy(overrides.get("reading")), None
    if kind in WRITING_TYPES:
        parent = overrides.get("parent")
        facts = reading.facts(request, reading.check(kind, request, given, parent), parent)
    elif given is not None:
        raise ValueError(f"--reading needs --type with one of {', '.join(WRITING_TYPES)}; a {kind} plan cannot keep to a reading" + (f". {reading.no_panel()}" if "panel" in given else ""))
    use, refuse = (facts["skills"]["use"], facts["skills"]["refuse"]) if facts else ([], [])
    workflow = tomllib.loads((repo_root() / f"workflows/{kind}.toml").read_text())
    if availability is None:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        project_dir = Path(top.stdout.strip()) if top.returncode == 0 else Path.cwd()
        availability = registry.detect_availability(project_dir=project_dir, host=host)
    providers = availability.get("providers", availability)
    details = availability if "providers" in availability else {}
    paths = availability.get("paths", {})
    def absent(skill):
        """Why detection did not find this entry, or None when it did."""
        provider = skill["provider"]
        found = details.get(provider, {})
        lacks = separate_skills.missing_file(skill, found) if provider in registry.SEPARATE else None
        if lacks:
            return f"the installed copy has no {lacks}"
        playbook_missing = provider == "pstack" and skill["kind"] == "playbook" and not (paths.get(skill["id"]) and Path(paths[skill["id"]]).is_file())
        if not providers.get(provider, provider in ("builtin", "rstack")) or found.get("skills", {}).get(skill["id"]) is False or playbook_missing:
            return "not installed"
        return None
    def named(skill):
        return skill.get("upstream") in use
    def refused(skill):
        return skill.get("upstream") in refuse
    def misfits(skill, facts):
        """The conditions of this entry that the reading does not meet."""
        return [f"{field} = {' or '.join(values)}, and the reading says {facts[field]}" for field, values in skill.get("suits", {}).items() if facts[field] not in values]
    def problem(skill):
        """Why this entry cannot own a step on this host, or None when it can."""
        provider = skill["provider"]
        if skill["orchestrator"]:
            return "orchestrators never own a step"
        if skill["status"][host] not in ("available", "degraded"):
            return f"{skill['status'][host]} on {host}"
        if provider != "builtin" and not cfg["providers"][provider]["enabled"]:
            return f"providers.{provider} is turned off"
        if skill.get("only_if_asked") and not named(skill):
            return skill["only_if_asked"]["reason"]
        return absent(skill)
    steps, skipped, warnings, missing, unused = [], [], [], {}, dict.fromkeys(use, "no step of this plan can use it")
    for raw in workflow["steps"]:
        owner_id = raw.get("owner")
        if owner_id and registry.by_id(owner_id) is None:
            raise ValueError(f"Unknown workflow owner: {owner_id}")
        if owner_id and registry.by_id(owner_id)["orchestrator"]:
            raise ValueError(f"Orchestrator cannot own a step: {owner_id}")
        reason = ""
        when = raw.get("when")
        if not _condition(when, classification, cfg, facts):
            reason = f"Condition false: {when}"
            if isinstance(when, dict):
                reason = "The reading says " + ", ".join(f"{field} = {facts[field]}" for field in when)
        if raw["capability"] in ("memory_read", "memory_write") and (not cfg["memory"]["enabled"] or not providers.get("gbrain", False)):
            reason = "gbrain unavailable (optional)"
        candidates = [owner_id] if owner_id else []
        candidates += raw.get("fallback", [])
        spec = registry.capabilities()[raw["capability"]]
        candidates += spec["owners"]
        candidates += [s["id"] for s in registry.query(raw["capability"], "builtin")]
        seen = set(); candidates = [x for x in candidates if x and not (x in seen or seen.add(x))]
        candidates = [skill for skill in map(registry.by_id, candidates) if skill]
        edits = proposes = False
        said = facts
        if spec.get("manuscript") == "edit":
            grant = facts[raw["grant"]]
            said = {**facts, "grant": grant}
            edits, proposes = grant in reading.EDITING, grant == "propose"
            if not edits and not proposes:
                reason = f"The reading says {raw['grant']} = {grant}"
        if spec.get("manuscript"):
            candidates = [skill for skill in candidates if not refused(skill)]
            if not reason:
                for name in use:
                    entries = [misfits(skill, said) for skill in candidates if skill.get("upstream") == name]
                    if [] in entries:
                        unused.pop(name, None)
                    elif entries and name in unused:
                        unused[name] = "it takes " + "; ".join(min(entries, key=len))
            # The sort is stable, so skills that tie keep the registry order. An entry that gives way keeps its place also when its own skill is named.
            candidates = sorted((skill for skill in candidates if not misfits(skill, said)), key=lambda skill: not named(skill) or skill.get("gives_way", False))
            # A skill that runs only on request is not the expected owner of a request that did not ask for it.
            owner_id = owner_id or next(skill for skill in candidates if named(skill) or not skill.get("only_if_asked"))["id"]
        chosen = next((skill for skill in candidates if not problem(skill)), None)
        original = registry.by_id(owner_id) if owner_id else None
        planned = bool(original and original["status"][host] == "planned")
        if not chosen:
            reason = reason or "No available owner"
        status = "skipped" if reason and reason != "No available owner" else "blocked" if not chosen else "degraded" if (planned or chosen["id"] != owner_id or chosen["status"][host] == "degraded") else "available"
        if planned and chosen:
            warnings.append(f"{raw['id']}: planned skill replaced by {chosen['id']}; result requires manual verification")
        owner = original if status == "skipped" and original else chosen or original
        from .adapters.hosts import render_invoke
        invoke = render_invoke(owner, host, paths, facts["stage"] if facts else None) if owner else None
        kaggle = bool(original and original["provider"] == "kstack")
        by_hand = kaggle and bool(chosen) and chosen["provider"] == "builtin"
        # A step whose brief works with a skill has another one for a user who ruled paper-writing out, and for a step without its Kaggle skill.
        brief = raw["by_hand"] if "by_hand" in raw and ("paper-writing" in refuse or by_hand) else raw["brief"]
        if host == "codex" and original and original["provider"] == "pstack" and chosen and chosen["provider"] == "builtin":
            brief += " Do this step directly. Original playbook done criteria: " + "; ".join(original["done_when"])
        if kaggle:
            brief += COMPETITION + (BY_HAND if by_hand else "")
        if kind == "kaggle-survey":
            brief += ASK_BEFORE_INSTALL
        if owner and owner["provider"] == "pstack":
            brief += " " + GUARD + " Stop before " + ", ".join(raw.get("stop_before", [])) + " unless approved."
        if owner and owner["side_effects"].get("writes_memory_conditional"):
            brief += " If this skill offers to save to GBrain, decline; record candidates with nstack memory propose instead."
            warnings.append(f"{raw['id']}: {owner['id']} may write GBrain conditionally; use nstack memory propose")
        if raw["capability"] == "independent_review":
            impl = next((s for s in steps if s["capability"] in ("implementation", "debugging", "refactoring", "optimization", "autonomous_control")), None)
            if impl and owner and impl["provider"] == owner["provider"]:
                status = "skipped"; reason = "Reviewer is not independent of implementation provider"
            brief += " Report-only; do not edit files."
        if spec.get("manuscript") and status != "skipped":
            brief += EDITS_FILES.format(next(reading.SCOPES[name] for name in (raw["capability"], grant, raw["grant"]) if name in reading.SCOPES)) if edits else PROPOSES if proposes else REPORT_ONLY
            brief += TARGET.format(facts["target"])
            for words, texts in ((LIMITS, facts["limits"]), (AROUND, facts["around"])):
                if texts:
                    brief += words.format("; ".join(f'"{text}"' for text in texts))
            if invoke:
                stage = [STAGE.format(facts["stage"])] if raw["capability"] == "field_rubric" else []
                invoke = " ".join([invoke.rstrip(".") + ".", *stage, *_bounds(kind, facts, raw["capability"], owner, edits)])
        if status != "skipped" and any(skill["provider"] in registry.SEPARATE for skill in candidates):
            passed_over = candidates[:candidates.index(chosen)] if chosen else candidates
            notes = [f"{skill['id']} not used: {problem(skill)}" for skill in passed_over]
            for skill in passed_over:
                # The plan gives an install command only for a skill that is installed one by one.
                if "upstream" in skill and absent(skill) and problem(skill) == absent(skill) and raw["id"] not in missing.setdefault(skill["upstream"], []):
                    missing[skill["upstream"]].append(raw["id"])
            module = separate_skills.missing_module(chosen, details.get(chosen["provider"], {})) if chosen else None
            if module:
                status = "degraded"
                notes.append(f"{chosen['id']} needs {module}, which {sys.executable} cannot import ({chosen['module_install']}); if it stays missing, report the check as unavailable")
            if chosen and "upstream" in chosen and chosen["status"][host] == "degraded":
                notes.append(f"{chosen['id']} is degraded on {host}: {registry.load('upstreams')[chosen['upstream']]['hosts'][host]['notes']}")
            reason = reason or "; ".join(notes)
        stop = list(raw.get("stop_before", []))
        if raw["id"] in ("open_pr", "release") and owner and owner["side_effects"]["commits"]:
            stop.append("commit")
        gates = list(raw.get("gates", []))
        sends = status != "skipped" and policy.paid(raw["capability"], owner)
        if sends and "paid_api" not in gates:
            gates.append("paid_api")
            brief += SENDS_PAPER.format(_services(facts["panel"])) if raw["capability"] == policy.PANEL else SENDS_TEXT.format(owner.get("upstream", owner["id"]))
        step = {"id":raw["id"],"capability":raw["capability"],"owner":owner["id"] if owner else None,"provider":owner["provider"] if owner else None,"kind":owner["kind"] if owner else None,"status":status,"invoke":invoke,"brief":brief,"stop_before":stop,"gates":gates,"done_when":[*((FOUND_BY_HAND if by_hand else RAN) if kaggle else ()), *spec.get("done_when", []), *raw.get("done_when", [])],"requires":raw.get("requires",[]),"fallback_used":bool(chosen and chosen["id"] != owner_id),"reason":reason}
        if spec.get("manuscript"):
            step["evidence"] = ["review_findings"] if proposes else spec["evidence"]
            step["side_effects"] = [] if status == "skipped" else [effect for effect, present in {**owner["side_effects"], "calls_paid_api": sends}.items() if present and (edits or effect != "edits_files")]
            if "grant" in raw:
                step["grant"] = raw["grant"]
            if proposes:
                step["done_when"].insert(0, PROPOSED)
            if status == "skipped":
                # A host reads the whole plan, so a step that is not in it says why and nothing that could be followed.
                step.update(invoke=None, brief="", done_when=[])
        steps.append(step)
        if status == "skipped":
            skipped.append({"id":raw["id"],"reason":reason})
    warnings += [f"{name} was asked for and is not used: {why}" for name, why in unused.items()]
    plan = {"task_type":kind,"classification":classification,"profile":cfg["profile"],"host":host,"steps":steps,"skipped_steps":skipped,"warnings":warnings}
    if facts:
        plan["reading"] = given
    if missing:
        pins = registry.load("upstreams")
        plan["missing_skills"] = [{"skill": name, "steps": step_ids, **separate_skills.install_hint(name, host, details.get(pins[name]["provider"]))} for name, step_ids in missing.items()]
    conflicts = policy.check_conflicts(plan)
    if conflicts:
        plan["warnings"].append({"policy_conflicts":conflicts})
    if facts:
        plan["stamp"] = reading.stamp(plan, request)
    return plan
