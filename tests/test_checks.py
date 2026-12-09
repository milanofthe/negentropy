import re
import subprocess

import pytest

from negentropy import engine, messages
from negentropy.cli import main
from negentropy.codebase import Codebase, export
from negentropy.config import Config
from negentropy.rules import Rulebook

EM_DASH = chr(0x2014)
SHARP_S = chr(0xDF)
TIMES = chr(0xD7)
ELLIPSIS = chr(0x2026)

COMMENTED = {
    "report.py": (
        "import os\n"
        "for key in READING:\n"
        "    # A run with more than one container is the sum of them.\n"
        "    into[key] += reading[key]\n"
        "value = compute()  # type: ignore[arg-type]\n"
        "# https://example.org/issues/1 names the container this way\n"
    ),
    "Dialog.svelte": (
        "<script lang=\"ts\">\n"
        "  // the panel never grows past the window\n"
        "  export let open = false;\n"
        "</script>\n"
        "<!-- body -->\n"
        "<style>\n"
        "  /* Wrapped rather than scrolled: a scrolled line hides its end. */\n"
        "  pre { white-space: pre-wrap; }\n"
        "</style>\n"
    ),
    "ci.yml": "# Only when the package or this file changed.\nname: CI\n",
    "join.sh": "#!/bin/sh\n# the address may have been another machine's\necho joining\n",
    "solver.rs": (
        "/// Solves the system.\n"
        "pub fn solve() {}\n"
        "/// Picks the pivot.\n"
        "fn pivot() {} // partial pivoting\n"
    ),
    "api.py": (
        "\"\"\"The public module.\"\"\"\n"
        "def run():\n"
        "    \"\"\"Runs it.\"\"\"\n"
        "def _helper():\n"
        "    \"\"\"Helps.\"\"\"\n"
    ),
}

SOLVER = (
    "const TOL: f64 = 1e-9;\n"
    "fn lib(x: f64) -> f64 {\n"
    "    let v = x * 0.5;\n"
    "    println!(\"x\");\n"
    "    if x == 0.0 || x < 1e-12 { return v; }\n"
    "    v * 1e3 * 0.25\n"
    "}\n"
    "#[cfg(test)]\n"
    "mod tests {\n"
    "    #[test]\n"
    "    fn the_solution_matches_the_stored_one() {\n"
    "        let start = 0.482917345123;\n"
    "        let load = 1e-9;\n"
    "        assert!((super::lib(load) - 0.7390851332151607).abs() < 1e-6);\n"
    "        assert_eq!(super::lib(start), 2.0);\n"
    "        println!(\"{load}\");\n"
    "    }\n"
    "}\n"
)

PYTHON_TEST = (
    "import pytest\n"
    "def test_the_solution_matches_the_stored_one():\n"
    "    assert abs(f(1.0) - 0.482917345123) < 1e-6\n"
    "def test_reciprocity():\n"
    "    load = 1e-9\n"
    "    assert f(load) == pytest.approx(2.0, rel=TOLERANCE)\n"
)


def git(root, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True, capture_output=True)


def write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    return tmp_path


def found(root):
    return {(f.path, f.line, f.check) for f in engine.findings(Codebase(root))}


def test_a_comment_fails_and_what_a_tool_or_a_source_needs_stays(repo):
    write(repo, COMMENTED)
    assert found(repo) == {
        ("report.py", 3, "comment"),
        ("Dialog.svelte", 2, "comment"),
        ("Dialog.svelte", 5, "comment"),
        ("Dialog.svelte", 7, "comment"),
        ("ci.yml", 1, "comment"),
        ("join.sh", 2, "comment"),
        ("solver.rs", 3, "doc-comment"),
        ("solver.rs", 4, "comment"),
        ("api.py", 5, "doc-comment"),
    }


def test_doc_comments_stay_only_where_the_repository_says_its_api_is(repo):
    write(repo, {"api.py": COMMENTED["api.py"], "internal.py": COMMENTED["api.py"],
                 "negentropy.toml": 'public = ["api.py"]\n'})
    assert found(repo) == {
        ("api.py", 5, "doc-comment"),
        ("internal.py", 1, "doc-comment"),
        ("internal.py", 3, "doc-comment"),
        ("internal.py", 5, "doc-comment"),
    }


def test_the_header_of_a_typescript_file_is_no_item_doc_and_an_export_clause_exports(repo):
    write(repo, {
        "web/layout.ts": (
            "/**\n * Layout of the graph.\n */\n"
            "import { measure } from './measure';\n"
            "/** Places the nodes. */\n"
            "function place(nodes: Node[]) { return measure(nodes); }\n"
            "/** Spaces the nodes. */\n"
            "const space = (nodes: Node[]) => nodes;\n"
            "/** Sorts the nodes. */\n"
            "function sort(nodes: Node[]) { return nodes; }\n"
            "export { place as layout, space };\n"
        ),
        "web/units.ts": "/** Units of the canvas. */\nconst SCALE = 2;\n",
    })
    assert found(repo) == {("web/layout.ts", 9, "doc-comment")}


def test_a_markdown_file_fails_unless_it_is_a_readme_or_listed_content(repo):
    write(repo, {"PLAN.md": "plan\n", "docs/notes.md": "notes\n", "pkg/README.md": "readme\n", "site/page.md": "page\n",
                 "CONTRIBUTING.md": "how\n", "negentropy.toml": 'markdown = ["site/**"]\n'})
    assert found(repo) == {("PLAN.md", 1, "markdown"), ("docs/notes.md", 1, "markdown")}


def test_a_character_outside_ascii_fails_unless_the_project_lists_it_or_a_user_interface_shows_it(repo):
    write(repo, {"text.txt": f"a dash {EM_DASH} here\nGru{SHARP_S}\n", "data/raw.txt": f"{EM_DASH}\n",
                 "negentropy.toml": 'exempt = ["data/**"]\ncharacters = "\\u00df"\n',
                 "web/format.ts": f"export const sweep = (n: number) => `${{n}} {TIMES} 2`;\nlet x{SHARP_S}{EM_DASH} = 1;\n",
                 "web/Plot.svelte": (
                     f"<script lang=\"ts\">\n  const busy = 'Loading{ELLIPSIS}';\n  let width = 1; /* {TIMES} */\n</script>\n"
                     f"<p title=\"{TIMES}\">Drawing the plot{ELLIPSIS} {{busy ? '{TIMES}' : ''}}</p>\n"
                     f"<button onclick={{() => (width += 1)}}>wider {{width}}{TIMES}</button>\n"
                     f"<style>\n  p::after {{ content: '{TIMES}'; }}\n</style>\n"
                 )})
    assert {entry for entry in found(repo) if entry[2] == "characters"} == {
        ("text.txt", 1, "characters"),
        ("web/format.ts", 2, "characters"),
        ("web/Plot.svelte", 3, "characters"),
    }


def test_a_tolerance_has_a_name_and_library_code_does_not_print(repo):
    write(repo, {"src/lib.rs": SOLVER, "src/constants.rs": "pub const TOL: f64 = 1e-9;\n",
                 "src/main.rs": "fn main() { println!(\"x\"); }\n", "scripts/deck.py": "WIDTH = 10e-6\n",
                 "src/cache_tests.rs": "fn check() { println!(\"x\"); }\n"})
    assert {entry for entry in found(repo) if entry[1] <= 7} == {
        ("src/lib.rs", 1, "literal"),
        ("src/lib.rs", 4, "print"),
        ("src/lib.rs", 5, "literal"),
    }


