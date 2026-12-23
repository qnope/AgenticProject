"""Command line: python -m agentic_project check|matrix|impact <project>."""
from __future__ import annotations

import argparse
import json
import sys

from .check import STAGE_ALL, STAGES
from .errors import DocumentFormatError, ProjectNotFoundError, UnknownIdentifierError
from .matrix import matrix_table
from .problems import ERROR
from .project import Project, get_project

EXIT_OK = 0
EXIT_ERRORS = 1  # the project has errors
EXIT_USAGE = 2  # wrong command, unknown project or identifier


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m agentic_project")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="report the problems of a project")
    check.add_argument("project", help="project name")
    check.add_argument("--stage", choices=STAGES, default=STAGE_ALL)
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
    print(matrix_table(project.write_matrix()), end="")
    return EXIT_OK


def _impact(project: Project, args: argparse.Namespace) -> int:
    found = project.impact(args.id)
    rules = {r.id: r for r in project.rules}
    print("Documents:")
    for file in found["documents"]:
        print(f"- {file}")
    print("Rules:")
    for identifier in found["rules"]:
        rule = rules[identifier]
        print(f"- {identifier} [{rule.status}]: {' '.join(rule.text.split())}")
    if "assets" in found:
        print("Assets:")
        for identifier in found["assets"]:
            asset = project.asset(identifier)
            print(f"- {identifier} [{asset.status}]: {' '.join(asset.text.split())}")
    print("Stories:")
    for identifier in found["stories"]:
        story = project.story(identifier)
        print(f"- {identifier} [{story.status}]: {story.title}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)  # exits with EXIT_USAGE by itself
    try:
        project = get_project(args.project)
    except (ProjectNotFoundError, ValueError) as e:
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
