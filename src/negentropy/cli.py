from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from negentropy import changes, messages
from negentropy.codebase import Codebase, changed_since, export, has_revision, inside_repository, root_of
from negentropy.config import CONFIG_NAME, Config, lowered_budgets
from negentropy.engine import Engine
from negentropy.finding import Finding, ToolError
from negentropy.report import counts, render, unresolved, with_reported
from negentropy.rules import Rulebook


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="negentropy", description="Checks the whole codebase and lists the findings.")
    commands = top.add_subparsers(dest="command")
    check = commands.add_parser("check", help="check the codebase of the current repository (the default)")
    check.add_argument(
        "--against", metavar="REVISION", help="pass if no check has more findings than at this revision"
    )
    commands.add_parser("next", help="check the codebase and list only the phase to fix next")
    commands.add_parser("budget", help="lower every budget in negentropy.toml to the code lines of its group")
    history = commands.add_parser("commits", help="check the commit messages of a revision range")
    history.add_argument("revisions")
    history.add_argument("--title", default="", help="the title of the pull request")
    history.add_argument("--description", default="", help="the description of the pull request")
    changed = commands.add_parser("changes", help="list the changes since a revision that the owner reviews")
    changed.add_argument("revision")
    text = commands.add_parser("text", help="check text files, such as an issue comment, before they are posted")
    text.add_argument("paths", nargs="+", metavar="PATH", help="a text file, or - for standard input")
    return top


def read(path: str) -> str:
    return sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")


def lower_budgets(root: Path, book: Rulebook, config: Config) -> str:
    rule = next((rule for rule in book.rules if rule.kind == "budget"), None)
    if rule is None or not config.budget:
        raise ToolError(f"{CONFIG_NAME} has no budgets, or the check budget is off")
    counts = Engine(Codebase(root, config), book).code_lines(rule)
    path = root / CONFIG_NAME
    path.write_bytes(lowered_budgets(path.read_bytes().decode("utf-8"), counts).encode("utf-8"))
    listed = []
    for group, count in counts.items():
        allowed = config.budget[group]
        if count < allowed:
            listed.append(f"- {group}  {count} code lines, budget lowered from {allowed}")
        elif count > allowed:
            listed.append(f"- {group}  {count} code lines, {count - allowed} over the budget of {allowed}")
        else:
            listed.append(f"- {group}  {count} code lines, as budgeted")
    return "\n".join([f"negentropy: the budgets in {CONFIG_NAME} and the code lines of their groups", "", *listed])


def run(args: argparse.Namespace, root: Path, book: Rulebook, config: Config) -> list[Finding]:
    if args.command in (None, "check", "next"):
        return Engine(Codebase(root, config), book).findings()
    allowed = config.characters
    if args.command == "text":
        return [found for path in args.paths for found in messages.of_text(book, "text", path, read(path), allowed)]
    return (
        messages.of_history(book, root, args.revisions, allowed)
        + messages.of_text(book, "text", "pull request title", args.title, allowed)
        + messages.of_text(book, "text", "pull request description", args.description, allowed)
    )


def at_revision(root: Path, revision: str, book: Rulebook, config: Config) -> list[Finding]:
    if not has_revision(root, revision):
        return []
    with tempfile.TemporaryDirectory() as directory:
        files = export(root, revision, Path(directory))
        return Engine(Codebase(Path(directory), config, files), book).findings()


def compared(found: list[Finding], root: Path, revision: str, book: Rulebook, config: Config) -> tuple[str, int]:
    now, before = counts(found), counts(unresolved(at_revision(root, revision, book, config)))
    grown = {check: count for check, count in now.items() if count > before.get(check, 0)}
    if not grown:
        kept = ", ".join(f"{check} {count}" for check, count in sorted(now.items()))
        return f"negentropy: no check has more findings than at {revision} ({kept})", 0
    of_grown = [finding for finding in found if finding.check in grown]
    changed = changed_since(root, revision) if has_revision(root, revision) else set()
    in_changed = [finding for finding in of_grown if finding.path in changed]
    growth = ", ".join(f"{check} {count} ({before.get(check, 0)} at {revision})" for check, count in sorted(grown.items()))
    scope = "in the files changed since then" if in_changed else "in the codebase"
    header = (
        f"negentropy: these checks have more findings than at {revision}: {growth}. "
        f"The findings of these checks {scope} follow."
    )
    return "\n\n".join([header, render(in_changed or of_grown, book)]), 1


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        args = parser().parse_args(argv)
        root = Path.cwd() if args.command == "text" and not inside_repository(Path.cwd()) else root_of(Path.cwd())
        config = Config.load(root)
        book = Rulebook.load(root, config)
        if args.command == "changes":
            print(changes.report(root, args.revision), flush=True)
            return 0
        if args.command == "budget":
            print(lower_budgets(root, book, config), flush=True)
            return 0
        found = run(args, root, book, config)
    except ToolError as error:
        print(f"negentropy: {error}", file=sys.stderr)
        return 2
    against = getattr(args, "against", None)
    open_findings = unresolved(found)
    if against and open_findings:
        report, status = compared(open_findings, root, against, book, config)
    else:
        report = render(open_findings, book, next_phase_only=args.command == "next")
        status = 1 if open_findings else 0
    report = with_reported(report, found, book)
    try:
        print(report, flush=True)
    except BrokenPipeError:
        sys.stdout = None
    return status