def test_a_table_of_coefficients_and_a_constants_module_need_no_name(repo):
    write(repo, {
        "src/pkg/_constants.py": "TOLERANCE = 1e-8\n",
        "src/pkg/series.py": "P = [-2.718281828459045e-11, 0.125, 3.141592653589793e-11]\nSMALL = [x, 1e-12]\n",
        "src/series.rs": "const Q: [f64; 3] = [\n    1.0e-3,\n    -2.5e-4,\n    3.0,\n];\nfn tiny(x: f64) -> bool { x < 1e-12 }\n",
    })
    assert found(repo) == {("src/pkg/series.py", 2, "literal"), ("src/series.rs", 6, "literal")}


def test_library_code_in_python_and_typescript_does_not_print(repo):
    write(repo, {
        "src/pkg/solve.py": "import pprint\n\n\ndef solve(x):\n    print(x)\n    pprint.pprint(x)\n    breakpoint()\n    return x\n",
        "src/pkg/cli.py": "def main():\n    print(1)\n",
        "src/pkg/__main__.py": "print(1)\n",
        "src/pkg/test_solve.py": "def test_solve():\n    print(1)\n",
        "src/lib/store.ts": "export function save(x: number) {\n  console.log(x);\n  console.error(x);\n  debugger;\n}\n",
        "src/lib/Panel.svelte": "<script lang=\"ts\">\n  console.debug('open');\n</script>\n<p>panel</p>\n",
        "web/tools/dump.ts": "console.log(1);\n",
    })
    assert found(repo) == {
        ("src/pkg/solve.py", 5, "print"),
        ("src/pkg/solve.py", 6, "print"),
        ("src/pkg/solve.py", 7, "print"),
        ("src/lib/store.ts", 2, "print"),
        ("src/lib/store.ts", 4, "print"),
        ("src/lib/Panel.svelte", 2, "print"),
    }


def test_a_test_that_pins_what_the_code_does_fails(repo):
    snapshot_call = "assert_" + "snapshot!(value);\n"
    write(repo, {"src/lib.rs": SOLVER, "tests/test_solver.py": PYTHON_TEST, "tests/snap.rs": snapshot_call,
                 "Cargo.toml": "[dev-dependencies]\ninsta = \"1\"\n"})
    assert {entry for entry in found(repo) if entry[0] != "src/lib.rs" or entry[1] > 7} == {
        ("src/lib.rs", 14, "pinned-value"),
        ("src/lib.rs", 14, "test-bound"),
        ("tests/test_solver.py", 3, "pinned-value"),
        ("tests/test_solver.py", 3, "test-bound"),
        ("tests/snap.rs", 1, "snapshot"),
        ("Cargo.toml", 2, "snapshot"),
    }


def test_a_pinned_value_is_a_number_in_an_assertion_and_not_input_data(repo):
    write(repo, {
        "examples/orbit.py": "positions = [0.38709821222, 0.72333167701, 1.00000101778]\nsimulate(positions)\n",
        "tests/test_root.py": (
            "import unittest\n"
            "class TestRoot(unittest.TestCase):\n"
            "    def test_fixed_point(self):\n"
            "        start = 0.73908513321516\n"
            "        self.assertAlmostEqual(cosine_root(start), 0.7390851332151607)\n"
        ),
    })
    assert found(repo) == {("tests/test_root.py", 5, "pinned-value")}


def test_a_check_the_repository_turned_off_reports_nothing(repo):
    write(repo, {"PLAN.md": "plan\n", "a.py": "x = 1  # why\n", "negentropy.toml": 'off = ["markdown"]\n'})
    assert found(repo) == {("a.py", 1, "comment")}


def test_a_commit_message_is_one_line_and_names_no_tool_as_author(repo):
    def named(message):
        return [finding.check for finding in messages.of_text(book, "commit", "commit message", message)]

    book = Rulebook.load(repo, Config())

    assert named("Name the tolerances of the eigenvalue tests") == []
    assert named("Revert \"x\"\n\nThis reverts commit 0123abc.") == []
    assert named("Fix overflow\n\nThe dialog was too tall.") == ["commit-message"]
    assert named("Fix overflow\n\nCo-Authored-By: Claude <noreply@anthropic.com>") == ["attribution"]
    assert named("Fix overflow\n\nCo-authored-by: Ada <ada@example.org>\nSigned-off-by: Ada <ada@example.org>") == []

    write(repo, {"a.txt": "a\n"})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "One line")
    git(repo, "checkout", "-q", "-b", "work")
    write(repo, {"b.txt": "b\n"})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Two lines\n\nwith a body")
    assert [f.check for f in messages.of_history(book, repo, "main..HEAD")] == ["commit-message"]


def test_a_text_gives_software_no_will_and_puts_no_colon_in_place_of_a_verb(repo, tmp_path, monkeypatch):
    book = Rulebook.load(repo, Config())

    def checked(text):
        return {(finding.check, finding.line) for finding in messages.of_text(book, "text", "comment", text)}

    written = "The simulator kept its run statistics.\n- Overhead: 4 percent\nResult: the run is slower.\n"
    assert checked(written) == {("agency", 1), ("colon", 2), ("colon", 3)}
    kept = (
        "The step is halved when the error exceeds the tolerance.\nDead code kept for later.\n"
        "| step: halved |\n```\nresult: slower\n```\n    result: slower\n## Result: slower\n"
        "Tools like ruff report the same line.\n"
        'The message cites "the solver decides" and `kept: the statistics`.\n'
    )
    assert checked(kept) == set()

    (tmp_path / "comment.txt").write_text(written, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["text", "comment.txt"]) == 1


def test_the_report_is_a_checklist_in_the_order_to_fix(repo, monkeypatch, capsys):
    write(repo, {"a.py": "x = 1  # why\n# and\n# more\ny = 2\n# again\n", "PLAN.md": "plan\n"})
    monkeypatch.chdir(repo)
    assert main([]) == 1
    printed = capsys.readouterr().out
    assert printed.startswith("negentropy: 3 findings (markdown 1, comment 2)\n\nA finding is resolved by the change")
    assert "add an entry `[[reported]]` to negentropy.toml" in printed.split("# 1. Remove")[0]
    assert "\n## markdown (1)\n" in printed and "\n- [ ] PLAN.md:1\n" in printed
    assert printed.index("# 1. Remove") < printed.index("# 5. Text") < printed.index("## comment (2)")
    assert printed.endswith("\n- [ ] a.py:1-3\n- [ ] a.py:5\n")

    assert main(["next"]) == 1
    first = capsys.readouterr().out
    assert "## markdown (1)" in first and "## comment" not in first
    assert first.endswith("The later phases have 2 more findings. Run `negentropy next` again when this phase is clean.\n")

    write(repo, {"a.py": "x = 1\n"})
    (repo / "PLAN.md").unlink()
    assert main([]) == 0
    assert capsys.readouterr().out == "negentropy: clean\n"

    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Two lines\n\nwith a body")
    assert main(["commits", "HEAD"]) == 1
    assert "A finding is resolved" not in capsys.readouterr().out


SWITCHES = (
    "#![allow(unused_variables)]\n"
    "pub const A: f64 = 1.0;\n"
    "#[allow(dead_code)]\n"
    "fn old_path() {}\n"
    "#[allow(clippy::too_many_arguments)]\n"
    "fn lib() -> bool { std::env::var(\"SOLVER_PATH\").is_ok() }\n"
)


