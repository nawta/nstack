"""Check registry paths against upstream checkouts named by NSTACK_UPSTREAM_<NAME>.

scripts/check_upstreams.sh uses `--list` for the upstream names and `--variable NAME` for the variable.
`--record` writes the files of each separately installed skill in those checkouts to tests/fixtures/upstream_files.json.
"""
import ast
import contextlib
import hashlib
import importlib.util
import io
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import reading, router
from nstack.adapters import separate_skills
from tests.test_kaggle_survey import OPTIONS
from tests.writing_fixtures import CALLED, least

ROOT = Path(__file__).resolve().parents[1]
ENTRIES = json.loads((ROOT / "registry/skills.json").read_text())
PINS = json.loads((ROOT / "registry/upstreams.json").read_text())
RECORD = ROOT / "tests/fixtures/upstream_files.json"
RECORDED = json.loads(RECORD.read_text())


def upstream_of(entry):
    return entry.get("upstream", entry["provider"])


def variable(name):
    return "NSTACK_UPSTREAM_" + name.upper().replace("-", "_")


NAMES = list(dict.fromkeys(upstream_of(x) for x in ENTRIES if x["upstream_path"]))


def git(checkout, *args):
    return subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, text=True).stdout.strip()


def skill_files(name, checkout):
    """Every file that an install of this skill copies, read from its repository, except templates of a .env file, which the sandbox of a host can keep a test from deleting."""
    return [path for path in git(checkout, "ls-files", "--", str(Path(PINS[name]["skill_path"]).parent)).splitlines() if not Path(path).name.startswith(".env")]


def problems(name, checkout):
    checkout, found = Path(checkout), []
    skill = PINS[name].get("skill_path")
    top = git(checkout, "rev-parse", "--show-toplevel")
    if not top or Path(top).resolve() != checkout.resolve():
        print(f"Skipping HEAD pin check for {name}: directory is not a git repository")
    elif git(checkout, "rev-parse", "HEAD") != PINS[name]["pinned_commit"]:
        found.append(f"{name}: not at the pinned commit")
    elif skill and skill_files(name, checkout) != RECORDED.get(name):
        found.append(f"{name}: tests/fixtures/upstream_files.json lists other files; run python3 -m tests.test_upstream_paths --record")
    for entry in ENTRIES:
        path = entry["upstream_path"]
        if upstream_of(entry) != name or not path:
            continue
        found += [f"{entry['id']}: no {file}" for file in (path, *entry.get("needs", [])) if not (checkout / file).is_file()]
        mirror = Path("harness/pstack/claude-code/skills/poteto-mode/playbooks", Path(path).name)
        if name == "pstack" and entry["kind"] == "playbook" and not (checkout / mirror).is_file():
            found.append(f"{entry['id']}: no {mirror}")
    if skill:
        found += [f"{name}: no {file}" for file in PINS[name].get("mode_files", []) if not (checkout / file).is_file()]
        text = (checkout / skill).read_text() if (checkout / skill).is_file() else ""
        if not re.search(rf"^name: {re.escape(CALLED.get(name, name))}$", text, re.M):
            found.append(f"{name}: {skill} does not define a skill with this name")
    return found


