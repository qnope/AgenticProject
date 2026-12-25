"""Command line: python -m agentic_project check|matrix|impact <project>."""
from __future__ import annotations

import argparse
import json
import sys

from .check import STAGES
from .errors import ERROR, DocumentFormatError, UnknownIdentifierError
from .matrix import matrix_tables
from .project import Project, get_project

EXIT_OK = 0
EXIT_ERRORS = 1  # the project has errors
EXIT_USAGE = 2  # wrong command, unknown project or identifier


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m agentic_project")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="report the problems of a project")
    check.add_argument("project", help="project name")
    check.add_argument("--stage", choices=STAGES, default="all")
    check.add_argument("--json", action="store_true", help="print a JSON list of problems")
    check.set_defaults(run=_check)

    matrix = commands.add_parser("matrix", help="write the matrix and indexes, print a table")
    matrix.add_argument("project", help="project name")
    matrix.set_defaults(run=_matrix)

    impact = commands.add_parser("impact", help="show what depends on a need, a rule or an asset")
    impact.add_argument("project", help="project name")
    impact.add_argument("id", help="identifier of a need, a rule or an asset")
    impact.set_defaults(run=_impact)
    return parser


def _check(project: Project, args: argparse.Namespace) -> int:
    problems = project.check(args.stage)
    errors = sum(p.severity == ERROR for p in problems)
    if args.json:
        print(json.dumps([p.to_dict() for p in problems], indent=2, ensure_ascii=False))
    else:
        for problem in problems:
            print(problem)
        print(f"{errors} error(s), {len(problems) - errors} warning(s)")
    return EXIT_ERRORS if errors else EXIT_OK


def _matrix(project: Project, args: argparse.Namespace) -> int:
    print(matrix_tables(project.write_matrix()), end="")
    return EXIT_OK


def _impact(project: Project, args: argparse.Namespace) -> int:
    found = project.impact(args.id)
    print("Documents:")
    for file in found["documents"]:
        print(f"- {file}")
    for title, elements in (("Rules", project.rules), ("Assets", project.assets)):
        if title.casefold() in found:
            print(f"{title}:")
        for element in elements:
            if element.id in found.get(title.casefold(), ()):
                print(f"- {element.id} [{element.status}]: {' '.join(element.text.split())}")
    print("Stories:")
    for story in project.stories:
        if story.id in found["stories"]:
            print(f"- {story.id} [{story.status}]: {story.title}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)  # exits with EXIT_USAGE by itself
    try:
        project = get_project(args.project)
    except (UnknownIdentifierError, ValueError) as e:
        print(e, file=sys.stderr)
        return EXIT_USAGE
    try:
        with project.lock():  # one consistent view of the project
            return args.run(project, args)
    except DocumentFormatError as e:
        print(e, file=sys.stderr)
        return EXIT_ERRORS
    except UnknownIdentifierError as e:
        print(e, file=sys.stderr)
        return EXIT_USAGE