def test_library_code_reads_no_environment_and_keeps_no_dead_code(repo):
    conventions = (
        "fn cache() -> Option<std::ffi::OsString> {\n"
        "    std::env::var_os(\"LOCALAPPDATA\").or_else(|| std::env::var_os(\"HOME\"))\n"
        "}\n"
        "fn threads() -> bool { std::env::var(\"RAYON_NUM_THREADS\").is_ok() }\n"
    )
    settings = "import os\nMODE = os.environ.get(\"MODE\")\nHOME = os.environ[\"HOME\"]\nTHREADS = os.getenv('OMP_NUM_THREADS')\n"
    write(repo, {"src/lib.rs": SWITCHES, "src/main.rs": "fn main() { let _ = std::env::var(\"X\"); }\n",
                 "src/settings.py": settings, "src/paths.rs": conventions})
    assert found(repo) == {
        ("src/lib.rs", 1, "dead-code"),
        ("src/lib.rs", 3, "dead-code"),
        ("src/lib.rs", 6, "environment"),
        ("src/settings.py", 2, "environment"),
    }


NORM = (
    "pub fn norm(values: &[f64]) -> f64 {\n"
    "    let mut sum = 0.0;\n"
    "    for value in values {\n"
    "        sum += value * value;\n"
    "    }\n"
    "    sum.sqrt()\n"
    "}\n"
)
NORM_AGAIN = (
    "fn length(xs: &[f64]) -> f64 {\n"
    "    let mut acc = 0.0;\n"
    "    for x in xs {\n"
    "        acc += x * x;\n"
    "    }\n"
    "    acc.sqrt()\n"
    "}\n"
)
MEAN = (
    "fn mean(xs: &[f64]) -> f64 {\n"
    "    let mut acc = 0.0;\n"
    "    for x in xs {\n"
    "        acc += x;\n"
    "    }\n"
    "    acc / xs.len() as f64\n"
    "}\n"
)


def test_a_function_written_a_second_time_points_at_the_first(repo):
    write(repo, {"src/dense.rs": NORM, "tests/refine.rs": NORM_AGAIN + MEAN, "src/short.rs": "fn a() -> u8 { 1 }\nfn b() -> u8 { 1 }\n"})
    findings = [f for f in engine.findings(Codebase(repo)) if f.check == "duplicate"]
    assert [(f.path, f.line, f.detail) for f in findings] == [("tests/refine.rs", 1, "identical to src/dense.rs:1")]


OWN_RULE = """name: no-effect
message: >-
  useEffect in product code. Derive the value while rendering, or use the data layer.
not_in: [test]
select:
  - language: [typescript, tsx]
    rule:
      kind: identifier
      regex: '^useEffect$'
      inside:
        kind: call_expression
"""


def test_a_repository_adds_a_check_of_its_own_as_a_file(repo):
    write(repo, {"tools/checks/no-effect.yml": OWN_RULE, "negentropy.toml": 'rules = ["tools/checks"]\n',
                 "web/App.tsx": "export function App() {\n  useEffect(() => {}, []);\n  return null;\n}\n",
                 "web/App.test.tsx": "useEffect(() => {}, []);\n"})
    assert found(repo) == {("web/App.tsx", 2, "no-effect")}


def test_the_repository_allows_an_exception_in_its_configuration(repo):
    library = (
        "pub fn color() -> bool { std::env::var_os(\"NO_COLOR\").is_none() }\n"
        "pub fn mode() -> bool { std::env::var_os(\"SOLVER_MODE\").is_some() }\n"
    )
    write(repo, {"src/lib.rs": library, "negentropy.toml": "[allow]\nenvironment = [\"NO_COLOR\"]\n"})
    assert found(repo) == {("src/lib.rs", 2, "environment")}


def test_a_reported_finding_stays_listed_and_does_not_fail(repo, monkeypatch, capsys):
    color = "pub fn color() -> bool { std::env::var_os(\"NO_COLOR\").is_none() }\n"
    mode = "pub fn mode() -> bool { std::env::var_os(\"SOLVER_MODE\").is_some() }\n"
    entry = "[[reported]]\ncheck = \"environment\"\nmatch = 'SOLVER_MODE'\nreason = \"The host sets the variable.\"\n"
    write(repo, {"src/lib.rs": mode})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Start")
    write(repo, {"src/lib.rs": color + mode, "negentropy.toml": entry})
    monkeypatch.chdir(repo)
    assert main([]) == 1
    printed = capsys.readouterr().out
    assert printed.startswith("negentropy: 1 findings (environment 1)\n")
    assert "\n- [ ] src/lib.rs:1\n\n# Reported (1)\nThese findings are reported and not resolved." in printed
    assert printed.endswith("\n\n- [ ] src/lib.rs:2  environment: The host sets the variable.\n")

    write(repo, {"src/lib.rs": mode})
    assert main([]) == 0
    assert capsys.readouterr().out.startswith("negentropy: clean\n\n# Reported (1)\n")

    write(repo, {"src/lib.rs": mode + mode})
    assert main(["check", "--against", "HEAD"]) == 0
    assert "\n- [ ] src/lib.rs:1-2  environment: The host sets the variable.\n" in capsys.readouterr().out

    write(repo, {"src/lib.rs": "pub fn mode() -> bool { true }\n"})
    assert main(["check", "--against", "HEAD"]) == 1
    printed = capsys.readouterr().out
    assert "## reported (1)\nThis entry under `reported` in negentropy.toml matches no finding" in printed
    assert printed.endswith("\n- [ ] negentropy.toml:1  environment: SOLVER_MODE\n")

    write(repo, {"negentropy.toml": "[[reported]]\ncheck = \"environment\"\nmatch = 'SOLVER_MODE'\n"})
    assert main([]) == 2


INTERNAL_DOCS = (
    "enum State {\n"
    "    /// Not decided yet.\n"
    "    Undecided,\n"
    "}\n"
    "pub enum Level {\n"
    "    /// Shown to everybody.\n"
    "    Info,\n"
    "}\n"
    "thread_local! {\n"
    "    /// The counts of this thread.\n"
    "    static COUNTS: u32 = 0;\n"
    "}\n"
)


def test_a_doc_comment_inside_a_private_enum_or_a_thread_local_is_internal(repo):
    write(repo, {"src/lib.rs": INTERNAL_DOCS})
    assert found(repo) == {("src/lib.rs", 2, "doc-comment"), ("src/lib.rs", 10, "doc-comment")}


def test_a_safety_comment_stays_only_directly_before_unsafe_code(repo):
    write(repo, {"src/bytes.rs": (
        "fn read(p: *const u8) -> u8 {\n"
        "    // SAFETY: the caller passes a pointer\n"
        "    // that stays valid for the whole call.\n"
        "    let first = unsafe { *p };\n"
        "    // SAFETY: nothing of that kind follows this line.\n"
        "    let second = first;\n"
        "    // SAFETY: the pointer is still valid.\n"
        "    // The unsafe keyword appears only in this comment.\n"
        "    second\n"
        "}\n"
        "// SAFETY: the bytes are plain data.\n"
        "unsafe impl Send for Bytes {}\n"
    )})
    assert found(repo) == {
        ("src/bytes.rs", 5, "comment"),
        ("src/bytes.rs", 7, "comment"),
        ("src/bytes.rs", 8, "comment"),
    }


def test_a_commit_may_keep_the_findings_of_its_parent_but_not_add_one(repo, monkeypatch, capsys):
    write(repo, {"a.py": "x = 1  # why\n", "b.py": "y = 2\n"})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Start")
    monkeypatch.chdir(repo)
    assert main(["check", "--against", "HEAD"]) == 0
    assert capsys.readouterr().out == "negentropy: no check has more findings than at HEAD (comment 1)\n"

    write(repo, {"b.py": "y = 2  # because\n"})
    assert main(["check", "--against", "HEAD"]) == 1
    printed = capsys.readouterr().out
    assert printed.startswith("negentropy: these checks have more findings than at HEAD: comment 2 (1 at HEAD). ")
    assert "- [ ] b.py:1" in printed and "a.py" not in printed

    write(repo, {"a.py": "x = 1\n", "b.py": "y = 2\n"})
    assert main(["check", "--against", "HEAD"]) == 0
    assert capsys.readouterr().out == "negentropy: clean\n"


