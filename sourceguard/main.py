"""Command-line entry point and public patch validation API."""

import argparse
import sys
from pathlib import Path

from sourceguard.engine import get_change_validation_engine
from sourceguard.config import (
    DEFAULT_CONFIG,
    PRESETS,
    create_policy,
    load_config,
    load_config_at,
    resolve_config,
)
from sourceguard.reporting import render, has_blocking_findings
from sourceguard.git import (
    get_project_root_dir,
    get_changed_files_diffs,
    iter_additions,
    iter_diff_lines,
)

TEMPLATE = """from sourceguard.banrule import BanRule

# File paths are repository-relative globs; code patterns are Python regexes.
BANRULES_MAP = {
    "*.py": [
        BanRule(r"\\bos\\.path\\.join\\s*\\(", "Use pathlib.Path instead."),
    ],
}
"""


def run(diff_output, banrules_map):
    engine = get_change_validation_engine(banrules_map)
    return [
        finding
        for diff in get_changed_files_diffs(diff_output)
        for finding in engine.validate(diff)
    ]


def create_template_toplevel_banned_file(ban_info_path):
    try:
        with ban_info_path.open("x", encoding="utf-8") as file:
            file.write(TEMPLATE)
    except FileExistsError:
        return False
    return True


def _initialize(config, preset):
    if config.exists():
        print(f"Already exists: {config}")
    elif config.suffix == ".json":
        create_policy(config, preset)
        print(f"Created {config}. Starter rules warn until promoted to errors.")
    else:
        if preset:
            raise ValueError("--preset requires a .json config path")
        create_template_toplevel_banned_file(config)
        print(f"Created {config}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Check added Git lines against team rules. Defaults to staged changes."
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--init", action="store_true", help="create a portable JSON policy"
    )
    parser.add_argument(
        "--preset",
        choices=sorted(PRESETS),
        help="starter rules to copy into a new policy (with --init)",
    )
    action.add_argument(
        "--list-presets", action="store_true", help="list built-in starter policies"
    )
    parser.add_argument("--config", help="config path (relative to repository root)")
    parser.add_argument(
        "--config-from",
        metavar="REF",
        help="read the JSON policy from a Git commit instead of the checkout",
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--base",
        metavar="REF",
        help="check committed changes since merge base with REF",
    )
    scope.add_argument(
        "--unstaged",
        action="store_true",
        help="check unstaged changes to tracked files",
    )
    scope.add_argument(
        "--all",
        dest="all_files",
        action="store_true",
        help="check all lines in the Git index",
    )

    action.add_argument(
        "--check-config",
        action="store_true",
        help="validate policy without scanning Git changes",
    )
    parser.add_argument(
        "--fail-on",
        choices=("error", "warning", "never"),
        default="error",
        help="blocking threshold (default: error)",
    )
    parser.add_argument("--format", choices=("text", "json", "github"), default="text")
    args = parser.parse_args(argv)
    if args.init and args.config_from is not None:
        parser.error("--init cannot be combined with --config-from")
    if args.preset and not args.init:
        parser.error("--preset requires --init")
    if args.list_presets:
        for name, rules in PRESETS.items():
            print(f"{name}: " + ", ".join(rule["id"] for rule in rules))
        return 0
    try:
        root = Path(get_project_root_dir())
        if args.config_from is not None:
            config = f"{args.config_from}:{args.config or DEFAULT_CONFIG}"
            engine = load_config_at(root, args.config_from, args.config)
        else:
            config = resolve_config(root, args.config)
            if args.init:
                return _initialize(config, args.preset)
            engine = load_config(config)
        if args.check_config:
            print(f"Valid policy: {config}")
            return 0
        lines = iter_diff_lines(
            root, args.base, unstaged=args.unstaged, all_files=args.all_files
        )
        findings = list(engine.scan(iter_additions(lines)))
        output = render(findings, args.format)
        if output:
            print(output)
        return int(has_blocking_findings(findings, args.fail_on))
    except Exception as exc:
        print(f"sourceguard: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
