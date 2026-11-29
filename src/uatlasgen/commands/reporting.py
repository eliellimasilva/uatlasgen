"""Machine-readable command reports.

Commands print a human-readable summary by default. Adding ``--json`` switches
them to a single JSON object on stdout, so the CLI can be driven from scripts
and CI. Successful reports always contain ``"command"`` and ``"ok": true``;
failures contain ``"ok": false`` and an ``"error"`` message, exit with status 1,
and keep the JSON on stdout so it can be parsed regardless of the outcome.
"""

from __future__ import annotations

import json
from argparse import ArgumentParser, Namespace
from typing import Any, NoReturn


def wants_json(args: Namespace) -> bool:
    """Return True when the command was asked for a JSON report."""
    return bool(getattr(args, "json", False))


def emit(payload: dict[str, Any]) -> None:
    """Write a JSON report to stdout."""
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def fail(args: Namespace, parser: ArgumentParser, command: str, message: str) -> NoReturn:
    """Report a command failure in the requested format and exit."""
    if wants_json(args):
        emit({"command": command, "ok": False, "error": message})
        raise SystemExit(1)
    parser.error(message)


def add_argument(parser: ArgumentParser) -> None:
    """Register the shared ``--json`` flag."""
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a machine-readable JSON report on stdout (errors exit with status 1)",
    )


__all__ = ["add_argument", "emit", "fail", "wants_json"]