def test_the_export_of_a_revision_reads_the_archive_to_its_end(repo, tmp_path_factory):
    record_boundary_sizes = (8192, 18432)
    for size in record_boundary_sizes:
        write(repo, {"wide.txt": "x" * size})
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "Start")
        assert export(repo, "HEAD", tmp_path_factory.mktemp("exported")) == ["wide.txt"]


def test_a_constant_keeps_the_doc_that_states_where_its_value_comes_from(repo):
    documented = (
        "/// Measured on the reference machine: a block of 16 runs in 0.15 of the time one by one.\n"
        "const LANES_WIDE: usize = 16;\n"
    )
    write(repo, {"src/constants.rs": documented, "src/tape.rs": documented})
    assert found(repo) == {("src/tape.rs", 1, "doc-comment")}


def test_a_name_that_is_a_sentence_fails_unless_it_names_a_test(repo):
    write(repo, {
        "src/solve.rs": (
            "fn solve(depth_keeps_primal_and_derivative_solves_apart: usize) -> usize {\n"
            "    let acc_independent_of_the_kernel_it_folds = depth_keeps_primal_and_derivative_solves_apart;\n"
            "    let single_live_consumer = acc_independent_of_the_kernel_it_folds;\n"
            "    single_live_consumer\n"
            "}\n"
            "#[test]\n"
            "fn a_section_runs_on_its_width_whether_the_workers_spin_or_sleep() {}\n"
        ),
        "tools/device.py": (
            "def device_with_an_expensive_prolog_over_its_parameter(card):\n"
            "    return card\n"
            "def test_the_solution_matches_the_reference_on_every_pool_width():\n"
            "    regions_that_decide_half_of_the_tape_and_more = 1\n"
            "    return regions_that_decide_half_of_the_tape_and_more\n"
            "class TestTheSolutionOnEveryPoolWidthAndOrder(unittest.TestCase):\n"
            "    pass\n"
        ),
    })
    assert found(repo) == {
        ("src/solve.rs", 1, "long-name"),
        ("src/solve.rs", 2, "long-name"),
        ("tools/device.py", 1, "long-name"),
        ("tools/device.py", 4, "long-name"),
    }


def test_an_item_exported_to_another_language_keeps_its_doc(repo):
    write(repo, {"src/binding.rs": (
        "/// Factors the matrix.\n"
        "#[pyfunction]\n"
        "fn factor(n: usize) -> usize { n }\n"
        "#[pyclass]\n"
        "/// A factorization.\n"
        "struct Factor { n: usize }\n"
        "#[pymethods]\n"
        "impl Factor {\n"
        "    /// The order of the matrix.\n"
        "    #[getter]\n"
        "    fn order(&self) -> usize { self.n }\n"
        "    /// Solves with the factors.\n"
        "    fn solve(&self) -> usize { self.n }\n"
        "}\n"
        "impl Factor {\n"
        "    /// Counts the pivots.\n"
        "    fn pivots(&self) -> usize { self.n }\n"
        "}\n"
        "/// The entry point of the C interface.\n"
        "#[unsafe(no_mangle)]\n"
        "extern \"C\" fn rslab_order(n: usize) -> usize { n }\n"
    )})
    assert found(repo) == {("src/binding.rs", 16, "doc-comment")}


def test_two_stubs_with_one_signature_are_not_a_duplicate(repo):
    write(repo, {"stubs/solver.pyi": (
        "class Lu:\n"
        "    def solve(self, b: object, transpose: bool = False, conjugate: bool = False) -> object: ...\n"
        "class Ldlt:\n"
        "    def solve(self, b: object, transpose: bool = False, conjugate: bool = False) -> object: ...\n"
    )})
    assert found(repo) == set()


def test_a_thin_forwarder_is_no_duplicate_and_a_gated_test_module_is_test_code(repo):
    write(repo, {"src/solvers.rs": (
        "struct Lu { works: usize }\n"
        "struct Ldlt { works: usize }\n"
        "impl Lu {\n"
        "    fn works(&self, first: usize, second: usize, third: usize, fourth: usize) -> usize { self.count(first, second, third, fourth) }\n"
        "    fn count(&self, first: usize, second: usize, third: usize, fourth: usize) -> usize {\n"
        "        let total = first + second + third + fourth;\n"
        "        total + self.works\n"
        "    }\n"
        "}\n"
        "impl Ldlt {\n"
        "    fn works(&self, first: usize, second: usize, third: usize, fourth: usize) -> usize { self.count(first, second, third, fourth) }\n"
        "    fn count(&self, first: usize, second: usize, third: usize, fourth: usize) -> usize {\n"
        "        let total = first + second + third + fourth;\n"
        "        total + self.works\n"
        "    }\n"
        "}\n"
        "#[cfg(all(test, feature = \"matgen\"))]\n"
        "mod generated {\n"
        "    #[test]\n"
        "    fn the_factor_solves() { assert!((one() - 1.0).abs() < 1e-13); }\n"
        "}\n"
    )})
    assert found(repo) == {
        ("src/solvers.rs", 12, "duplicate"),
        ("src/solvers.rs", 20, "test-bound"),
    }