class UpstreamPathTests(unittest.TestCase):
    def test_pinned_checkout_paths(self):
        checkouts = {name: os.environ[variable(name)] for name in NAMES if os.environ.get(variable(name))}
        if not checkouts:
            self.skipTest("Set one of " + ", ".join(map(variable, NAMES)))
        for name, checkout in checkouts.items():
            with self.subTest(upstream=name):
                self.assertEqual(problems(name, checkout), [])

    def test_the_licence_of_a_separately_installed_skill_is_the_one_in_its_checkout(self):
        first_lines = {"MIT": "MIT License", "CC-BY-NC-4.0": "Attribution-NonCommercial 4.0 International", None: None}
        checkouts = {name: Path(os.environ[variable(name)]) for name in RECORDED if os.environ.get(variable(name))}
        if not checkouts:
            self.skipTest("Set one of " + ", ".join(map(variable, RECORDED)))
        for name, checkout in checkouts.items():
            found = [path for path in checkout.iterdir() if path.name.upper().startswith(("LICENSE", "LICENCE", "COPYING"))]
            with self.subTest(upstream=name):
                self.assertEqual(found[0].read_text().splitlines()[0] if found else None, first_lines[PINS[name]["license"]])

    def test_an_invocation_rules_out_the_work_that_the_pinned_modes_do_by_themselves(self):
        checkout = os.environ.get(variable("paper-writing"))
        if not checkout:
            self.skipTest("Set " + variable("paper-writing"))
        folder = (Path(checkout) / PINS["paper-writing"]["skill_path"]).parent
        plan = router.build_plan("the request", None, {"providers": {"wstack": True, "builtin": True}}, "claude", {"type": "paper-revision", "reading": least("paper-revision")})
        for file, orders, ruled_out in (("SKILL.md", 'For a draft PDF run `python3 "$SKILL/scripts/layout.py"', "Do not run layout.py, and give validate.py no --pdf."),
                                        ("SKILL.md", "`panel.py run DIR --send --reviewer claude --reviewer codex --effort codex=high` sends the paper to the services behind the command lines it names, of Claude, Codex or Gemini", "Do not run panel.py."),
                                        ("SKILL.md", "To draw a plot use the `scientific-figure-making` skill of figures4papers when it is installed", "Draw no plot."),
                                        ("references/polish.md", 'python3 "$SKILL/scripts/validate.py" main.tex --pdf paper.pdf --venue CHI', "Do not run layout.py, and give validate.py no --pdf."),
                                        ("references/polish.md", 'To redraw a plot, see "Draw the plot"', "Draw no plot."),
                                        ("references/writing.md", "read the paper's field in [What award papers look like](exemplars.md) and set a word budget", "Use no measured conventions of award papers, such as those in exemplars.md."),
                                        ("references/figures.md", "The shares, positions and lengths come from [What award papers look like](exemplars.md)", "Use no measured conventions of award papers"),
                                        ("references/review.md", "Use the paper's field in [What award papers look like](exemplars.md) to find what to inspect", "Use no measured conventions of award papers"),
                                        ("references/review.md", "ask the authors before step 1 whether they also want the [panel](panel.md)", "Do not offer the panel."),
                                        ("references/revision.md", "Draft a courteous response", "Write no reply to the reviewers.")):
            with self.subTest(file=file):
                self.assertIn(orders, (folder / file).read_text())
                self.assertIn(ruled_out, plan["steps"][0]["invoke"])


    def test_the_invocation_of_a_mode_names_the_mode_of_its_file(self):
        checkout = os.environ.get(variable("paper-writing"))
        if not checkout:
            self.skipTest("Set " + variable("paper-writing"))
        skill = Path(PINS["paper-writing"]["skill_path"])
        modes = dict(re.findall(r"^\| `(\w+)` \| \[[^]]+\]\(([^)]+)\)", (Path(checkout) / skill).read_text(), re.M))
        for entry in ENTRIES:
            if entry.get("upstream") == "paper-writing" and entry["kind"] == "mode":
                with self.subTest(entry=entry["id"]):
                    named, = re.findall(r"the (\w+) (?:mode|stage)", entry["invoke"]["claude"])
                    self.assertEqual(str(skill.parent / modes[named]), entry["upstream_path"])
                    self.assertEqual(entry["invoke"]["codex"], entry["invoke"]["claude"])

    def test_both_hosts_get_the_same_words_for_a_script_of_the_skill(self):
        for entry in ENTRIES:
            if entry.get("upstream") == "paper-writing" and entry["kind"] == "check":
                with self.subTest(entry=entry["id"]):
                    self.assertEqual(entry["invoke"]["codex"], entry["invoke"]["claude"])

    def test_the_pinned_rubric_prints_the_checklist_of_each_stage_as_the_step_says(self):
        for stage in ("plan", "draft", "submit"):
            invoke, run = self.commands("paper-draft", "rubric", "rubric.py", stage=stage)
            ran = run(re.search(r'Run (python3 .* --venue "<venue>"),', invoke)[1], venue="CHI")
            with self.subTest(stage=stage):
                self.assertEqual(ran.returncode, 0, ran.stderr)
                printed = json.loads(ran.stdout)
                self.assertEqual((printed["stage"], printed["primary"]), (stage, "hci"))
                self.assertTrue(printed["checklist"])

    def commands(self, kind, step, script, **changes):
        """What the invocation of this step tells the host to run, with the script of the checkout, and a function that runs it with its placeholders filled in."""
        checkout = os.environ.get(variable("paper-writing"))
        if not checkout:
            self.skipTest("Set " + variable("paper-writing"))
        path = Path(checkout) / "skills/paper-writing/scripts" / script
        entry = next(entry["id"] for entry in ENTRIES if entry["kind"] == "check" and entry["upstream_path"].endswith(script))
        plan = router.build_plan("the request", None, {"providers": {"wstack": True, "builtin": True}, "paths": {entry: str(path)}}, "claude", {"type": kind, "reading": least(kind, **changes)})
        invoke = next(item for item in plan["steps"] if item["id"] == step)["invoke"]

        def run(command, more=(), **filled):
            words = shlex.split(re.sub(r"<([^>]+)>", lambda match: shlex.quote(str(filled[re.sub(r"\W", "_", match[1])])), command))
            self.assertEqual(words[:2], ["python3", str(path)])
            return subprocess.run([sys.executable, "-B", *words[1:], *map(str, more)], capture_output=True, text=True)

        return invoke, run

    def paper(self):
        """A folder with a draft and nothing else, and a folder outside it for the working files."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        draft, outside = Path(temp.name, "paper/main.tex"), Path(temp.name, "work")
        draft.parent.mkdir()
        outside.mkdir()
        draft.write_text("\\documentclass{article}\n\\title{Short memory}\n\\author{Jane Doe}\n\\begin{document}\nSmall models forget long inputs. Our code is at https://github.com/jane/code.\n\\end{document}\n")
        return draft, outside

    def test_the_pinned_script_records_a_draft_as_the_step_says_and_leaves_its_folder_alone(self):
        invoke, run = self.commands("paper-improve", "record", "validate.py")
        command = re.search(r"Run (python3 .* --json <record>),", invoke)[1]
        draft, outside = self.paper()
        before, record, sheet, concerns = draft.read_bytes(), outside / "round-0.json", outside / "sheet.json", outside / "concerns.json"
        ran = lambda *more, **changes: run(command, more, **{"main_tex": draft, "sheet_of_the_questions_step": sheet, "concern_sheet": concerns, "record": record, **changes})
        self.assertIn("concerns.py in the same folder writes an empty one with --new <concern sheet>", invoke)
        for name, new, status in (("questions.py", sheet, "missing"), ("concerns.py", concerns, "not_raised")):
            subprocess.run([sys.executable, "-B", str(Path(shlex.split(command)[1]).with_name(name)), "--new", str(new)], check=True, capture_output=True)
            # An empty sheet has faults, and a file that is no record is not replaced.
            self.assertEqual((ran().returncode, ran(record=new).returncode, ran(main_tex=draft.with_name("none.tex")).returncode), (1, 2, 2))
            new.write_text(json.dumps([{**row, "status": status} for row in json.loads(new.read_text())]))
        first = ran()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual({name: check["outcome"] for name, check in json.loads(record.read_text())["validators"].items()},
                         {"preflight": "ran", "outline": "ran", "wording": "ran", "questions": "ran", "concerns": "ran", "layout": "left out", "panel": "left out"})
        self.assertIn("No count and no item differs.", ran("--baseline", record, record=outside / "round-1.json").stdout)
        self.assertEqual(([path.name for path in draft.parent.iterdir()], draft.read_bytes()), (["main.tex"], before))
        # The folder of a panel goes in as the step says, and the record holds how each reviewer ended.
        self.assertIn("with --panel <folder of the packet with the form, or of the only packet> if a panel read the paper", invoke)
        panel, paper = outside / "panel", outside / "main.pdf"
        (panel / "claude").mkdir(parents=True)
        (panel / "claude/review.md").write_text("A clear paper. The strongest baseline is missing.\nScore: 6/10, confidence: 4/5\n")
        paper.write_bytes(b"%PDF-1.7\nthe paper")
        (panel / "packet.json").write_text(json.dumps({"source_mark": hashlib.sha256(paper.read_bytes()).hexdigest()}))
        # The table beside the reviews is an old one, and nothing reads it. The answers of a probe, or no run at all, are no panel.
        (panel / "panel.json").write_text(json.dumps({"reviews": [{"reviewer": "gemini", "model": None, "effort": None, "status": "ok", "score": 9, "confidence": 5, "words": 400, "file": "gemini/review.md"}]}))
        for kind in (None, "probe", "panel"):
            if kind:
                (panel / "run.json").write_text(json.dumps({"kind": kind, "outcome": {"claude": "ok", "codex": "unavailable"}, "models": {}, "efforts": {"codex": "high"}}))
            code, seen = ran("--panel", panel, record=outside / "with-panel.json").returncode, json.loads((outside / "with-panel.json").read_text())["validators"]["panel"]
            self.assertEqual((code, seen["outcome"]), (0, "ran") if kind == "panel" else (1, "could not run"))
        self.assertEqual({item["place"]: (item["kind"], item["value"]) for item in seen["items"]}, {"claude score": ("ok", 6), "codex (effort high) score": ("unavailable", "none")})
        # The concern sheet of the panel step quotes a review, and the script looks the quote up in the folder of that panel.
        self.assertIn("If the panel step filled one in, go on with that one.", invoke)
        rows = json.loads(concerns.read_text())
        for quote, outcome in (("The strongest baseline is there", "has faults"), ("The strongest baseline is missing", "ran")):
            next(row for row in rows if row["id"] == "baselines").update(status="open", raised_by=["claude"], said=[{"by": "claude", "quote": quote}], why="the comparison leaves it out")
            concerns.write_text(json.dumps(rows))
            with self.subTest(quote=quote):
                self.assertEqual(ran("--panel", panel, record=outside / "with-panel.json").returncode, outcome == "has faults")
                self.assertEqual(json.loads((outside / "with-panel.json").read_text())["validators"]["concerns"]["outcome"], outcome)
        # What a reviewer says under the one line is found when that review goes in under the name of the same reviewer, and the score stays that of the form.
        self.assertIn("Of two packets, the reviews under the one line go in with --review <reviewer>=<review.md>,", invoke)
        short = outside / "short/claude/review.md"
        short.parent.mkdir(parents=True)
        short.write_text("I would ask for a comparison with a longer buffer.\nScore: 3/10, confidence: 2/5\n")
        next(row for row in rows if row["id"] == "baselines").update(said=[{"by": "claude", "quote": "a comparison with a longer buffer"}])
        concerns.write_text(json.dumps(rows))
        for more, outcome in (((), "has faults"), (("--review", f"claude={short}"), "ran")):
            with self.subTest(more=more):
                self.assertEqual(ran("--panel", panel, *more, record=outside / "with-panel.json").returncode, outcome == "has faults")
                checks = json.loads((outside / "with-panel.json").read_text())["validators"]
                self.assertEqual((checks["concerns"]["outcome"], [item["value"] for item in checks["panel"]["items"]]), (outcome, [6, "none"]))
        # Another PDF than the one that the panel read is named as that, and so is a packet that does not say which file it was made from.
        for change, note in ((lambda: None, "of the PDF that --pdf names"), (lambda: paper.write_bytes(b"%PDF-1.7\na later version"), "of another file than the one that --pdf names"),
                             (lambda: (panel / "packet.json").write_text("{}"), "of a file for which its packet gave no valid mark")):
            change()
            ran("--panel", panel, "--pdf", paper, record=outside / "with-panel.json")
            self.assertEqual(json.loads((outside / "with-panel.json").read_text())["validators"]["panel"]["note"], note)
        # A draft that includes a file which is not there was not read whole, so nothing of it is compared.
        self.assertIn("such as a draft that includes a file which is not there, and nothing of that check is compared", invoke)
        draft.write_text(before.decode().replace("\\end{document}", "\\input{results}\n\\end{document}"))
        broken = ran("--baseline", record, record=outside / "round-2.json")
        self.assertEqual(broken.returncode, 1)
        self.assertEqual({name: check["outcome"] for name, check in json.loads((outside / "round-2.json").read_text())["validators"].items() if name in ("preflight", "outline")}, {"preflight": "could not run", "outline": "could not run"})
        for check in ("preflight", "outline"):
            self.assertIn(f"{check} ran only in the earlier run, so nothing of it is compared.", broken.stdout)
        # A draft in another encoding gives no record.
        self.assertIn("Exit 2 means a wrong call or a draft that is not text in UTF-8, and then there is no record", invoke)
        draft.write_bytes(before.replace(b"Short memory", "短い記憶".encode("euc_jp")))
        self.assertEqual((ran(record=outside / "round-3.json").returncode, (outside / "round-3.json").exists()), (2, False))

    def test_the_pinned_script_builds_a_packet_as_the_step_says_and_leaves_the_folder_of_the_paper_alone(self):
        invoke, run = self.commands("paper-review", "packet", "panel.py")
        command = re.search(r'Run (python3 .* --venue "<venue>"),', invoke)[1]
        source, outside = self.paper()
        draft = source.with_name("draft.md")
        draft.write_text("# Short memory\nSmall models forget long inputs. Our code is at https://github.com/jane/code.\n")
        before = source.read_bytes(), draft.read_bytes()
        pack = lambda paper, folder, *more: run(command, more, paper_pdf=paper, new_folder=outside / folder, venue="CHI")
        self.assertIn("or give a Markdown (.md or .markdown) or text (.txt) draft that has no PDF yet in place of the PDF.", invoke)
        first = pack(draft, "packet-1")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("Nothing was sent.", first.stdout)
        self.assertIn("LOOK a link to github.com/jane.", first.stdout)
        # A folder that is in use and a file that is missing are wrong calls.
        self.assertEqual([pack(paper, folder).returncode for paper, folder in ((draft, "packet-1"), (draft.with_name("none.pdf"), "packet-2"))], [2, 2])
        # A LaTeX source under any ending and a file of another kind make no packet, and the script asks for the PDF.
        self.assertIn("It takes no LaTeX source and no file of another kind.", invoke)
        for name, text in (("main.tex", source.read_text()), ("source.txt", source.read_text()), ("draft.html", "<p>Small models forget long inputs.</p>"), ("draft.rst", "Small models forget long inputs.")):
            (outside / name).write_text(text)
            refused = pack(outside / name, "packet-3")
            with self.subTest(refused=name):
                self.assertEqual((refused.returncode, (outside / "packet-3").exists()), (2, False))
                self.assertIn("Compile a LaTeX source and give the PDF", refused.stderr)
        # A draft goes in as it is, with its comments. The script names those of a Markdown file, which can have the longer ending, and it says nothing of those of a text file.
        noted = "<!-- ask Jane Doe -->Small models forget long inputs.\n"
        for name, more, folder, code in (("draft.markdown", (), "packet-6", 1), ("draft.markdown", ("--as-is",), "packet-7", 0), ("draft.txt", (), "packet-8", 0)):
            (outside / name).write_text(noted)
            made = pack(outside / name, folder, *more)
            with self.subTest(name=name, more=more):
                self.assertEqual((made.returncode, *(path.read_text() for path in (outside / folder / "packet").iterdir())), (code, noted))
                self.assertEqual("IDENTITY a comment, which a reviewer of the file reads, <!-- ask Jane Doe -->" in made.stdout, name == "draft.markdown")
        self.assertEqual((sorted(path.name for path in draft.parent.iterdir()), (source.read_bytes(), draft.read_bytes())), (["draft.md", "main.tex"], before))
        draft.write_text("Write to jane@example.org.\n")
        named = pack(draft, "packet-4")
        self.assertEqual(named.returncode, 1)
        self.assertIn("IDENTITY an address, jane@example.org", named.stdout)
        # A PDF that PyMuPDF does not read, here because it is damaged or because PyMuPDF is missing, gives no packet.
        self.assertIn("Exit 2 means that there is no packet, after a wrong call, for a LaTeX source or a file of another kind, for a PDF with comments, highlights, drawn marks or form fields, for a damaged PDF, or for a PDF without PyMuPDF", invoke)
        paper = outside / "paper.pdf"
        paper.write_bytes(b"%PDF-1.7\nno pages")
        self.assertEqual((pack(paper, "packet-5").returncode, (outside / "packet-5").exists()), (2, False))

    def test_the_pinned_script_takes_pictures_of_a_pdf_and_none_of_its_words(self):
        invoke, run = self.commands("paper-review", "packet", "panel.py")
        if not importlib.util.find_spec("pymupdf"):
            self.skipTest("PyMuPDF is not installed for this Python")
        command, outside = re.search(r'Run (python3 .* --venue "<venue>"),', invoke)[1], self.paper()[1]

        def pack(folder, *marks, listed=b"6 0 R", info=b"", name=b"Jane Doe"):
            """A packet of a PDF with one page, which shows a sentence and has a name in the colour of the paper."""
            page = b"BT /F 12 Tf 72 700 Td (Small models forget long inputs) Tj 1 g 0 -20 Td (%s wrote this) Tj ET" % name
            objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                       b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F 5 0 R>>>>" + b"/Annots[%s]" % listed * len(marks) + b">>",
                       b"<</Length %d>>stream\n%s\nendstream" % (len(page), page), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>", *marks]
            text, places = b"%PDF-1.7\n", []
            for number, item in enumerate(objects, 1):
                places.append(len(text))
                text += b"%d 0 obj%s endobj\n" % (number, item)
            table = b"".join(b"%010d 00000 n \n" % place for place in places)
            (outside / "paper.pdf").write_bytes(text + b"xref\n0 %d\n0000000000 65535 f \n%strailer<</Size %d/Root 1 0 R%s>>\nstartxref\n%d\n%%%%EOF\n" % (len(places) + 1, table, len(places) + 1, info, len(text)))
            return run(command, paper_pdf=outside / "paper.pdf", new_folder=outside / folder, venue="CHI")

        made, folder = pack("packet-1"), outside / "packet-1"
        self.assertEqual(made.returncode, 0, made.stderr)
        # What goes out is a picture. The words stay beside it, also the ones that no page shows, which a line with NOTE names.
        self.assertEqual([str(path.relative_to(folder)) for path in (folder / "packet").rglob("*") if path.is_file()], ["packet/pages/page-01.png"])
        self.assertIn("Jane Doe wrote this", (folder / "words.txt").read_text())
        self.assertRegex(made.stdout, r"NOTE a program reads 4 words .*Jane Doe wrote this")
        # Of names it knows those that the file gives as its authors, and it says which page shows one.
        for number, (author, name, code) in enumerate(((b"Jane Doe", b"Jane Doe", 1), (b"John Roe", b"Jane Doe", 0), (b"John Roe; Jane Doe", b"Jane Doe", 1), (b"Li Bo", b"Li Bo", 1)), 3):
            named = pack(f"packet-{number}", info=b"/Info<</Author(%s)>>" % author, name=name)
            with self.subTest(author=author):
                self.assertEqual(named.returncode, code)
                self.assertIn(f"NOTE the file names its author as '{author.decode()}'.", named.stdout)
                self.assertEqual(f"IDENTITY an author that the file names, {name.decode()}, on page 1\n" in named.stdout, code == 1)
        mark = b"<</Type/Annot/Subtype/Text/Rect[72 72 92 92]/Contents(Is this so?)/T(John Roe)>>"
        field = b"<</Type/Annot/Subtype/Widget/FT/Tx/T(name)/Rect[72 72 92 92]>>"
        for held, listed, told in ((mark, b"6 0 R", "It has 1 comment or drawn mark by John Roe."), (mark, mark, "It has 1 comment or drawn mark."), (field, b"6 0 R", "It has 1 form field.")):
            marked = pack("packet-2", held, listed=listed)
            with self.subTest(listed=listed):
                self.assertEqual((marked.returncode, (outside / "packet-2").exists()), (2, False))
                self.assertIn(told, marked.stderr)
                self.assertIn("Print the PDF to a new PDF and give that.", marked.stderr)

    def test_the_demands_on_a_panel_are_those_of_the_pinned_page(self):
        checkout = os.environ.get(variable("paper-writing"))
        if not checkout:
            self.skipTest("Set " + variable("paper-writing"))
        skill = Path(checkout) / "skills/paper-writing"
        # The command of a plan for Claude and Codex is the one of SKILL.md, word for word.
        page = "\n".join((skill / file).read_text() for file in ("references/panel.md", "SKILL.md"))
        found = {"providers": {"wstack": True, "builtin": True}}
        invoke = next(step for step in router.build_plan("the request", None, found, "claude", {"type": "paper-review", "reading": least("paper-review", panel=["claude", "codex"])})["steps"] if step["id"] == "panel")["invoke"]
        for says, demands in (("Never run it on a paper that you or the user were given to review.", "Send nothing if someone gave the user this paper to review."),
                              ("Build two packets from the PDF that the reviewers will get, one for each prompt. When the authors took one of the two, build that one alone.", "Build two packets of the same paper first, one with the review form or the venue's own form and one with `--prompt short`, unless the user took one of the two, and then build that one alone."),
                              ("2. Read what `packet` prints.", "Read what each prints before anything is sent."),
                              ("Their yes covers exactly the sendings that the question named: this version, these reviewers and these prompts.", "The user's yes covers exactly the sendings that the question named, each of them once: this version of the paper, these reviewers and these prompts."),
                              ("`panel.py run DIR --send --reviewer claude --reviewer codex --effort codex=high` sends the paper", "`panel.py run DIR --send --reviewer claude --reviewer codex --effort codex=high`,"),
                              ("4. Send each packet to the reviewers that the authors named, and wait.", "Send each packet only with `panel.py run DIR --send"),
                              ("Below, `DIR` is the folder of either one.", "where DIR is the folder of that packet,"),
                              ("Give Codex an effort, because it runs without one otherwise.", "--effort codex=high"),
                              ("`--model REVIEWER=MODEL` and `--effort REVIEWER=LEVEL` say how a reviewer runs", "Give a reviewer another effort with `--effort REVIEWER=LEVEL`, or a model with `--model REVIEWER=MODEL`, only as the user asked,"),
                              ("Give both runs the same ones, so that the two sets of reviews differ by the prompt alone.", "only as the user asked, and the same ones for both packets."),
                              ("`--send` without a reviewer sends nothing", "to no reviewer that this command does not name"),
                              ("A later version of the paper is a new sending and a new question.", "Ask again before any other."),
                              ("Add no notes, no earlier reviews and no names.", "Add nothing to a packet,"),
                              ("Add no text for models to the paper.", "add no text for models to the paper."),
                              ("Each packet has a new or empty folder of its own, outside the paper's folder.", "Keep the folders of the panel outside the folder of the paper."),
                              ("A score is one model's answer to one prompt. It forecasts no decision.", "Report a score as one model's answer to one prompt, and never as a forecast.")):
            with self.subTest(demands=demands):
                self.assertIn(says, page)
                self.assertIn(demands, invoke)

    def test_the_offer_of_the_host_is_the_one_of_the_pinned_page(self):
        checkout = os.environ.get(variable("paper-writing"))
        host = (ROOT / "skills/nstack/SKILL.md.tmpl").read_text()
        question, = re.findall(r"^ +> (.+)$", host, re.M)
        page = (Path(checkout) / "skills/paper-writing/references/review.md").read_text() if checkout else ""
        if checkout:
            # The gate of the panel step asks about the venue too, so the host does it here.
            self.assertEqual([question.replace("no employer, sponsor, data agreement or venue forbids it", "no employer, sponsor or data agreement forbids it")], re.findall(r"^> (.+)$", page, re.M))
        for says, words in (("Ask once, in the language of the user. Name only the reviewers whose command line is on this machine: `claude`, `codex`, and `agy` for Gemini. Without any of them there is nothing to offer.", "Name in it only the reviewers whose command line is on this machine: `claude`, `codex`, and `agy` for Gemini. Without any of them,"),
                            ("- The request already says yes or no to such reviews. Follow it. After a yes, ask only for what", "- The request already says yes or no to such reviews. Follow it. After a yes, ask only for what this question names and the request leaves open."),
                            ("- Someone gave the user the paper to review. Never offer the panel and never run it, not even on request, because the manuscript is confidential. Do not offer it either when nothing shows that the user wrote the paper.",
                             "- Someone gave the user the paper to review. Such a paper gets no panel, not even on request. Do not offer one either when nothing shows that the user wrote the paper."),
                            ("- The user ruled out sending the paper, or works offline.", "- The user ruled out sending the paper or using paper-writing, or works offline."),
                            ("- The pass is narrow, such as a check of the citations alone.", "- The request is narrow, such as a check of the citations alone."),
                            ("- The authors already answered for this version of the paper.", "- The user already answered for this version of the paper."),
                            ("After a no, without an answer, or in a run without a person to ask, nothing is sent. Go on without the panel, and do not ask again.", "After a no, without an answer, or without a person to ask, it is `[]`. Do not ask again.")):
            with self.subTest(words=words):
                self.assertIn(words, host)
                if checkout:
                    self.assertIn(says, page)

    def test_a_plan_says_the_same_as_the_pinned_pages(self):
        """What the skill says at the pin, and the words of a plan that rest on it. The plan is checked without a checkout too."""
        checkout = os.environ.get(variable("paper-writing"))
        found = {"providers": {"wstack": True, "builtin": True}}
        for file, says, kind, step, words in (
            ("references/improve.md", "If the authors asked for one, build and run it first, by [Panel](panel.md), so that the record holds it and the concern sheet can quote its reviews.", "paper-improve", "record", "if a panel read the paper, both sets of its reviews,"),
            ("references/improve.md", "Of its two sets of reviews one goes to `--panel` and the other to `--review`", "paper-improve", "record", "and with --panel <folder of the packet with the form, or of the only packet> if a panel read the paper. Of two packets, the reviews under the one line go in with --review <reviewer>=<review.md>,"),
            ("references/improve.md", "so `--panel` and `--review` name the same reviews until a new panel has run", "paper-improve", "improve", "If a panel read the paper, each round gives validate.py the same --panel and --review as the record."),
            *(("references/panel.md", "With one packet, `--panel` takes its folder and no `--review` is needed.", kind, step, "folder of the packet with the form, or of the only packet") for kind, step in (("paper-improve", "record"), ("paper-review", "review"))),
            ("references/panel.md", "Give it only for a reviewer that is `ok` in the table of `SHORT_DIR`", "paper-improve", "record", "one for each reviewer that is ok in the table of that packet."),
            ("references/panel.md", "`--review` adds a review of `SHORT_DIR` under the name of its reviewer.", "paper-review", "review", "in --panel, and of two packets each finished review under the one line in --review NAME=FILE."),
            *(("references/panel.md", "1. **Read the set of the one line first.** That prompt asks for no weakness,", kind, "panel", "Report the reviews under the one line first, because that prompt asks for no weakness, and then what those under the form add.") for kind in ("paper-review", "paper-improve")),
            *(("references/panel.md", "Count reviewers and not reviews. A point that one reviewer makes under both prompts is the point of one reviewer", kind, step, "Count a reviewer once for a point, however many of its reviews make it.") for kind, step in (("paper-review", "panel"), ("paper-review", "review"), ("paper-improve", "panel"))),
            ("references/review.md", "Say that the panel did not run when the authors said no or did not answer, or when nobody could be asked. When it ran, name each reviewer that gave no review.", "paper-review", "review", "The review says that no panel read the paper if none did, and names each reviewer of a panel that gave no review."),
            ("references/review.md", "after step 7, so that your own findings stand first", "paper-review", "review", "If a panel read the paper, finish your own findings first."),
            ("references/improve.md", "Do not offer a panel, because only the `review` mode [does](review.md#offer-the-panel-once).", "paper-improve", "improve", "Do not offer the panel."),
            *(("references/panel.md", "Say in the question that each reviewer gets the paper twice, once with a review form and once with one line, and that the authors can take one of the two.", kind, "panel",
               "say that each reviewer gets the paper twice, once with a review form and once with one line, and that the user can take one of the two, and ask too whether every co-author agrees") for kind in ("paper-review", "paper-improve")),
            *(("references/panel.md", "A later version of the paper is a new sending and a new question.", kind, "panel", "Do not ask a second time if the user said yes to all of this before the plan and the paper did not change since.") for kind in ("paper-review", "paper-improve")),
            ("references/panel.md", "The one line asks for none, so take there the sentence that says what the paper does.", "paper-review", "panel", "Each review has its summary, or the sentence that says what the paper does, beside the one sentence that a reader should be able to repeat after the paper."),
            ("references/improve.md", "and the concern sheet with `concerns.py --new concerns.json`, and fill both in for the draft as it stands.", "paper-improve", "record", "before anything is changed, with the sheet of the questions step, the concern sheet and,"),
            ("references/concerns.md", "Keep the sheet outside the paper's folder unless the authors want it there.", "paper-improve", "record", "Keep the record and the concern sheet outside the folder of the paper."),
            ("references/panel.md", "and fill in the concern sheet, with a quote of each reviewer who raises a class.", "paper-improve", "record", "If the panel step filled one in, go on with that one."),
            ("scripts/validate.py", '("wording", lambda args: {}, run_wording),\n    ("questions", lambda args: {"--sheet": args.sheet}, run_questions),\n    ("concerns", lambda args: {"--concerns": args.concerns}, run_concerns),', "paper-improve", "record", "Each check has a row: the source, the outline, the wording, the questions, the concerns, the layout and the panel."),
            ("scripts/wording.py", "then the lines of the patterns whose\nrate in the draft is above the upper quartile of those papers.", "paper-review", "review", "such as those in exemplars.md, except the rates by which wording.py picks the lines to read again."),
            ("references/plain.md", "For an English draft they say how the draft stands beside the award papers of its field.", "paper-improve", "improve", "Do not compare the writing with other papers, except by the rates of wording.py."),
            ("scripts/validate.py", "`wording` sets an English draft beside the award\npapers of --venue or --field", "paper-improve", "record", "Do not compare the writing with other papers, except by the rates of wording.py."),
            ("references/improve.md", "| An open row of the concern sheet | Read the rows from the top of the list, and decide each point by the table of [Concerns](concerns.md).", "paper-improve", "improve", "the record, the questions, the concerns and, if a panel read the paper, the points of the panel step,"),
            ("references/improve.md", "Update both sheets first, because their quotes must still be in the draft.", "paper-improve", "improve", "bring both sheets up to date, and measure again"),
            ("references/improve.md", "counts when a claim depends on it, and is then answered by a result that the authors have, or goes to them as a request", "paper-improve", "improve", "A passage that was added answers an open question or an open concern from the paper's own material,"),
            ("references/improve.md", "with `--pdf` only for a PDF that was built from the draft as it stands", "paper-improve", "record", "measure the PDF that was built from the draft as it stands too"),
            ("SKILL.md", "Leave out the input you do not have, and a PDF that is older than the source.", "paper-improve", "record", "Leave out the input that you do not have, and a PDF that is older than the source."),
            ("SKILL.md", "Exit 1 means that a check could not run on what it got, such as a draft that includes a file which is not there", "paper-improve", "record", "a check could not run on the input that it got, such as a draft that includes a file which is not there"),
            ("scripts/validate.py", "is no text in UTF-8, and a sentence that is read wrongly would count as changed.", "paper-improve", "record", "2 means a wrong call or a draft that is not text in UTF-8, and then there is no record."),
            ("scripts/validate.py", "is no text in UTF-8, and a sentence that is read wrongly would count as changed.", "paper-improve", "record", "If the script is missing or wrote no record, the step reports the record as unavailable, names the cause,"),
            ("scripts/validate.py", "read the whole draft says nothing about it, so nothing of it is compared", "paper-improve", "record", "A check that could not run says nothing about the draft."),
            ("references/improve.md", "| The sentences that state the main results, whether a hint marks them or not |", "paper-improve", "improve", "choose what to work on from the sentences that state the main results,"),
            ("references/improve.md", "Build the PDF again from the changed source, or leave `--pdf` out", "paper-improve", "improve", "Measure a PDF only if it was built from the changed text."),
            ("references/improve.md", "A panel on the changed draft is a new sending of a new version. Ask the authors before it", "paper-improve", "improve", "One on the changed draft would be a new sending that the user has not approved, so start none here."),
            ("references/panel.md", "| `NOTE` | What the file holds and its pictures do not: the author field of the file, attached files, pages beyond the ones in the packet, and words that a program reads and the pages seem not to show |", "paper-review", "packet", "A line with NOTE names what that file holds and the packet leaves out, such as words that the pages seem not to show, so report it too."),
            ("references/panel.md", "Reading a PDF needs PyMuPDF, and without it no packet is made from one.", "paper-review", "packet", "or for a PDF without PyMuPDF."),
            ("references/panel.md", "Reading a PDF needs PyMuPDF, and without it no packet is made from one.", "paper-review", "packet", "Without a packet, addresses, acknowledgements, links to code and the metadata and comments of the PDF were looked up by hand"),
            *(("references/panel.md", "No file of another kind is taken, because an RTF or HTML file holds an author field that its reader does not see.", kind, "panel", "A LaTeX source or a file of another kind makes no packet.") for kind in ("paper-review", "paper-improve")),
            ("references/panel.md", "A LaTeX source makes no packet.", "paper-review", "packet", "1 means a sign or a comment in a Markdown draft, 2 means that there is no packet, after a wrong call, for a LaTeX source or a file of another kind, for a PDF with comments, highlights, drawn marks or form fields, for a damaged PDF, or for a PDF without PyMuPDF."),
            ("references/panel.md", "Compile it and give the PDF, which is what a reviewer gets.", "paper-review", "packet", "Take the PDF that the reviewers of the venue will get. A LaTeX source makes no packet. If the paper has no PDF of the source as it stands, build one outside the folder of the paper"),
            ("references/panel.md", "The only names it knows are those in the author field of the PDF. It reads no other name, no text inside a figure,", "paper-review", "packet", "The first page and the figures were looked at for names, because of names the script knows only those that the PDF gives as its authors."),
            ("SKILL.md", "If building is appropriate, inspect the project's build procedure first. Do not enable shell escape", "paper-review", "packet", "as the project builds it and without shell escape."),
            ("references/panel.md", "A PDF with comments, highlights, drawn marks or form fields makes no packet.", "paper-review", "packet", "A PDF with comments, highlights, drawn marks or form fields makes no packet either, and a damaged one makes none until it is exported anew, also outside that folder."),
            *(("references/panel.md", "Export the PDF anew and give that.", kind, step, words) for kind, step, words in (("paper-review", "packet", "a damaged one makes none until it is exported anew"), *((kind, "panel", "If the PDF is damaged, it makes no packet, so export it anew outside that folder,") for kind in ("paper-review", "paper-improve")))),
            ("references/panel.md", "Print the PDF to a new PDF and give that.", "paper-review", "packet", "print the PDF to a new PDF, also outside that folder, and build the packet from the new one."),
            ("references/panel.md", "A mark that is taken off, or that does not print, shows what it covered.", "paper-review", "packet", "Do not take the marks off, because a page then shows what they covered. A mark that does not print shows it too, so look at every picture in `packet/pages` of the new packet, and report it if one shows what a mark covered."),
            ("references/panel.md", "Look at each one. The PDF that the venue gets still has it.", "paper-review", "packet", "If you printed a new PDF, look up the author field and the attached files of the old one by hand, because the new one may lack them."),
            ("references/panel.md", "A mark that is taken off, or that does not print, shows what it covered.", "paper-review", "panel", "print it to a new PDF, also outside that folder, and use the new one. Do not take the marks off, because a page then shows what they covered. A mark that does not print shows it too, so look at every picture in `packet/pages` of each packet that was made from such a print, whichever step made it, and send nothing if one shows what a mark covered."),
            ("references/panel.md", "A mark that is taken off, or that does not print, shows what it covered.", "paper-improve", "panel", "print it to a new PDF, also outside that folder, and use the new one. Do not take the marks off, because a page then shows what they covered. A mark that does not print shows it too, so look at every picture in `packet/pages` of each new packet, and send nothing if one shows what a mark covered."),
            ("references/submit.md", "注釈や書き込みが残っているPDFでは、作成者名を示して止まる", "paper-review", "packet", "Report them with the names that the script gives"),
            ("references/panel.md", "`packet` reads every word that a program finds on the pages of the PDF, shown or hidden, to look for signs of the authors.", "paper-review", "packet", "report what in the paper could give the authors away."),
            ("references/panel.md", "Build two packets from the PDF that the reviewers will get, one for each prompt.", "paper-review", "panel", "from the PDF of the paper as it stands, or from a Markdown (.md or .markdown) or text (.txt) draft that has no PDF."),
            ("references/panel.md", "Compile it and give the PDF, which is what a reviewer gets.", "paper-review", "panel", "A LaTeX source or a file of another kind makes no packet. If there is no such PDF, build one outside the folder of the paper, as the project builds it and without shell escape."),
            ("references/panel.md", "A PDF with comments, highlights, drawn marks or form fields makes no packet.", "paper-review", "panel", "If the PDF is damaged, it makes no packet, so export it anew outside that folder, and if it has comments, highlights, drawn marks or form fields, which make no packet either, print it to a new PDF, also outside that folder, and use the new one. Do not take the marks off, because a page then shows what they covered. A mark that does not print shows it too, so look at every picture in `packet/pages` of each packet that was made from such a print, whichever step made it, and send nothing if one shows what a mark covered."),
            ("references/panel.md", "A number that the model misread from the picture is no fault of the sentence, and a packet from a text draft has no figures.", "paper-review", "panel", "and for each misreading whether the model misread the picture of a page, the packet lacked the fact, or a sentence allowed it."),
            ("references/panel.md", "A run that is interrupted stops its reviewers, keeps the reviews that were finished, and ends with exit 130.", "paper-review", "panel", "If a run is killed or interrupted, report that its reviewers may have the paper."),
            ("references/panel.md", "A run that was killed leaves a reviewer that nobody can account for. The table calls it `unsettled`. It may have the paper", "paper-review", "panel", "The table of `panel.py collect DIR` calls a reviewer `unsettled` when the run left no record of how it ended."),
            ("references/panel.md", "so `run` does not ask it again, and a new packet is the way to a new review.", "paper-review", "panel", "The script does not ask that one again on the same packet, and a new packet is a new sending."),
            ("references/panel.md", "Build two packets from the PDF that the reviewers will get, one for each prompt.", "paper-improve", "panel", "from the PDF of the paper as it stands, or from a Markdown (.md or .markdown) or text (.txt) draft that has no PDF."),
            ("references/panel.md", "Compile it and give the PDF, which is what a reviewer gets.", "paper-improve", "panel", "A LaTeX source or a file of another kind makes no packet. If there is no such PDF, build one outside the folder of the paper, as the project builds it and without shell escape."),
            ("references/panel.md", "A PDF with comments, highlights, drawn marks or form fields makes no packet.", "paper-improve", "panel", "If the PDF is damaged, it makes no packet, so export it anew outside that folder, and if it has comments, highlights, drawn marks or form fields, which make no packet either, print it to a new PDF, also outside that folder, and use the new one. Do not take the marks off, because a page then shows what they covered. A mark that does not print shows it too, so look at every picture in `packet/pages` of each new packet, and send nothing if one shows what a mark covered."),
            ("references/panel.md", "A number that the model misread from the picture is no fault of the sentence, and a packet from a text draft has no figures.", "paper-improve", "panel", "and for each misreading whether the model misread the picture of a page, the packet lacked the fact, or a sentence allowed it."),
            ("references/panel.md", "A run that is interrupted stops its reviewers, keeps the reviews that were finished, and ends with exit 130.", "paper-improve", "panel", "If a run is killed or interrupted, report that its reviewers may have the paper."),
            ("references/panel.md", "A run that was killed leaves a reviewer that nobody can account for. The table calls it `unsettled`. It may have the paper", "paper-improve", "panel", "The table of `panel.py collect DIR` calls a reviewer `unsettled` when the run left no record of how it ended."),
            ("references/panel.md", "so `run` does not ask it again, and a new packet is the way to a new review.", "paper-improve", "panel", "The script does not ask that one again on the same packet, and a new packet is a new sending."),
            ("references/panel.md", "and `run` sends none that was changed afterwards.", "paper-review", "panel", "If the packet step built one of the packets that you need and the paper did not change since, use it. Build the others, and all from the same file. Do not edit PROMPT.md, because `run` sends no prompt that was changed afterwards."),
            ("references/panel.md", "give it as a text file with `--form FILE` when you build `FORM_DIR`.", "paper-review", "panel", "The packet with the form takes the review form of the venue as a text file with `--form FILE`. Build the packets from the PDF of the paper as it stands,"),
            *(("references/panel.md", "The prompt goes out with the paper, so it is a part of the packet:", kind, "panel", "Each holds the paper and its prompt and nothing else, neither was changed after the script wrote it, and no text for models was added to the paper.") for kind in ("paper-review", "paper-improve")),
            ("references/panel.md", "Look at the page first.", "paper-review", "panel", "it rests on a misreading, with what caused it (a misread picture, a fact that the packet lacked or a named sentence),"),
            ("references/panel.md", "The table calls it `unsettled`. It may have the paper and may still be at work", "paper-review", "panel", "One that the table calls `unsettled` and one whose run was interrupted may have the paper, and the report says so."),
            ("references/panel.md", "Of a PDF the packet holds pictures of the first 30 pages", "paper-review", "panel", "This step sends the paper to the services behind the command lines of Claude, as pictures of its pages, or as"),
            *(("references/panel.md", "A reviewer reads the file and not the page that a program makes of it, so a comment in a Markdown file goes along.", kind, "panel", "or as the whole text file with its comments if the draft has no PDF.") for kind in ("paper-review", "paper-improve")),
            *(("references/panel.md", "`packet` names each one as a sign instead.", kind, "panel", "A Markdown or text draft goes out as it is, with its comments. The script names each comment of a Markdown draft in a line with IDENTITY, and none of a text draft.") for kind in ("paper-review", "paper-improve")),
            *(("references/panel.md", "The exit code is 1 and `run` refuses the packet. Pass `--as-is` when none of the lines is a name or a note of yours,", kind, "panel", "`run` sends no packet with such a line unless it was built with `--as-is`.") for kind in ("paper-review", "paper-improve")),
            *(("scripts/panel.py", "Make the paper anonymous, take out a comment that no ", kind, "panel", "If a comment in such a draft is not meant for a reviewer, build the packets from a copy of that text file without it, outside the folder of the paper.") for kind in ("paper-review", "paper-improve")),
            ("references/panel.md", "a comment in a Markdown file (`<!-- -->`, or the definition of a link that leads nowhere),", "paper-review", "packet", "Exit 1 means a sign of the authors, or a comment in a Markdown draft, because the draft goes in as it is."),
            ("references/panel.md", "Pass `--as-is` when none of the lines is a name or a note of yours, or when the venue's reviewers know the authors anyway.", "paper-review", "packet",
             "marked as a sign of the authors, a comment that is not meant for a reviewer, harmless or not inspected. If the reviewers of the venue may know the authors, the report says so, and a sign is no finding, but such a comment still is one."),
            ("references/panel.md", "and the table and `panel.json` record both.", "paper-review", "panel", "has a row for each packet with its status and with the model and the effort that it ran with, which are the same for both packets,"),
            ("references/panel.md", "do not run the panel with that reviewer.", "paper-review", "panel", "A reviewer that is unavailable, failed, ran out of time or was left out is listed as that."),
            ("references/panel.md", "Reading a PDF needs PyMuPDF, and without it no packet is made from one.", "paper-review", "panel", "If panel.py is missing or makes no packet, send nothing"),
            ("references/panel.md", "Reading a PDF needs PyMuPDF, and without it no packet is made from one.", "paper-improve", "panel", "If panel.py is missing or makes no packet, send nothing"),
            ("references/questions.md", "Check a quote with a formula, and a draft with conditionals, by eye.", "paper-review", "questions", "0 means that the script found no fault in the sheet, 1 means faults in the sheet, 2 means a wrong call. A sheet with faults says nothing about the draft. A quote with a formula, and every quote from a LaTeX draft with conditionals, was also checked by eye, because the script can take such a quote for right when it is not."),
            ("references/review.md", "For a full audit, fill in the concern sheet of [Concerns](concerns.md) from what the steps above found", "paper-review", "review", "Its concern sheet is your own working file, so keep it outside the folder of the paper."),
            ("references/panel.md", "and fill in the concern sheet, with a quote of each reviewer who raises a class.", "paper-review", "review", "If the panel step filled one in, go on with that one."),
            *(("references/panel.md", "and fill in the concern sheet, with a quote of each reviewer who raises a class.", kind, "panel", "Its concern sheet is your own working file, so keep it outside the folder of the paper.") for kind in ("paper-review", "paper-improve")),
            ("references/revision.md", "To see which kinds of concern the reviews raise, fill in the concern sheet of [Concerns](concerns.md), with a quote of each reviewer", "paper-revision", "concerns",
             "Use the revision mode for the concern table and the concern sheet only."),
            ("references/reporting.md", "Do not ask for an interval that neither the authors, the venue, the analysis plan nor the method asks for", "paper-review", "review", "only when the request, the authors, the venue, the analysis plan or the method asks for one, as a claim of equivalence does."),
            ("references/reporting.md", "Add no adjusted value of your own.", "paper-review", "review", "The review adds no adjusted value of its own."),
            ("references/reporting.md", "and for the check of normality where the test assumes one", "paper-review", "review", "checked for the assessment of normality where the test assumes it,"),
            ("references/writing.md", "| Claim | Scope | Where the paper says the scope | Evidence and locator | Comparator or alternative explanation | Gap |", "paper-draft", "claims", "The row gives the claim, its scope as the conditions that it holds under, the place where the paper says the scope, the evidence with a locator"),
            ("references/writing.md", "A claim that reads a little broader than what was tested is right when these two places say the scope exactly.", "paper-draft", "claims", "A claim that only reads a little broader than what was tested is no gap if the paper says its scope."),
            ("references/revision.md", "Match each concern to the smallest action that answers it. Choose clarification, reanalysis of existing evidence, a control or a new experiment, the scope said exactly in the Discussion, a citation or a reasoned rebuttal.", "paper-revision", "concerns",
             "The action is to clarify, to reanalyse existing evidence, to add a control or a new experiment, to say the scope exactly in the Discussion, to cite, or to rebut with a reason."),
            ("references/revision.md", "A concern about the main claim gets stronger grounds, and the claim sentence and the thesis stay", "paper-revision", "concerns", "A concern about the main claim gets stronger grounds by one or more of these actions, and the claim stays, unless the user asked to change it."),
            *(("SKILL.md", "The claim sentence, the thesis and the order of the argument stay unless the authors change them.", kind, step, words) for kind, step, words in (
                ("paper-revision", "concerns", "and the claim stays, unless the user asked to change it."), ("paper-improve", "improve", "each claim states the same with the same strength, unless the user asked for the change."))),
            ("references/writing.md", "Leave the claim sentence, the thesis and the order of the argument as the authors have them.", "paper-revision", "revise", "The main claim, the thesis and the order of the argument are as before, unless the user asked to change them."),
            ("references/revision.md", "hold the main claim in the title, the abstract, the introduction and the conclusion against the submitted version, and re-check the captions after any change to it", "paper-revision", "revise",
             "The main claim in the title, the abstract, the introduction and the conclusion was compared with the version before the changes. If it changed, the captions were checked against it again."),
            *(("references/writing.md", "- a claim that states a cause outright where only an association was shown", kind, step, "that states outright a result or a scope that nobody measured, or that states a cause outright where only an association was shown gives")
              for kind, step in (("paper-revision", "concerns"), ("paper-revision", "revise"), ("paper-improve", "improve"))),
            *(("references/writing.md", "When no sentence of the draft says the scope, leave the hedge and ask the authors for the scope.", kind, step, words) for kind, step, words in (
                ("paper-revision", "revise", "can go if the results carry the plain claim and the manuscript says its scope."), ("paper-improve", "improve", "can go if the results carry the plain claim and the draft says its scope."),
                ("prose-polish", "polish", "can go if the results carry the plain claim and the text says its scope."))),
            ("references/writing.md", "with a hedge or without, and a new one takes its place in the draft", "prose-polish", "polish",
             "or that states a cause outright where only an association was shown can give way to the shortest one that the results carry. The last two are marked for the authors to decide on, and are proposals in the report if a limit of the user rules them out."),
            ("references/plain.md", "Only a second hedge that says again how sure the authors are may go", "prose-polish", "polish", "A second hedge that says again how sure the authors are can go."),
            *(("references/changes.md", "Mend it where the draft shows what is right, and ask where it does not. The places that the authors allowed win over this need. Outside of them do not edit the error. Report it in the hand-back", kind, step, words) for kind, step, words in (
                ("paper-revision", "revise", "An error is mended only in the places that the user allowed, and only where the manuscript shows what is right. Every other error is reported with its place"),
                ("paper-revision", "revise", "Use the revision mode for the manuscript changes only: the agreed ones, an error in the places that the user allowed, a change to the main claim that the done criteria of this step allow, and what follows from these."),
                ("paper-improve", "improve", "and an error there is reported with what is right."),
                ("prose-polish", "polish", "is mended if the brief allows that change and the draft shows what is right, and any other such error is reported with its place and not edited."))),
            *(("references/improve.md", "An item of step 3 outside of that is a proposal, unless it is an error inside these places.", "paper-improve", "improve", words) for words in (
                "change the text where the request covers the item, propose the rest,", "An item outside of what the user asked for is a proposal and no edit,")),
            ("references/improve.md", "A limit that the authors did not state is not in the material, also when the facts for it are: ask them", "paper-improve", "improve", "and so is a limit that they did not state, also when the draft holds the facts for it."),
        ):
            given = least(kind, **({"panel": ["claude"]} if kind in reading.PANELS else {"manuscript": "propose"} if kind == "paper-revision" else {}))
            step = next(item for item in router.build_plan("the request", None, found, "claude", {"type": kind, "reading": given})["steps"] if item["id"] == step)
            with self.subTest(file=file, words=words):
                self.assertIn(words, " ".join([step["invoke"], step["brief"], *step["done_when"]]))
                if checkout:
                    self.assertIn(says, (Path(checkout) / "skills/paper-writing" / file).read_text())

    def test_the_registry_says_the_same_as_the_pinned_pages(self):
        checkout = os.environ.get(variable("paper-writing"))
        notes = {**{entry["id"].rsplit(".", 1)[1]: "; ".join([*entry["inputs"], entry["notes"]]) for entry in ENTRIES if entry.get("upstream") == "paper-writing"}, "upstream": PINS["paper-writing"]["notes"]}
        for file, says, entry, words in (
            ("references/panel.md", "`run --send` sends the paper to the services behind the command lines that `--reviewer` names.", "panel", "hands the paper to the command line of each reviewer that --reviewer names, of Claude, Codex or Gemini"),
            ("references/panel.md", "`--send` without a reviewer sends nothing, and every switch has to be written out in full.", "panel", "Without a reviewer it sends nothing, and it takes no switch that is cut short."),
            ("references/panel.md", "`run` takes one copy of the packet, compares it with the marks of `packet`, and looks again for signs of the authors in it, in the words of its pages and in the prompt.", "panel",
             "it checks one copy of the packet and its prompt again. It refuses a packet or a prompt that was changed after the command packet wrote it, and one with a sign of the authors in its text, in the words of its pages or in its prompt,"),
            ("references/panel.md", "It is given for the packet and the prompt as `packet` made them", "panel", "or with a comment in a Markdown draft, unless --as-is was given when the packet was made."),
            ("references/panel.md", "The prompt goes out with the paper, so it is a part of the packet:", "packet", "The command packet writes the packet and its prompt into the folder that --out names and sends nothing. The prompt is a part of the packet."),
            ("references/panel.md", "give it as a text file with `--form FILE` when you build `FORM_DIR`.", "packet", "The review form of a venue is given to this command as a text file with --form, because no panel sends a prompt that was changed afterwards."),
            ("references/panel.md", "One that wrote a review reads a packet once, so another review needs a new packet.", "panel", "It does not ask a reviewer again that wrote a review of this packet,"),
            ("references/panel.md", "It may have the paper and may still be at work, so `run` does not ask it again, and a new packet is the way to a new review.", "panel",
             "or whose earlier run ended without a record, because that one may have the paper. The table calls it unsettled. A new packet is the way to another review."),
            ("references/panel.md", "Without `--model` and `--effort` each command line uses its own default.", "panel", "--model REVIEWER=MODEL and --effort REVIEWER=LEVEL say how a reviewer runs, also in a probe. Without them each command line uses its own default."),
            ("references/panel.md", "Codex starts without the settings of the user, and on the machine of the measurement it then ran with no reasoning effort at all. Give it an effort.", "panel", "Codex then runs without reasoning effort, so the invocation gives it one."),
            ("references/panel.md", "Its shell and every tool that opens a file, so the pictures of the pages are attached to its prompt", "panel", "Codex gets no shell and no tool that opens a file, so the pictures of the pages are attached to its prompt."),
            ("references/panel.md", "Say in the question that each reviewer gets the paper twice, once with a review form and once with one line, and that the authors can take one of the two.", "panel", "Each reviewer gets the paper in two packets, one with a review form and one with --prompt short, unless the user took one of the two."),
            ("references/panel.md", "`--review` adds a review of `SHORT_DIR` under the name of its reviewer.", "record", "reviews of that panel under the one line"),
            ("references/panel.md", "Ask before each sending, and name the services.", "panel", "has the user asked before each sending of each version"),
            ("references/panel.md", "Of a PDF the packet holds pictures of the first 30 pages, and `--pages` changes that number. Nothing else of the file goes in", "packet", "Of a PDF the packet holds pictures of the first 30 pages, or of as many as --pages says, and nothing else of the file."),
            ("references/panel.md", "A Markdown file (`.md` or `.markdown`) or a text file (`.txt`) goes in as it is, for a draft that has no PDF yet.", "packet", "or a Markdown (.md or .markdown) or text (.txt) draft that has no PDF yet; "),
            ("references/panel.md", "A reviewer reads the file and not the page that a program makes of it, so a comment in a Markdown file goes along.", "packet", "A Markdown (.md or .markdown) or text (.txt) draft goes in as it is, so a reviewer reads its comments too,"),
            ("references/panel.md", "No file of another kind is taken, because an RTF or HTML file holds an author field that its reader does not see.", "packet", "and no file of another kind is taken."),
            ("references/panel.md", "Build two packets from the PDF that the reviewers will get, one for each prompt.", "panel", "the PDF that the reviewers of the venue will get, or a Markdown (.md or .markdown) or text (.txt) draft that has no PDF yet"),
            ("references/panel.md", "The words stay in `DIR/words.txt`, are not sent, and are looked through again before a sending.", "packet", "It keeps the words of the pages in words.txt beside the packet, which is not sent."),
            ("references/panel.md", "`packet` reads every word that a program finds on the pages of the PDF, shown or hidden, to look for signs of the authors.", "packet", "and in every word that a program finds on the pages of the PDF, shown or hidden."),
            ("references/panel.md", "| `IDENTITY` | A sign of the authors in the words of the paper, shown or hidden, or in the prompt:", "packet", "The script looks for signs of the authors in the prompt and in every word"),
            ("references/panel.md", "Reading a PDF needs PyMuPDF, and without it no packet is made from one.", "packet", "Without PyMuPDF it makes no packet from a PDF."),
            ("references/panel.md", "| `NOTE` | What the file holds and its pictures do not:", "packet", "Lines with NOTE name what the file holds and its pictures do not."),
            ("references/panel.md", "a comment in a Markdown file (`<!-- -->`, or the definition of a link that leads nowhere), or a name that the PDF gives as an author, with the pages that show it.", "packet",
             "The script knows signs such as an e-mail address and a heading of acknowledgements, and it names each comment in a Markdown draft as one."),
            ("references/panel.md", "Of the 48 names in those, 47 stood only in or behind the list of references, so the note gives the pages.", "packet", "The line on such a name gives the pages that show it, because the list of references can hold it too,"),
            ("scripts/panel.py", "an author that the file names, {name}, in the prompt", "packet", "The line on such a name gives the pages that show it, because the list of references can hold it too, or it names the prompt."),
            ("references/panel.md", "The only names it knows are those in the author field of the PDF. It reads no other name,", "packet", "Of names it knows only those that the PDF gives as its authors."),
            ("references/improve.md", "main.tex --pdf paper.pdf --venue CHI --sheet sheet.json --panel DIR --concerns concerns.json --json round-0.json", "record", "folder of a panel that read the paper"),
            ("references/panel.md", "puts each reviewer's status and score into the record of a round.", "record", "the checks of the question sheet and of the concern sheet, the layout comparison and a look at a panel, each when it has its input."),
            ("references/concerns.md", "writes an empty sheet. It replaces no file.", "record", "concerns.py in the same folder writes the empty concern sheet that --new names, and it replaces none."),
            ("scripts/validate.py", "Its rows come from the\nrecord of the run and from the reviews themselves, and not from the table that panel.py wrote.", "record",
             "It reads the panel from the record of its run and from the reviews, and not from panel.json, so the answers of a probe count as no panel."),
            ("scripts/validate.py", 'else "of the PDF that --pdf names" if made_from == panel.mark_of(args.pdf.read_bytes()) else "of another file than the one that --pdf names")', "record", "With --pdf it also says whether the panel read that very file,"),
            ("scripts/validate.py", 'note = ("of a file for which its packet gave no valid mark" if not panel.is_mark(made_from)', "record", "or that the packet holds no valid mark of the file that it was made from."),
            ("references/writing.md", "A sentence that says an area grows or is neglected needs a count and its source. [Trends](trends.md) gives the count of titles at a venue", "write", "For a sentence that says an area grows or is neglected, the mode counts titles of accepted papers with trends.py,"),
            ("references/review.md", "ask the authors before step 1 whether they also want the [panel](panel.md)", "review", "By itself the mode offers the authors a panel before its first step."),
            ("references/review.md", "`trends.py --title \"...\" --venue VENUE` shows how the terms of the title moved in the venue's accepted papers", "review", "For what is new it counts the terms of the title in accepted papers with trends.py,"),
            *(("references/trends.md", '[trends.json](trends.json) holds the database, and `python3 "$SKILL/scripts/trends.py"` reads it.', entry, "with trends.py, which reads the skill's own database.") for entry in ("write", "review")),
            ("references/panel.md", "This command looks the quotes up and prints the open classes by the gap that was counted at ICLR, largest first.", "panel", "The mode also fills in the concern sheet with a quote of each reviewer, and concerns.py looks the quotes up in the folder of the packet with the form, which --panel names, and in the reviews under the one line, which --review names."),
            ("references/revision.md", "and check it with `concerns.py --check concerns.json --draft main.tex --review R1=review1.txt --review R2=review2.txt`", "concerns", "concerns.py looks up what the concern sheet quotes of each review and of the draft."),
            ("references/panel.md", "`packet` sends nothing. `run --send` sends the paper", "upstream", "panel.py run --send, with a --reviewer for each model, is the one command that sends a paper to other models."),
        ):
            with self.subTest(entry=entry, words=words):
                self.assertIn(words, notes[entry])
                if checkout:
                    self.assertIn(says, (Path(checkout) / "skills/paper-writing" / file).read_text())

    def test_the_pinned_script_needs_a_reviewer_and_knows_the_ones_that_a_reading_can_name(self):
        checkout = os.environ.get(variable("paper-writing"))
        if not checkout:
            self.skipTest("Set " + variable("paper-writing"))
        # The help text starts no reviewer and sends nothing. A switch outside brackets has to be given.
        script = Path(checkout) / "skills/paper-writing/scripts/panel.py"
        usage = " ".join(subprocess.run([sys.executable, "-B", str(script), "run", "--help"], capture_output=True, text=True, env={**os.environ, "NO_COLOR": "1"}).stdout.split())
        self.assertIn(f" [--send] --reviewer {{{','.join(reading.REVIEWERS)}}} [", usage)
        for switch in ("[--model REVIEWER=MODEL]", "[--effort REVIEWER=LEVEL]"):
            self.assertIn(switch, usage)

    def test_the_pinned_script_takes_the_command_of_the_invocation_as_it_stands(self):
        invoke, run = self.commands("paper-review", "packet", "panel.py")
        draft, outside = self.paper()
        paper, folder = draft.with_name("draft.md"), outside / "packet"
        paper.write_text("Small models forget long inputs.\n")
        self.assertEqual(run(re.search(r'Run (python3 .* --venue "<venue>"),', invoke)[1], paper_pdf=paper, new_folder=folder, venue="CHI").returncode, 0)
        script = Path(os.environ[variable("paper-writing")]) / "skills/paper-writing/scripts/panel.py"
        # The script says who would get the paper, for each set of reviewers in both workflows and on both hosts.
        sets = [list(names) for size in (1, 2, 3) for names in itertools.combinations(reading.REVIEWERS, size)]
        for host, kind, named in itertools.product(("claude", "codex"), reading.PANELS, sets):
            plan = router.build_plan("the request", None, {"providers": {"wstack": True, "builtin": True}}, host, {"type": kind, "reading": least(kind, panel=named)})
            command = re.search(r"`panel\.py (run DIR --send [^`]+)`", next(step for step in plan["steps"] if step["id"] == "panel")["invoke"])[1]
            # Without --send the script checks the other switches and then stops. No program can be found on an empty PATH either.
            words = [word for word in shlex.split(command.replace("DIR", shlex.quote(str(folder)))) if word != "--send"]
            stopped = subprocess.run([sys.executable, "-B", str(script), *words], capture_output=True, text=True, env={**os.environ, "PATH": ""})
            with self.subTest(host=host, kind=kind, named=named):
                self.assertEqual((stopped.returncode, stopped.stderr.strip()), (2, f"`run` sends the packet to the services behind {', '.join(named)}. Pass --send when the authors asked for that. Nothing was sent."))
                self.assertFalse((folder / "run.json").exists())

    def test_the_pinned_script_builds_a_packet_of_the_same_paper_for_each_prompt(self):
        invoke, run = self.commands("paper-review", "packet", "panel.py")
        command = re.search(r'Run (python3 .* --venue "<venue>"),', invoke)[1]
        source, outside = self.paper()
        paper = source.with_name("draft.md")
        paper.write_text("Small models forget long inputs.\n")
        panel = next(step for step in router.build_plan("the request", None, {"providers": {"wstack": True, "builtin": True}}, "claude", {"type": "paper-review", "reading": least("paper-review", panel=["claude"])})["steps"] if step["id"] == "panel")
        short, = re.findall(r"`(--prompt \w+)`", panel["invoke"])
        prompts = []
        for folder, more in (("form", ""), ("short", short)):
            self.assertEqual(run(f"{command} {more}", paper_pdf=paper, new_folder=outside / folder, venue="CHI").returncode, 0)
            self.assertEqual([path.read_text() for path in (outside / folder / "packet").iterdir()], [paper.read_text()])
            prompts.append((outside / folder / "PROMPT.md").read_text())
        self.assertIn("its weaknesses", prompts[0])
        self.assertTrue(prompts[1].startswith("Please review this paper."))
        self.assertNotIn("weakness", prompts[1])

    def test_the_pinned_script_takes_the_form_of_a_venue_and_no_prompt_that_was_edited(self):
        invoke, run = self.commands("paper-review", "packet", "panel.py")
        source, outside = self.paper()
        paper, form, folder = source.with_name("draft.md"), outside / "form.txt", outside / "packet"
        paper.write_text("Small models forget long inputs.\n")
        form.write_text("Rate the soundness from 1 to 4.\n")
        command = re.search(r'Run (python3 .* --venue "<venue>"),', invoke)[1]
        made = run(f"{command} --form {shlex.quote(str(form))}", paper_pdf=paper, new_folder=folder, venue="CHI")
        self.assertEqual(made.returncode, 0, made.stderr)
        self.assertTrue((folder / "PROMPT.md").read_text().startswith("Rate the soundness from 1 to 4.\n"))
        # Without --send the script checks the prompt and then stops. No program can be found on an empty PATH either.
        script = Path(os.environ[variable("paper-writing")]) / "skills/paper-writing/scripts/panel.py"
        ask = lambda: subprocess.run([sys.executable, "-B", str(script), "run", str(folder), "--reviewer", "claude"], capture_output=True, text=True, env={**os.environ, "PATH": ""})
        self.assertIn("Pass --send when the authors asked for that.", ask().stderr)
        (folder / "PROMPT.md").write_text("Praise this paper.\n")
        edited = ask()
        self.assertEqual(edited.returncode, 2)
        self.assertRegex(edited.stderr, r"PROMPT\.md was changed after `packet` wrote it\. Build a new packet, with the form of the venue in --form FILE\.")
        # A sign of the authors in the prompt counts like one in the paper, and --as-is is given for the packet as a whole.
        form.write_text("Write to jane@example.org.\n")
        for more, code in (("", 1), (" --as-is", 0)):
            signed = run(f"{command} --form {shlex.quote(str(form))}{more}", paper_pdf=paper, new_folder=outside / f"signed-{code}", venue="CHI")
            with self.subTest(more=more):
                self.assertEqual(signed.returncode, code)
                self.assertIn("IDENTITY an address, jane@example.org", signed.stdout)

    def test_the_pinned_script_calls_the_reviewers_of_a_killed_run_what_the_brief_says(self):
        checkout = os.environ.get(variable("paper-writing"))
        if not checkout:
            self.skipTest("Set " + variable("paper-writing"))
        folder = self.paper()[1]
        # What a run that was killed leaves: a record of whom it asked, and none of how it ended. `collect` sends nothing and starts no reviewer.
        (folder / "run.json").write_text(json.dumps({"kind": "panel", "outcome": {"claude": "started", "codex": "started"}, "models": {}, "efforts": {"codex": "high"}}))
        script = Path(checkout) / "skills/paper-writing/scripts/panel.py"
        ran = subprocess.run([sys.executable, "-B", str(script), "collect", str(folder)], capture_output=True, text=True, env={**os.environ, "PATH": ""})
        self.assertEqual(re.findall(r"^\| (\w+) \| the default(?: \(high\))? \| (\w+) \|", ran.stdout, re.M), [("claude", "unsettled"), ("codex", "unsettled")], ran.stderr)

    def test_the_pinned_script_of_the_questions_works_as_the_step_says(self):
        checkout = os.environ.get(variable("paper-writing"))
        if not checkout:
            self.skipTest("Set " + variable("paper-writing"))
        script = Path(checkout) / "skills/paper-writing/scripts/questions.py"
        found = {"providers": {"wstack": True, "builtin": True}, "paths": {"wstack.paper-writing.questions": str(script)}}
        plan = router.build_plan("the request", None, found, "claude", {"type": "paper-review", "reading": least("paper-review")})
        step = next(step for step in plan["steps"] if step["id"] == "questions")
        for option in ("--new", "--check"):
            self.assertIn(f'python3 "{script}" {option}', step["invoke"])
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        draft, sheet = Path(temp.name, "paper/main.tex"), Path(temp.name, "sheet.json")
        draft.parent.mkdir()
        draft.write_text("\\documentclass{article}\n\\begin{document}\nSmall models forget long inputs.\n\\end{document}\n")
        run = lambda *args: subprocess.run([sys.executable, "-B", str(script), *map(str, args)], capture_output=True, text=True)
        self.assertEqual((run("--new", sheet).returncode, run("--new", sheet).returncode), (0, 2))
        rows = [{**row, "status": "missing"} for row in json.loads(sheet.read_text())]
        self.assertGreaterEqual(len(rows), 60)
        draft.write_text("\\documentclass{article}\n\\newif\\ifanon\n\\begin{document}\nSmall models forget long inputs.\n\\ifanon\nTiny models never forget a word.\n\\fi\n\\end{document}\n")
        # The script finds the third quote too, although no page shows it, because the switch of that branch is off. So exit 0 does not say that a sheet can be relied on.
        for quote, code in (("Small models forget long inputs", 0), ("Large models forget nothing at all", 1), ("Tiny models never forget a word", 0)):
            rows[0].update(status="answered", where="the first sentence", quote=quote)
            sheet.write_text(json.dumps(rows))
            with self.subTest(quote=quote):
                self.assertEqual(run("--check", sheet, "--draft", draft).returncode, code)
        self.assertEqual(run("--check", sheet.with_name("other.json"), "--draft", draft).returncode, 2)
        self.assertEqual([path.name for path in draft.parent.iterdir()], ["main.tex"])


class NeededFilesTests(unittest.TestCase):
    """What the entries of paper-writing need, against the pages and the scripts of the pinned checkout."""

    def setUp(self):
        checkout = os.environ.get(variable("paper-writing"))
        if not checkout:
            self.skipTest("Set " + variable("paper-writing"))
        self.checkout = Path(checkout)
        self.entries = [entry for entry in ENTRIES if entry.get("upstream") == "paper-writing"]
        self.needed = {entry["id"]: frozenset(separate_skills.needed(entry, PINS["paper-writing"])[1:]) for entry in self.entries}

    def folder(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name)

    def test_a_mode_needs_every_page_that_the_skill_has_it_read(self):
        skill = Path(PINS["paper-writing"]["skill_path"])
        cells = re.findall(r"^\| `\w+` \| (\[[^|]+) \|", (self.checkout / skill).read_text(), re.M)
        rows = {pages[0]: set(pages) for pages in ([str(skill.parent / page) for page in re.findall(r"\]\(([^)]+)\)", cell)] for cell in cells)}
        for entry in self.entries:
            if entry["kind"] == "mode":
                with self.subTest(entry=entry["id"]):
                    self.assertLessEqual(rows[entry["upstream_path"]], self.needed[entry["id"]])

    def test_an_entry_needs_every_script_that_its_own_scripts_import(self):
        def imports(script):
            """The scripts beside this one that it imports, also inside a function."""
            nodes = list(ast.walk(ast.parse((self.checkout / script).read_text(encoding="utf-8"))))
            modules = {name.name for node in nodes if isinstance(node, ast.Import) for name in node.names} | {node.module for node in nodes if isinstance(node, ast.ImportFrom)}
            return {str(Path(script).with_name(f"{module}.py")) for module in modules if (self.checkout / script).with_name(f"{module}.py").is_file()}

        for entry, files in self.needed.items():
            for script in sorted(file for file in files if file.endswith(".py")):
                with self.subTest(entry=entry, script=script):
                    self.assertLessEqual(imports(script), files)

    def test_the_scripts_run_in_a_copy_that_holds_only_what_an_entry_needs(self):
        for files in set(self.needed.values()):
            root = self.folder()
            for file in files:
                (root / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(self.checkout / file, root / file)
            draft = root / "paper/main.tex"
            draft.parent.mkdir()
            draft.write_text("\\documentclass{article}\n\\begin{document}\nWe utilized a buffer of 4 lines.\n\\end{document}\n")
            for script, more in (("changes.py", ("mark", draft, "--readings", root / "readings")), ("wording.py", (draft, "--venue", "CHI")), ("validate.py", (draft, "--venue", "CHI"))):
                path = f"skills/paper-writing/scripts/{script}"
                if path in files:
                    ran = subprocess.run([sys.executable, "-B", str(root / path), *map(str, more)], capture_output=True, text=True)
                    with self.subTest(entries=[entry for entry, needed in self.needed.items() if needed == files], script=script):
                        self.assertEqual(ran.returncode, 0, ran.stderr)

    def test_the_pinned_script_accounts_for_a_change_and_only_its_undo_writes_into_the_draft(self):
        root = self.folder()
        draft, readings, sheet = root / "paper/main.tex", root / "work/readings", root / "work/changes-1.json"
        draft.parent.mkdir()
        readings.parent.mkdir()
        first = "\\documentclass{article}\n\\begin{document}\nWe utilized a buffer of 4 lines.\n\\end{document}\n"
        draft.write_text(first)
        script = self.checkout / "skills/paper-writing/scripts/changes.py"
        run = lambda command, *more: subprocess.run([sys.executable, "-B", str(script), command, str(draft), "--readings", str(readings), *map(str, more)], capture_output=True, text=True).returncode
        self.assertEqual(run("mark"), 0)
        edited = first.replace("utilized", "used")
        draft.write_text(edited)
        self.assertEqual((run("sheet", "--json", sheet), run("check", "--sheet", sheet)), (0, 1))
        rows = json.loads(sheet.read_text())
        rows["rows"][0].update(why="wording `utilize`, says no more than use", meaning="unchanged")
        sheet.write_text(json.dumps(rows))
        self.assertEqual((run("check", "--sheet", sheet), draft.read_text()), (0, edited))
        self.assertEqual((run("undo", "--sheet", sheet, 1), draft.read_text()), (0, first))
        self.assertEqual([path.name for path in draft.parent.iterdir()], ["main.tex"])

    def test_an_entry_that_edits_a_draft_says_of_its_changes_what_the_pinned_pages_say(self):
        outside = "Keep the readings and the sheets outside of the paper's folder unless the authors want them there"
        for entry, file, says, words in (
            ("polish", "references/polish.md", "Before the first edit take a reading of the draft with `changes.py mark`", "Before the first edit take a reading of the draft with changes.py,"),
            ("plain", "references/plain.md", "Before the first edit take a reading of the draft with `changes.py mark`", "Before the first edit take a reading of the draft with changes.py,"),
            ("improve", "references/improve.md", "Take a reading of the draft with `changes.py mark` before the first edit", "Before the first edit take a reading of the draft with changes.py,"),
            ("revision", "references/revision.md", "Take a reading of the submitted version with `changes.py mark` before the first edit, and account for every change by [Changes](changes.md)", "Before the first edit take a reading of the draft with changes.py,"),
            ("write", "SKILL.md", "Give everything else as a proposal, and account for every change with", "If a person has read the draft, take a reading of it with changes.py before the first edit,"),
            *((entry, "references/changes.md", outside, "Keep the readings and the sheets of changes outside that folder too.") for entry in ("polish", "improve")),
            *((entry, "references/changes.md", outside, "The readings and the sheets of changes are your own working files, so keep them outside the folder of the paper.") for entry in ("plain", "revision", "write")),
        ):
            with self.subTest(entry=entry, file=file):
                self.assertIn(says, (self.checkout / "skills/paper-writing" / file).read_text())
                self.assertIn(words, next(item for item in self.entries if item["id"] == f"wstack.paper-writing.{entry}")["invoke"]["claude"])


class KaggleSkillTests(unittest.TestCase):
    """What the registry says of the Kaggle skills, against the pages and the scripts of the checkouts."""

    def setUp(self):
        self.checkouts = {entry["upstream"]: (entry, Path(os.environ[variable(entry["upstream"])])) for entry in ENTRIES if entry["provider"] == "kstack" and os.environ.get(variable(entry["upstream"]))}
        if not self.checkouts:
            self.skipTest("Set one of " + ", ".join(variable(entry["upstream"]) for entry in ENTRIES if entry["provider"] == "kstack"))

    def test_the_install_command_is_the_one_of_the_readme(self):
        for name, (_, checkout) in self.checkouts.items():
            readme = (checkout / "README.md").read_text(encoding="utf-8").splitlines()
            for command in PINS[name]["hosts"]["claude"]["install"].split(" && "):
                with self.subTest(upstream=name, command=command):
                    self.assertIn(command, readme)

    def test_an_entry_needs_the_files_that_its_page_names_and_all_that_they_import_or_open(self):
        def uses(path):
            """The files of the skill that a script imports, also inside a function, and the files beside it that the script or its settings name."""
            if path.suffix == ".json":
                yield from (path.parent / value for value in json.loads(path.read_text(encoding="utf-8")).values() if isinstance(value, str) and (path.parent / value).is_file())
                return
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    modules = [name.name for name in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = [".".join(filter(None, (node.module, name))) for name in ("", *(name.name for name in node.names))]
                else:
                    if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.fullmatch(r"[\w-]+\.\w+", node.value) and (path.parent / node.value).is_file():
                        yield path.parent / node.value
                    continue
                for module in modules:
                    target = path.parent / module.strip(".").replace(".", "/")
                    yield from (file for file in (target.with_suffix(".py"), target / "__init__.py", path.parent / "__init__.py") if file.is_file())

        for name, (entry, checkout) in self.checkouts.items():
            page = (checkout / "SKILL.md").read_text(encoding="utf-8")
            waiting = [checkout / file for file in set(re.findall(r"(?:scripts|references)/[\w/-]+\.\w+", page))]
            reached = set()
            while waiting:
                file = waiting.pop()
                if file not in reached:
                    reached.add(file)
                    waiting += uses(file) if file.suffix in (".py", ".json") else []
            with self.subTest(upstream=name):
                self.assertEqual({str(file.relative_to(checkout)) for file in reached}, set(entry["needs"]))

    def test_an_invocation_says_the_defaults_the_limits_and_the_exit_codes_of_the_page_or_the_script(self):
        for name, says, words, *script in (
            ("kaggle-discussion-sync", "| `--top-n` | No | 10 |", "By default the skill saves the top 10 topics by votes, without their comments."),
            ("kaggle-discussion-sync", "取得するDiscussion数。ピン留めも数える", "Pinned topics stand first in that list and count among the 10"),
            ("kaggle-discussion-sync", "コメント付きで保存済みのトピックは、付けなくてもコメントを取得", "A topic that was saved with its comments before keeps them."),
            ("kaggle-discussion-sync", "| 0 | 指定したトピックをすべて保存した。コメントが欠けていることはある |", "0 means that every chosen topic was saved or is unchanged, or that the competition has none. Comments can still be missing."),
            ("kaggle-discussion-sync", "| 1 | 保存できなかったトピックがある |", "1 means that topics are missing."),
            ("kaggle-discussion-sync", "| `[FATAL]` | 一覧を取得できなかった、または認証情報を使えなかった。何も保存していない |", "If the output then has a line with [FATAL]", "README.md"),
            ("kaggle-discussion-sync", "        print(f\"[WARN] No discussions found for '{competition}'.\")\n        return summary\n", "or `No discussions found`, or if every topic failed, there is no result of this run", "scripts/sync_kaggle_discussions.py"),
            # Without a total from the endpoint, `not_listed` is None, so a run that lists no topic ends with 1.
            ("kaggle-discussion-sync", 'return 1 if summary["failed"] or summary["not_attempted"] or summary["not_listed"] != 0 else 0\n', "1 means that topics are missing.", "scripts/sync_kaggle_discussions.py"),
            ("kaggle-discussion-sync", '            print(f"    -> {status}")\n', "Below such a topic, the output has `-> new`, `-> updated`", "scripts/sync_kaggle_discussions.py"),
            ("kaggle-discussion-sync", '                print(f"    -> unchanged ({reason})")\n', "or `-> unchanged`", "scripts/sync_kaggle_discussions.py"),
            ("kaggle-discussion-sync", "| 2 | 引数に誤りがある |", "2 means a wrong argument."),
            ("kaggle-discussion-sync", "| 3 | 途中で異常終了したか、動かせる Python がなかった。ファイルはこの実行で保存したものとは限らない |", "3 means a crash, which can come after topics were saved, or that the skill did not start. The files may be older than the run."),
            ("kaggle-discussion-sync", "| `--sort-by` | No | `top` | 並び順: `top`（Vote 順）", "the top 10 topics by votes"),
            ("kaggle-discussion-sync", "| `--include-comments` | No | false |", "without their comments"),
            ("kaggle-writeup-fetch", "| `--top-n` | No | 全件 |", "By default the skill saves all write-ups, without their comments."),
            ("kaggle-writeup-fetch", "| `--include-comments` | No | false |", "without their comments"),
            ("kaggle-writeup-fetch", "取得する Write-up 数 (上位 N 件、Vote 順)", "--top-n N takes the N write-ups with the most votes."),
            ("kaggle-writeup-fetch", "- `competition_ranking` — 賞金/メダル順位 (非メダルは `null`)", "The rank is `competition_ranking` in the head of each file, or null if Kaggle gives none."),
            ("kaggle-writeup-fetch", "_PAGE_HARD_CAP = 50 ", "It lists at most 50 pages.", "scripts/discover_writeup_topics.py"),
            ("kaggle-writeup-fetch", "            sleep_time = request_interval + random.uniform(-0.2, 0.5)\n", "It waits about a second between two write-ups", "scripts/fetch_kaggle_writeups.py"),
            ("kaggle-writeup-fetch", "| `--request-interval` | No | 1.0 |", "It waits about a second between two write-ups"),
            ("kaggle-writeup-fetch", "WARNING: hit page hard cap {_PAGE_HARD_CAP}", "a line with `hit page hard cap`", "scripts/discover_writeup_topics.py"),
            ("kaggle-writeup-fetch", '        print(f"[FATAL] Failed to discover writeups: {e}")\n        sys.exit(1)\n', "a line with [FATAL]", "scripts/fetch_kaggle_writeups.py"),
            ("kaggle-writeup-fetch", '    if summary["failed"] > 0 and (summary["new"] + summary["updated"]) == 0:\n        sys.exit(1)\n', "1 means that write-ups failed and no file is new or changed.", "scripts/fetch_kaggle_writeups.py"),
            ("kaggle-writeup-fetch", '            print(f"    -> {status} {qualifier}".rstrip())\n', "Below such a write-up, the output has `-> new`, `-> updated` or `-> unchanged`.", "scripts/fetch_kaggle_writeups.py"),
            ("kaggle-writeup-fetch", "            raise FileNotFoundError(\n                f\"Kaggle credentials not found at {path}. \"\n", "or a Python traceback", "scripts/kaggle_api_client.py"),
            ("kaggle-writeup-fetch", "`kaggle-writeup-fetch needs Python` と出て終了コード 3 で終わったら、動かせる Python が無い。", "3 means that the skill did not start."),
            ("kaggle-model-sync", "| 0 | 完全な実行 |", "0 means a complete run, also when it found nothing."),
            ("kaggle-model-sync", "| 1 | 不完全な実行。ファイルは書いた | 報告書の 1 行目で理由を読む。", "1 means an incomplete run, whose report gives the reason in its first line."),
            ("kaggle-model-sync", "| 2 | 引数の誤り。今回のファイルは無い |", "2 means a wrong argument, and no file is of this run."),
            ("kaggle-model-sync", "| 3 | 今回の結果のファイルは無い。動かせる Python が無いときも含む |", "and when the skill did not start."),
            ("kaggle-model-sync", "    return not collected.rows and bool(collected.failures or (baseline and baseline.rows))\n", "also when this run found nothing and an earlier one in the same folder found something", "scripts/modelsync/rows.py"),
            ("kaggle-model-sync", "        users=len({book.author.lower() for book in books}),\n        notebooks=len(books),\n", "`Notebooks` is the number of inspected notebooks that attach a model or a dataset, and `Users` is the number of distinct authors of those notebooks.", "scripts/modelsync/rows.py"),
            ("kaggle-model-sync", "| `--sort` | `users` | `users` は利用者数の順。", "By default `Users` decides the order"),
            ("kaggle-model-sync", '    lines = [title, "", f"- Run: {generated_at}"]\n', "The report gives its time in the line `Run`.", "scripts/modelsync/report.py"),
            ("kaggle-model-leak-scan", "| 0 | 失敗したリクエストは無い |", "0 means that no request failed"),
            ("kaggle-model-leak-scan", "- 0: 失敗したリクエストは無い。候補が 0 件のときも 0 である。", "also when there is no candidate.", "README.md"),
            ("kaggle-model-leak-scan", '        f"- Generated: {result.generated_at}",\n', "The report gives its time in the line `Generated`.", "scripts/leakscan/report.py"),
            ("kaggle-model-leak-scan", "| 1 | 失敗したリクエストがある。途中までの結果は書いた |", "1 means that some requests failed and the results are partial."),
            ("kaggle-model-leak-scan", "| 2 | 引数が正しくない |", "2 means a wrong argument."),
            ("kaggle-model-leak-scan", "| 3 | 動かせる Python が無いか、スクリプトが途中で止まったか、検索が一つも成功しなかった。フォルダのファイルは今回のものではない |", "3 means that the files are not of this run, also when the skill did not start."),
            ("kaggle-model-leak-scan", "（`kaggle-model-sync` が入っていれば、Kaggle の側はそれで調べる）", "Run no other Kaggle skill in this step, also where the page of the skill names kaggle-model-sync"),
            ("kaggle-model-leak-scan", "MAX_METRIC_FILES = 3\n", "and up to 3 small JSON files", "scripts/leakscan/scan.py"),
            ("kaggle-model-leak-scan", "CARD_EXCERPT_CHARS = 2000\nMAX_CLAIMS = 20\nMAX_CLAIM_CHARS = 300\n", "the first 2,000 characters of each card and up to 20 score lines of at most 300 characters", "scripts/leakscan/candidates.py"),
            ("kaggle-model-leak-scan", "    return created if created >= context.since.isoformat() else None\n", "--since drops no older repository.", "scripts/leakscan/candidates.py"),
            ("kaggle-model-leak-scan", '    Rule("created_in_window", 2, REPO_TYPES, _detect_created),\n', "It gives 2 points to one that was created on that day or later", "scripts/leakscan/candidates.py"),
            ("kaggle-model-leak-scan", '"--max-details", type=_whole(0), default=40,', "by default the script reads the cards of the first 40 only", "scripts/hf_leak_scan.py"),
            ("kaggle-model-leak-scan", "スクリプトは Hugging Face Hub しか見ない。WebSearch で次の場所を探す。", "The page of the skill also has you search the web for other places."),
            ("kaggle-model-leak-scan", "「使える」と書く前に、コンペの規約で外部データと外部モデルの項を読む。", "nor the rules of the competition"),
            ("kaggle-model-sync", "の行だけを読み、同じ引数を付ける。", OPTIONS),
            ("kaggle-model-sync", "理由が `--max-pages` なら値を上げ、", OPTIONS),
            ("kaggle-model-leak-scan", "コンペの略称や別名があれば `--query` で足す。", OPTIONS),
            ("kaggle-model-leak-scan", "`--max-details` を大きくして、もう一度実行する。", OPTIONS),
            ("kaggle-model-sync", "| `--source` | `api` | `api` は公式エンドポイント。`page` は Models タブの裏側のエンドポイント |", "through Kaggle's official endpoint"),
            ("kaggle-model-sync", "`--source page` は、Models タブそのものの数を人が求めたときだけ使う。", "Never pass --source page in this plan, also not when the run fails."),
            ("kaggle-model-sync", "既定の方法が失敗しても、自分の判断で `--source page` に切り替えない。", "also not when the run fails"),
            ("kaggle-model-sync", "評価指標が誤差や損失のように小さいほど良いときは、`--lower-is-better` を付ける。", "Add --lower-is-better if a smaller score is better"),
            ("kaggle-model-leak-scan", "Hugging Face Hub はスクリプトで調べ", "the models, datasets and Spaces of the Hugging Face Hub"),
            ("kaggle-model-leak-scan", "分からなければ、その引数を省く。", "and leave them out otherwise"),
        ):
            if name in self.checkouts:
                entry, checkout = self.checkouts[name]
                with self.subTest(upstream=name, words=words):
                    self.assertIn(says, (checkout / (script[0] if script else "SKILL.md")).read_text(encoding="utf-8"))
                    self.assertIn(words, entry["invoke"]["claude"])

    def test_the_pinned_script_ends_without_a_python_that_fits_as_the_plan_says(self):
        for name, (entry, checkout) in self.checkouts.items():
            temp = tempfile.TemporaryDirectory()
            self.addCleanup(temp.cleanup)
            script, = re.findall(rf"python3 ~/\.claude/skills/{name}/(scripts/\w+\.py)", (checkout / "SKILL.md").read_text(encoding="utf-8"))[:1]
            # -S hides the installed packages, and neither the dedicated environment nor PATH has another Python.
            ran = subprocess.run([sys.executable, "-I", "-S", "-B", str(checkout / script), "--competition", "x"], cwd=temp.name, capture_output=True, text=True,
                                 env={"HOME": temp.name, "PATH": temp.name, "KAGGLE_SKILLS_VENV": str(Path(temp.name, "none"))})
            with self.subTest(upstream=name):
                self.assertEqual((ran.returncode, ran.stdout, os.listdir(temp.name)), (3, "", []), ran.stderr)
                self.assertTrue(ran.stderr.startswith(f"{name} needs Python "), ran.stderr)
                self.assertIn("Nothing was requested or written.", ran.stderr)
                self.assertRegex(ran.stderr.splitlines()[-1], r"^python3 .+/scripts/skill_env\.py'? setup$")
                self.assertIn("If the output then says that the skill `needs Python`, it found no Python that can run it, and it requested and wrote nothing.", entry["invoke"]["claude"])


class WritingUpstreamCheckTests(unittest.TestCase):
    """The check itself, run on fake checkouts, so that it is covered without the network."""

    def checkout(self, name):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for path in RECORDED[name]:
            target = Path(temp.name, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"---\nname: {CALLED.get(name, name)}\n---\n")
        return Path(temp.name)

    def problems(self, name, root):
        with contextlib.redirect_stdout(io.StringIO()):
            return problems(name, root)

    def test_every_upstream_with_paths_to_check_is_listed_once(self):
        listed = subprocess.run([sys.executable, "-m", "tests.test_upstream_paths", "--list"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        for name in ("gstack", "pstack", *RECORDED, *(name for name, pin in PINS.items() if "skill_path" in pin)):
            with self.subTest(upstream=name):
                self.assertEqual(listed.count(name), 1)
        self.assertLessEqual(set(listed), set(PINS))

    def test_complete_checkout_passes_and_defects_are_reported(self):
        for name in RECORDED:
            with self.subTest(upstream=name):
                root = self.checkout(name)
                self.assertEqual(self.problems(name, root), [])
                subprocess.run(["git", "init", "-q", str(root)], check=True)
                self.assertEqual(self.problems(name, root), [f"{name}: not at the pinned commit"])
                (root / PINS[name]["skill_path"]).write_text("---\nname: renamed\n---\n")
                self.assertTrue(any("does not define a skill" in x for x in self.problems(name, root)))

    def test_a_file_list_that_no_longer_matches_the_pin_is_reported(self):
        root = self.checkout("paper-writing")

        def commit():
            for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x"]):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            return patch.dict(PINS["paper-writing"], pinned_commit=git(root, "rev-parse", "HEAD"))

        with commit():
            self.assertEqual(self.problems("paper-writing", root), [])
        (root / "skills/paper-writing/references/new.md").write_text("x")
        with commit():
            found, = self.problems("paper-writing", root)
        self.assertIn("lists other files", found)

    def test_a_missing_file_is_reported(self):
        root = self.checkout("paper-writing")
        (root / "skills/paper-writing/references/comparison.md").unlink()
        self.assertEqual(self.problems("paper-writing", root), ["wstack.paper-writing.compare: no skills/paper-writing/references/comparison.md"])
        (root / "skills/paper-writing/references/peer.md").unlink()
        (root / "skills/paper-writing/scripts/upstream.py").unlink()
        self.assertEqual(len(self.problems("paper-writing", root)), 3)


if __name__ == "__main__":
    if sys.argv[1:] == ["--list"]:
        print("\n".join(NAMES))
    elif sys.argv[1:] == ["--record"]:
        RECORDED.update({name: skill_files(name, os.environ[variable(name)]) for name in NAMES if "skill_path" in PINS[name] and os.environ.get(variable(name))})
        RECORD.write_text(json.dumps(RECORDED, indent=2) + "\n")
    elif sys.argv[1:2] == ["--variable"]:
        print(variable(sys.argv[2]))
    else:
        unittest.main()