def test_the_changes_that_can_hide_a_problem_are_listed_for_the_owner(repo, monkeypatch, capsys):
    write(repo, {
        "tests/constants.py": "RESIDUAL = 1e-8\nSIZE = 40\n",
        "tests/test_solve.py": (
            "def test_the_residual_is_small():\n    assert residual() < 1e-6\n"
            "def test_the_work_is_linear():\n    assert work(2 * n) < 3 * work(n)\n"
            "def test_the_names_differ():\n    assert solve(first) == solve(second)\n"
            "def test_the_literal_gets_a_name():\n    assert error() < 1e-8\n"
        ),
        "src/lib.rs": "pub fn first(values: &[f64]) -> f64 { values[0] }\n",
    })
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Start")
    monkeypatch.chdir(repo)
    assert main(["changes", "HEAD"]) == 0
    assert capsys.readouterr().out == "negentropy: no changes since HEAD that the owner needs to review\n"

    write(repo, {
        "tests/constants.py": "RESIDUAL = 1e-4\nSIZE = 40\nLOOSE = 1.25e-1\n",
        "tests/test_solve.py": (
            "from constants import LOOSE, RESIDUAL\n"
            "def test_the_residual_is_small():\n    assert residual() < LOOSE\n"
            "def test_other_names_same_body():\n    assert solve(a) == solve(b)\n"
            "def test_the_literal_gets_a_name():\n    assert error() < RESIDUAL\n"
        ),
        "src/lib.rs": (
            "#[allow(clippy::missing_safety_doc)]\n"
            "pub fn first(values: &[f64]) -> f64 { unsafe { *values.get_unchecked(0) } }\n"
            "macro_rules! hidden {\n    () => {\n        fn copy() {}\n    };\n}\n"
        ),
        "negentropy.toml": "exempt = [\"vendor/**\"]\n[allow]\nprint = ['^src/log\\.rs: ']\n",
    })
    assert main(["changes", "HEAD"]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith(
        "negentropy: changes since HEAD for the owner to review (removed-test 1, changed-bound 1, "
        "changed-tolerance 2, suppression 1, macro-code 1, unsafe-code 1, exception 2)\n\n"
        "The following changes do not fail a check"
    )
    listed = {line for line in printed.splitlines() if line.startswith("- ")}
    assert listed == {
        "- tests/test_solve.py:3  test_the_work_is_linear",
        "- tests/constants.py:1  RESIDUAL: RESIDUAL = 1e-8 -> RESIDUAL = 1e-4",
        "- tests/test_solve.py:2  test_the_residual_is_small: 1e-6 -> 1.25e-1",
        "- tests/test_solve.py:6  test_the_literal_gets_a_name: 1e-8 -> 1e-4",
        "- src/lib.rs  0 -> 1",
        "- src/lib.rs  0 -> 5 lines",
        "- allow print: ^src/log\\.rs: ",
        "- exempt: vendor/**",
    }


ELIMINATION = (
    "    let mut largest = 0.0;\n"
    "    for (index, &row) in rows.iter().enumerate() {\n"
    "        let pivot = values[index];\n"
    "        let scaled = rhs[row] / pivot;\n"
    "        rhs[row] = scaled;\n"
    "        if scaled.abs() > largest {\n"
    "            largest = scaled.abs();\n"
    "        }\n"
    "        for later in index + 1..rows.len() {\n"
    "            rhs[rows[later]] -= values[later] * scaled;\n"
    "        }\n"
    "    }\n"
)
LOWER = "pub fn lower_solve(rows: &[usize], values: &[f64], rhs: &mut [f64]) -> f64 {\n" + ELIMINATION + "    largest\n}\n"
UPPER = LOWER.replace("lower_solve", "upper_solve").replace("-=", "+=")


def test_a_copy_with_one_difference_is_a_duplicate_unless_it_is_a_test(repo):
    case = "#[test]\nfn lower() {\n    let (rows, values, mut rhs) = system();\n" + ELIMINATION + "    assert!(largest > 0.0);\n}\n"
    write(repo, {
        "src/solve.rs": LOWER + UPPER,
        "tests/solve.rs": case + case.replace("fn lower", "fn upper").replace("-=", "+="),
    })
    findings = engine.findings(Codebase(repo))
    assert [(f.path, f.line, f.check) for f in findings] == [("src/solve.rs", 16, "duplicate")]
    assert re.fullmatch(r"9\d percent identical to src/solve\.rs:1", findings[0].detail)

    short = "pub fn double(values: &mut [f64]) {\n    for value in values.iter_mut() {\n        *value *= 2.0;\n    }\n}\n"
    write(repo, {"src/solve.rs": short + short.replace("double", "halve").replace("2.0", "0.5")})
    assert found(repo) == set()


def test_a_new_function_that_resembles_an_existing_one_is_listed(repo, monkeypatch, capsys):
    write(repo, {"src/lower.rs": LOWER})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Start")
    monkeypatch.chdir(repo)
    write(repo, {"src/upper.rs": UPPER.replace("largest", "greatest").replace("scaled.abs() >", "scaled.norm() >=")})
    assert main(["changes", "HEAD"]) == 0
    listed = [line for line in capsys.readouterr().out.splitlines() if line.startswith("- ")]
    assert len(listed) == 1
    assert re.fullmatch(r"- src/upper\.rs:1  upper_solve: [89]\d percent like lower_solve at src/lower\.rs:1", listed[0])


def test_a_constants_module_keeps_the_derivation_of_its_values_outside_the_public_api(repo):
    write(repo, {
        "src/constants.rs": (
            "//! The bounds of the solver.\n"
            "/// Measured on the reference machine: a block of 16 runs in 0.15 of the time one by one.\n"
            "pub const LANES_WIDE: usize = 16;\n"
            "/// The unit roundoff of f64 in round to nearest, from IEEE 754.\n"
            "static UNIT_ROUNDOFF: f64 = f64::EPSILON / 2.0;\n"
            "/// Higham, Accuracy and Stability, Lemma 3.1: the bound of k rounding errors.\n"
            "pub fn gamma(k: usize) -> f64 {\n"
            "    k as f64 * UNIT_ROUNDOFF / (1.0 - k as f64 * UNIT_ROUNDOFF)\n"
            "}\n"
            "/// A pair of bounds.\n"
            "struct Bounds;\n"
        ),
        "tests/constants.py": (
            "\"\"\"The bounds of the tests.\"\"\"\n"
            "def gamma(k):\n"
            "    \"\"\"Higham, Accuracy and Stability, Lemma 3.1: the bound of k rounding errors.\"\"\"\n"
            "    return k * UNIT_ROUNDOFF / (1 - k * UNIT_ROUNDOFF)\n"
            "class Bounds:\n"
            "    \"\"\"A pair of bounds.\"\"\"\n"
        ),
        "src/tape.rs": "/// Measured on the reference machine.\nconst LANES_WIDE: usize = 16;\n",
        "negentropy.toml": 'public = ["src/api/**"]\n',
    })
    assert {entry for entry in found(repo) if entry[2] == "doc-comment"} == {
        ("src/constants.rs", 1, "doc-comment"),
        ("src/constants.rs", 10, "doc-comment"),
        ("tests/constants.py", 1, "doc-comment"),
        ("tests/constants.py", 6, "doc-comment"),
        ("src/tape.rs", 1, "doc-comment"),
    }


def test_ast_grep_is_found_where_python_has_no_user_scripts_directory(monkeypatch):
    import sysconfig

    from negentropy import syntax

    found = syntax.ast_grep()
    path_of = sysconfig.get_path

    def without_user_scheme(name, scheme=None, *args, **kwargs):
        if scheme is not None:
            raise AttributeError("userbase")
        return path_of(name, *args, **kwargs)

    monkeypatch.setattr(sysconfig, "get_path", without_user_scheme)
    assert syntax.ast_grep() == found



BUDGETED = {
    "src/lib.rs": (
        "//! The solver.\n"
        "/// Doubles the value.\n"
        "pub fn solve(x: f64) -> f64 {\n"
        "    // the factor of the method\n"
        "    let y = x * 2.0; // exact\n"
        "\n"
        "    /* a block\n"
        "       of comment */\n"
        "    y\n"
        "}\n"
        "#[cfg(test)]\n"
        "mod tests {\n"
        "    #[test]\n"
        "    fn solves() { assert_eq!(super::solve(1.0), 2.0); }\n"
        "}\n"
    ),
    "src/tests/solve.rs": "#[test]\nfn twice() {\n    assert_eq!(crate::solve(2.0), 4.0);\n}\n",
    "tool/run.py": "\"\"\"Runs the solver.\"\"\"\nimport sys\n# the arguments\n\ndef main():\n    \"\"\"Runs.\"\"\"\n    return sys.argv\n",
    "tool/data.json": "[1, 2, 3]\n",
}


def test_a_budget_of_code_lines_only_goes_down(repo, monkeypatch, capsys):
    budgets = "off = [\"comment\", \"doc-comment\"]\n\n[budget]\n\"src/**\" = 4\n\"tool/**\" = 5  # the scripts\n"
    write(repo, {**BUDGETED, "negentropy.toml": budgets})
    findings = engine.findings(Codebase(repo))
    assert [(f.path, f.line, f.check, f.detail) for f in findings] == [
        ("negentropy.toml", 5, "budget", "tool/**: 3 code lines, 2 under the budget of 5"),
    ]

    write(repo, {"negentropy.toml": budgets.replace("\"src/**\" = 4", "\"src/**\" = 3")})
    assert {f.detail for f in engine.findings(Codebase(repo))} == {
        "src/**: 4 code lines, 1 over the budget of 3",
        "tool/**: 3 code lines, 2 under the budget of 5",
    }

    monkeypatch.chdir(repo)
    assert main(["budget"]) == 0
    assert (repo / "negentropy.toml").read_text(encoding="utf-8") == budgets.replace("= 4", "= 3").replace("= 5", "= 3")
    printed = capsys.readouterr().out
    assert "- src/**  4 code lines, 1 over the budget of 3\n" in printed
    assert "- tool/**  3 code lines, budget lowered from 5\n" in printed
    assert [f.detail for f in engine.findings(Codebase(repo))] == ["src/**: 4 code lines, 1 over the budget of 3"]

    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Start")
    write(repo, {"negentropy.toml": budgets.replace("= 5", "= 3") + "[duplicate]\nsimilar_tokens = 120\n"})
    assert engine.findings(Codebase(repo)) == []
    assert main(["changes", "HEAD"]) == 0
    assert "\n- budget src/**: 3 -> 4\n- duplicate similar_tokens: 80 -> 120\n" in capsys.readouterr().out


SEPARATE_FACTOR = (
    "pub fn factor(matrix: &Matrix, rows: &[usize], values: &[f64], rhs: &mut [f64]) -> Report {\n"
    "    let started = Instant::now();\n"
    "    let order = matrix.order();\n"
    "    let mut report = Report::new(order, matrix.name());\n"
    + ELIMINATION
    + "    report.record(largest, started.elapsed());\n"
    "    report.finish(order)\n"
    "}\n"
)
SEPARATE_REFINE = (
    "pub fn refine(system: &System, tolerance: f64) -> Vec<f64> {\n"
    "    let (lines, entries, mut target) = system.parts();\n"
    "    if system.residual(&target) < tolerance {\n"
    "        return target;\n"
    "    }\n"
    + ELIMINATION.replace("largest", "peak").replace("scaled", "ratio").replace("rows", "lines")
    .replace("values", "entries").replace("rhs", "target")
    .replace(" {\n            peak = ratio.abs();\n        }", " { peak = ratio.abs(); }")
    + "    system.log(peak);\n"
    "    target.iter().map(|x| x * system.scale()).collect()\n"
    "}\n"
)


def test_a_stretch_of_code_copied_into_another_function_is_a_duplicate(repo, monkeypatch, capsys):
    write(repo, {"src/factor.rs": SEPARATE_FACTOR, "src/refine.rs": SEPARATE_REFINE})
    findings = [f for f in engine.findings(Codebase(repo)) if f.check == "duplicate"]
    assert [(f.path, f.line) for f in findings] == [("src/refine.rs", 6)]
    assert re.fullmatch(r"1\d lines identical to src/factor\.rs:5-1\d", findings[0].detail)

    short = "".join(ELIMINATION.splitlines(keepends=True)[8:11])
    write(repo, {"src/factor.rs": SEPARATE_FACTOR.replace(ELIMINATION, short)})
    assert found(repo) == set()
    write(repo, {"negentropy.toml": "[duplicate]\nsimilar_tokens = 25\n"})
    assert found(repo) == {("src/refine.rs", 12, "duplicate")}

    write(repo, {
        "src/factor.rs": SEPARATE_FACTOR,
        "src/refine.rs": SEPARATE_REFINE,
        "negentropy.toml": (
            "[[reported]]\ncheck = \"duplicate\"\nmatch = '^src/refine\\.rs: \\s*let mut peak'\n"
            "reason = \"The refinement is merged with the factorization in the next release.\"\n"
        ),
    })
    monkeypatch.chdir(repo)
    assert main([]) == 0
    assert capsys.readouterr().out.endswith(
        "\n- [ ] src/refine.rs:6  duplicate: The refinement is merged with the factorization in the next release.\n"
    )


LAYOUT_PY = (
    "def total_width(items, gap):\n"
    "    total = 0\n"
    "    for item in items:\n"
    "        if item.visible and item.width > 0:\n"
    "            total += item.width + item.margin * 2 + gap\n"
    "    return total\n"
)
LAYOUT = (
    "export function totalWidth(items: Item[], gap: number): number {\n"
    "  let sum = 0;\n"
    "  for (const item of items) {\n"
    "    if (item.visible && item.width > 0) {\n"
    "      sum += item.width + item.margin * 2 + gap;\n"
    "    }\n"
    "  }\n"
    "  return sum;\n"
    "}\n"
    "export interface Item {\n  id: string;\n  width: number;\n  margin?: number;\n  visible: boolean;\n}\n"
)
PANEL = (
    "<script lang=\"ts\">\n"
    "  type Block = { id: string; width: number; margin: number; visible: boolean };\n"
    "  const spanOf = (blocks: Block[], spacing: number): number => {\n"
    "    let total = 0;\n"
    "    for (const block of blocks) {\n"
    "      if (block.visible && block.width > 0) {\n"
    "        total += block.width + block.margin * 2 + spacing;\n"
    "      }\n"
    "    }\n"
    "    return total;\n"
    "  };\n"
    "  class Row {\n"
    "    widthOf(items: Item[], gap: number): number {\n"
    "      let sum = 0;\n"
    "      for (const item of items) {\n"
    "        if (item.visible && item.width > 0) {\n"
    "          sum += item.width + item.margin * 2 + gap;\n"
    "        }\n"
    "      }\n"
    "      return sum;\n"
    "    }\n"
    "  }\n"
    "</script>\n"
)


def test_a_function_or_a_data_type_copied_in_typescript_or_svelte_is_a_duplicate(repo):
    write(repo, {"web/layout.ts": LAYOUT, "web/Panel.svelte": PANEL})
    findings = [(f.path, f.line, f.detail) for f in engine.findings(Codebase(repo)) if f.check == "duplicate"]
    assert findings == [
        ("web/layout.ts", 1, "identical to web/Panel.svelte:13"),
        ("web/layout.ts", 10, "identical to web/Panel.svelte:2"),
    ]


ACCESSORS = "impl<T: Real> Source<T> for Grid<T> {\n" + "".join(
    f"    fn {name}(&self) -> &crate::mesh::store::{kind}<T> {{\n        &self.parts.{name}\n    }}\n"
    for name, kind in [("cells", "Cells"), ("faces", "Faces"), ("nodes", "Nodes"), ("edges", "Edges")]
) + "}\n"


def test_a_docstring_an_example_a_run_of_forwarders_or_the_seam_of_two_functions_is_no_duplicate(repo):
    docstring = (
        '"""Grows or shrinks the step from the local error estimate of the embedded pair.\n\n'
        '    The method follows "Solving Ordinary Differential Equations I, Nonstiff Problems, chapter two",\n'
        '    "Automatic step size control for Runge Kutta pairs of order four and five, with dense output",\n'
        '    "Stiff and differential algebraic problems, step size control of implicit methods" and\n'
        '    "A practical guide to the error estimate, the safety factor and the bounds of the factor",\n'
        '    "Event location, dense output and the interpolation of the solution between two steps".\n    """'
    )
    tail = "".join(f"    total = total * {k} + values[{k}] - offsets[{k}];\n" for k in range(3)) + "    total\n}\n"
    head = "".join(f"    let part{k} = values[{k}] * scale + offsets[{k}];\n" for k in range(3))

    def seam(first, start, second, result):
        return (
            f"fn {first}(values: &[f64], offsets: &[f64]) -> f64 {{\n    let mut total = {start};\n" + tail
            + f"fn {second}(values: &[f64], offsets: &[f64], scale: f64) -> f64 {{\n" + head + f"    {result}\n}}\n"
        )
    write(repo, {
        "tool/grow.py": f"def grow(h, error):\n    {docstring}\n    return h * min(2.0, error ** -0.2)\n",
        "tool/shrink.py": f"def shrink(h, error, order):\n    {docstring}\n    return h * max(0.1, 0.9 * error ** (-1 / order))\n",
        "src/first.rs": seam(
            "sum", "0.0;\n    for v in values.iter() {\n        if *v > 0.0 {\n            total += v.sqrt();\n        }\n    }",
            "lift", "let peak = part0.max(part1);\n    peak + part2 * scale - scale.ln()",
        ),
        "src/second.rs": seam(
            "fold", "values.len() as f64;\n    while total > 1.0 {\n        total = total / 2.0 - offsets.len() as f64;\n    }",
            "shift", "if part2 < 0.0 {\n        return part0;\n    }\n    part2 / (part0 + part1).abs()",
        ),
        "src/coarse.rs": ACCESSORS.replace("Grid", "Coarse") + "fn rank(d: &[f64]) -> usize {\n    let small = d[0].abs();\n    d.iter().filter(|x| x.abs() > small).count()\n}\n",
        "src/fine.rs": ACCESSORS.replace("Grid", "Fine") + "fn blocks(n: usize) -> Vec<usize> {\n    let step = n / 4 + 1;\n    (0..n).step_by(step).collect()\n}\n",
        "examples/one.py": LAYOUT_PY,
        "examples/two.py": LAYOUT_PY,
    })
    assert [f for f in engine.findings(Codebase(repo)) if f.check == "duplicate"] == []


FACTORS = "/// The factors.\nstruct Factors {\n    m: usize,\n    n: usize,\n    k: usize,\n    u: Vec<C>,\n    v: Vec<C>,\n}\n"


def test_a_data_type_with_the_fields_of_another_one_is_a_duplicate(repo):
    write(repo, {
        "src/aca.rs": FACTORS,
        "src/hlu.rs": (
            "pub(crate) struct Rk {\n    m: usize,\n    n: usize,\n    k: usize,\n    pub u: Vec<C>,\n    pub v: Vec < C >,\n}\n"
            "pub struct Coarse {\n    m: usize,\n    n: usize,\n    k: usize,\n    u: Vec<f32>,\n    v: Vec<f32>,\n}\n"
            "pub struct Range {\n    start: usize,\n    end: usize,\n}\n"
            "pub struct Span {\n    start: usize,\n    end: usize,\n}\n"
            "pub enum Shape {\n    Low { m: usize, n: usize, k: usize, u: Vec<C>, v: Vec<C> },\n}\n"
        ),
        "tool/ports.py": (
            "@dataclass\nclass Probe:\n    \"\"\"A probe.\n\n    Note: on a layer\n    \"\"\"\n    layer: int\n    a: tuple[float, float]\n    b: tuple[float, float]\n"
            "    def length(self) -> float:\n        width: float = 0.0\n        return width\n"
            "@dataclass\nclass PortSegment:\n    layer: int\n    a: tuple[float, float]\n    b: tuple[float, float] = (0.0, 0.0)\n"
        ),
    })
    findings = [(f.path, f.line, f.detail) for f in engine.findings(Codebase(repo)) if f.check == "duplicate"]
    assert findings == [("src/hlu.rs", 1, "identical to src/aca.rs:2"), ("tool/ports.py", 14, "identical to tool/ports.py:2")]

    write(repo, {"negentropy.toml": "[duplicate]\nfields = 2\n"})
    assert ("src/hlu.rs", 19) in {(f.path, f.line) for f in engine.findings(Codebase(repo)) if f.check == "duplicate"}


IMPORTING = {
    "Cargo.toml": (
        "[workspace]\nmembers = [\"crates/*\"]\n\n[workspace.dependencies]\n"
        "rayon = \"1\"\nfaer = \"0.20\"\nrslab = { path = \"vendor/rslab\" }\n"
    ),
    "crates/runtime/Cargo.toml": (
        "[package]\nname = \"mom-rt\"\n\n[dependencies]\nrayon.workspace = true\nfaer = { workspace = true }\n"
        "num-complex = \"0.4\"\n\n[target.'cfg(windows)'.dependencies]\nwinapi = \"0.3\"\n\n"
        "[dev-dependencies]\nlinear = { package = \"faer\", version = \"0.20\" }\n"
    ),
    "crates/runtime/src/par.rs": "pub use rayon::join;\nuse std::thread;\n",
    "crates/solver/Cargo.toml": (
        "[package]\nname = \"solver\"\n\n[dependencies]\nmom-rt = { path = \"../runtime\" }\nrayon = { workspace = true }\n"
    ),
    "crates/solver/src/lib.rs": (
        "use std::{thread, sync::Mutex};\n"
        "use mom_rt::par;\n"
        "use std::threads::Pool;\n"
        "pub fn solve() -> f64 {\n"
        "    let (a, b) = rayon::join(|| 1.0, || 2.0);\n"
        "    let m: faer::MatRef<'_, f64> = par::view();\n"
        "    assert!(a < b, \"{} threads in rayon::join\", rayon::current_num_threads());\n"
        "    a + b\n"
        "}\n"
        "#[cfg(test)]\n"
        "mod tests {\n"
        "    use rayon::prelude::*;\n"
        "}\n"
    ),
    "vendor/rslab/Cargo.toml": "[package]\nname = \"rslab\"\n",
    "tool/pyproject.toml": (
        "[project]\nname = \"tool\"\ndependencies = [\n  \"numpy>=1.20\",\n  \"PyYAML>=6\",\n]\n\n"
        "[project.optional-dependencies]\ntest = [\"tool[extra]\", \"pytest\"]\n\n"
        "[tool.grid]\nsizes = [\n  [1, 2],\n  [3, 4]\n]\n"
    ),
    "tool/run.py": "import numpy.linalg as la\nfrom yaml import safe_load\nfrom . import local\nimport os.path\n",
}
ALLOWED_IMPORTS = (
    "exempt = [\"vendor/**\"]\n\n[imports]\n"
    "rayon = [\"crates/runtime/src/par.rs\"]\n"
    "\"std::thread\" = [\"crates/runtime/src/**\"]\n"
    "num-complex = [\"**\"]\n"
    "faer = [\"crates/runtime/src/linalg.rs\"]\n"
    "numpy = [\"tool/linalg.py\"]\n"
    "yaml = [\"**\"]\n"
    "pytest = [\"**\"]\n"
)


def test_a_dependency_is_imported_only_where_its_entry_allows_and_needs_an_entry(repo):
    write(repo, {**IMPORTING, "negentropy.toml": "exempt = [\"vendor/**\"]\n"})
    assert [f for f in engine.findings(Codebase(repo)) if f.check == "imports"] == []

    write(repo, {"negentropy.toml": ALLOWED_IMPORTS})
    findings = {(f.path, f.line, f.detail) for f in engine.findings(Codebase(repo)) if f.check == "imports"}
    assert findings == {
        ("crates/solver/src/lib.rs", 1, "std::thread may only be used in crates/runtime/src/**"),
        ("crates/solver/src/lib.rs", 5, "rayon may only be used in crates/runtime/src/par.rs"),
        ("crates/solver/src/lib.rs", 6, "faer may only be used in crates/runtime/src/linalg.rs"),
        ("crates/solver/src/lib.rs", 7, "rayon may only be used in crates/runtime/src/par.rs"),
        ("tool/run.py", 1, "numpy may only be used in tool/linalg.py"),
        ("Cargo.toml", 7, "rslab has no entry under `imports`"),
        ("crates/runtime/Cargo.toml", 10, "winapi has no entry under `imports`"),
        ("crates/runtime/Cargo.toml", 13, "linear has no entry under `imports`"),
        ("tool/pyproject.toml", 5, "PyYAML has no entry under `imports`"),
    }


def test_a_new_dependency_and_its_first_import_in_a_crate_are_listed(repo, monkeypatch, capsys):
    write(repo, {**IMPORTING, "negentropy.toml": "exempt = [\"vendor/**\"]\n"})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Start")
    monkeypatch.chdir(repo)
    write(repo, {
        "crates/solver/Cargo.toml": IMPORTING["crates/solver/Cargo.toml"] + "faer = { workspace = true }\n",
        "crates/runtime/src/pool.rs": "use rayon::ThreadPool;\n",
        "negentropy.toml": ALLOWED_IMPORTS,
    })
    assert main(["changes", "HEAD"]) == 0
    printed = capsys.readouterr().out
    section = printed.split("## dependency (2)\n")[1].split("\n\n## ")[0]
    assert section.splitlines()[-2:] == [
        "- crates/solver/Cargo.toml:7  faer",
        "- crates/solver/src/lib.rs:6  faer, first import for crates/solver/Cargo.toml",
    ]
    assert "\n- imports faer: crates/runtime/src/linalg.rs\n" in printed


def test_a_configuration_that_is_not_toml_is_named_in_the_error(repo, monkeypatch, capsys):
    write(repo, {"negentropy.toml": "public = [\n"})
    monkeypatch.chdir(repo)
    assert main([]) == 2
    assert capsys.readouterr().err.startswith("negentropy: negentropy.toml: ")


def changes_listed(repo, monkeypatch, capsys, start, change):
    write(repo, start)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Start")
    monkeypatch.chdir(repo)
    write(repo, change)
    assert main(["changes", "HEAD"]) == 0
    sections = capsys.readouterr().out.split("\n## ")[1:]
    return {section.split(" (")[0]: {line for line in section.splitlines() if line.startswith("- ")} for section in sections}


def test_a_new_trait_or_interface_with_one_implementation_is_a_question(repo, monkeypatch, capsys):
    start = {"src/old.rs": "pub trait Old {\n    fn run(&self);\n}\nimpl Old for Lu {\n    fn run(&self) {}\n}\n"}
    change = {
        "src/solve.rs": (
            "pub trait Solver {\n    fn solve(&self, b: &mut [f64]);\n}\n"
            "impl Solver for Lu {\n    fn solve(&self, b: &mut [f64]) {}\n}\n"
            "pub trait Kernel<T> {\n    fn eval(&self, x: T) -> T;\n}\n"
            "macro_rules! kernel {\n    ($t:ty) => {\n        impl<T: Copy> $crate::Kernel<T> for $t {\n"
            "            fn eval(&self, x: T) -> T { x }\n        }\n    };\n}\n"
        ),
        "web/store.ts": (
            "export interface Store {\n  get(key: string): number;\n}\n"
            "export interface Shape {\n  width: number;\n}\n"
            "export class Memory implements Store {\n  get(key: string) { return 0; }\n}\n"
        ),
    }
    assert changes_listed(repo, monkeypatch, capsys, start, change)["single-implementation"] == {
        "- src/solve.rs:1  Solver: 1",
        "- src/solve.rs:7  Kernel: 1",
        "- web/store.ts:1  Store: 1",
    }


def test_a_new_function_that_only_passes_its_parameters_on_is_a_question(repo, monkeypatch, capsys):
    start = {"src/lib.rs": "fn solve(a: &[f64], b: &mut [f64]) {\n    b[0] = a[0];\n}\n"}
    change = {
        "src/lib.rs": start["src/lib.rs"] + (
            "pub fn lower(a: &[f64], b: &mut [f64]) {\n    solve(a, b);\n}\n"
            "fn swapped(a: &[f64], b: &[f64]) -> f64 {\n    dot(b, a)\n}\n"
            "fn rows(n: usize) -> Rows {\n    Rows(n)\n}\n"
            "impl Display for Lu {\n    fn fmt(&self, f: &mut Formatter) -> Result {\n        show(f)\n    }\n}\n"
            "pub fn apply(x: &mut [f64]) {\n    lower(&A, x);\n    swapped(x, x);\n    rows(2);\n}\n"
        ),
    }
    assert changes_listed(repo, monkeypatch, capsys, start, change)["pass-through"] == {"- src/lib.rs:4  lower: 1"}


def test_a_new_default_that_no_caller_overrides_is_a_question(repo, monkeypatch, capsys):
    start = {"negentropy.toml": "public = [\"src/api/**\"]\n"}
    change = {
        "src/solve.py": (
            "from dataclasses import dataclass, replace\n\n\n"
            "def solve(a, tol=1e-6, *, steps=10):\n    return a\n\n\n"
            "class Solver:\n    def __init__(self, n, rate=0.5):\n        self.n = n\n\n"
            "    @classmethod\n    def make(cls, n):\n        return cls(n, rate=0.1)\n\n"
            "    def __repr__(self, fmt=None):\n        return ''\n\n\n"
            "@dataclass\nclass Options:\n    tol: float = 1e-6\n    size: int = 3\n\n\n"
            "def run(x):\n    solve(x, 1e-8)\n    return replace(Options(), tol=1e-9)\n"
        ),
        "src/api/entry.py": "def entry(x, scale=1.0):\n    return x\n",
    }
    assert changes_listed(repo, monkeypatch, capsys, start, change)["unused-default"] == {
        "- src/solve.py:4  solve.steps: 0",
        "- src/solve.py:21  Options.size: 0",
    }


def test_a_new_abstraction_with_a_second_use_is_not_listed(repo, monkeypatch, capsys):
    change = {
        "src/lib.rs": (
            "pub trait Solver {\n    fn solve(&self);\n}\n"
            "impl Solver for Lu {\n    fn solve(&self) {}\n}\n"
            "impl Solver for Qr {\n    fn solve(&self) {}\n}\n"
            "fn lower(a: &[f64], b: &mut [f64]) {\n    solve(a, b)\n}\n"
            "pub fn apply(x: &mut [f64]) {\n    lower(&A, x);\n    println!(\"{:?}\", lower(&B, x));\n}\n"
        ),
        "src/run.py": "def run(x, scale=1.0):\n    return x\n\n\ndef main():\n    run(1, 2.0)\n",
    }
    listed = changes_listed(repo, monkeypatch, capsys, {"negentropy.toml": "public = []\n"}, change)
    assert not {"single-implementation", "pass-through", "unused-default"} & listed.keys()


def test_a_use_in_test_code_is_no_second_use(repo, monkeypatch, capsys):
    change = {
        "src/lib.rs": (
            "pub trait Solver {\n    fn solve(&self);\n}\n"
            "impl Solver for Lu {\n    fn solve(&self) {}\n}\n"
            "fn lower(a: &[f64], b: &mut [f64]) {\n    solve(a, b)\n}\n"
            "pub fn apply(x: &mut [f64]) {\n    lower(&A, x);\n}\n"
            "#[cfg(test)]\nmod tests {\n    #[test]\n    fn lowers() {\n        super::lower(&A, &mut X);\n    }\n}\n"
        ),
        "tests/mock.rs": "impl Solver for Mock {\n    fn solve(&self) {}\n}\n",
        "src/run.py": "def run(x, scale=1.0):\n    return x\n\n\ndef main():\n    run(1)\n",
        "tests/test_run.py": "def test_scale():\n    assert run(1, scale=2.0) == 1\n",
    }
    listed = changes_listed(repo, monkeypatch, capsys, {"negentropy.toml": "public = []\n"}, change)
    assert listed["single-implementation"] == {"- src/lib.rs:1  Solver: 1"}
    assert listed["pass-through"] == {"- src/lib.rs:7  lower: 1"}
    assert listed["unused-default"] == {"- src/run.py:1  run.scale: 0"}


def test_changes_read_the_revision_with_the_current_configuration(repo, monkeypatch, capsys):
    retired = '[[reported]]\ncheck = "retired"\nmatch = \'useEffect\'\nreason = "A check of an older release."\n'
    write(repo, {"negentropy.toml": retired, "src/app.ts": "export const x = 1;\n"})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Start")
    monkeypatch.chdir(repo)
    write(repo, {"negentropy.toml": ""})
    assert main(["changes", "HEAD"]) == 0
    assert capsys.readouterr().out == "negentropy: no changes since HEAD that the owner needs to review\n"
