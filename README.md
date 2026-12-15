# Sourceguard

[![Tests](https://github.com/whosayn/sourceguard/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/whosayn/sourceguard/actions/workflows/tests.yml)
[![Release](https://github.com/whosayn/sourceguard/actions/workflows/release.yml/badge.svg)](https://github.com/whosayn/sourceguard/actions/workflows/release.yml)
[![PyPI](https://img.shields.io/pypi/v/sourceguard)](https://pypi.org/project/sourceguard/)

**Catch the next deprecated API call without flagging the previous 5,000.**

Sourceguard checks the lines you add to Git against rules your team writes.
Use it to keep focused tests, debugger calls, or retired APIs out of a change.
Each finding tells the author what to do next.

```console
$ sourceguard
tests/cart.test.ts:12: warning [js-no-focused-tests] Remove .only so the full test suite runs.
```

Runs locally with Git and Python 3.9+. No third-party runtime dependencies.

## Try it in a Git repository

```sh
python -m pip install sourceguard
sourceguard --init --preset python
sourceguard --check-config
sourceguard
```

The Python starter flags `breakpoint()` and `pdb.set_trace()`. Use
`--preset javascript` for JavaScript and TypeScript. Both start with warnings.
Stage a change with `git add` and rerun `sourceguard`. Commit the generated
`sourceguard.json` to share the rules. Initialization leaves existing policies alone.

> **Development version** — To try `--unstaged`, `--all`, `--config-from` and
> policy examples before the next release, run `python -m pip install .` from
> this checkout. The PyPI 1.0.3 release supports staged and branch checks.

## Choose what to check

| Command | Lines checked |
| --- | --- |
| `sourceguard` | Staged additions, exactly as they appear in the index |
| `sourceguard --unstaged` | Tracked working tree additions since staging |
| `sourceguard --base origin/main` | Committed additions since the merge base with `origin/main` |
| `sourceguard --all --fail-on never` | Every line in the index, including existing code, as a nonblocking audit |

Choose one scope. None includes untracked files. Run from any directory in the
repository. The policy comes from the working tree unless you use `--config-from`.

## Write a rule and test it

This policy flags a deprecated client in TypeScript while allowing a legacy test
fixture. The optional `examples` check both behaviors whenever the policy loads.

```json
{
  "version": 1,
  "exclude": ["vendor/*", "dist/*"],
  "rules": [
    {
      "id": "use-approved-client",
      "literal": "legacyClient(",
      "message": "Use approvedClient() instead of the deprecated client.",
      "files": ["*.ts", "*.tsx"],
      "exclude": ["tests/legacy/*"],
      "severity": "warning"
    }
  ],
  "examples": [
    {"path": "src/cart.ts", "line": "legacyClient()", "expect": ["use-approved-client"]},
    {"path": "tests/legacy/cart.ts", "line": "legacyClient()", "expect": []}
  ]
}
```

Run `sourceguard --check-config` to test the policy without a diff. Each
`expect` lists every matching rule ID, in any order. An empty list means the
line should pass. A mismatch reports the example, path, expected IDs and actual
IDs, and exits with code 2. See [the Python policy used in this repository](https://github.com/whosayn/sourceguard/blob/main/examples/python.json).

`literal` matches exactly, including punctuation. For flexible matching, replace
it with `"pattern": "\\blegacyClient\\s*\\("`. Specify exactly one of these fields.
The policy rejects invalid regexes, unknown fields, duplicate IDs and duplicate JSON keys.

## Roll out without disrupting developers

```sh
sourceguard --base origin/main --fail-on never   # observe all findings
sourceguard --base origin/main                  # block errors, report warnings
sourceguard --base origin/main --fail-on warning # block both
```

Change individual rules from `"warning"` to `"error"` as they become trusted.
Rules without a severity default to `error`. Even with `--fail-on never`, broken
configuration or Git failures return exit code 2.

| Exit code | Meaning |
| --- | --- |
| 0 | No blocking findings, or successful setup/validation |
| 1 | Findings reached the selected blocking threshold |
| 2 | Configuration, Git, or invocation error |

## Pre-commit

Add this to `.pre-commit-config.yaml` and run `pre-commit install`.

```yaml
repos:
  - repo: https://github.com/whosayn/sourceguard
    rev: v1.0.3
    hooks:
      - id: sourceguard
```

This pinned release supports version 1 rules without the optional `examples`.
The hook checks staged additions once, even with `pre-commit run --all-files`.

## CI and GitHub annotations

To review a branch with the policy from the target branch, fetch enough history
to include their merge base and run the following with the development version.

```sh
sourceguard --base origin/main --config-from origin/main --format github
```

`--base` selects the code change. `--config-from` reads `sourceguard.json` directly
from a Git commit. Together they let you review a proposed rule change under the
existing rules. For a custom policy add `--config ci/rules.json`. Use a
repository-relative JSON path with forward slashes. A missing ref or policy
fails the check without falling back to the checkout or executing a Python policy.

In a GitHub Actions job with Sourceguard installed, `--format github` emits
file/line annotations for findings. It needs no API token or comment bot.
`--format json` emits an array with `path`, `line` (integer), `pattern`,
`description`, `rule_id`, and `severity`; a clean run returns `[]`.
Diagnostics go to stderr.

## Configuration and matching reference

`sourceguard.json` takes precedence over the legacy `.banned` Python config.
Existing `.banned` policies still work, and `--init` never overwrites an existing
policy. `--config path/to/rules.json` selects an alternate config relative to the
repository root. Use a `.json` suffix for declarative policies; other config
paths use the legacy Python loader. `python -m sourceguard` works too.

- `version` must be `1`; `rules` must be an array, which may be empty.
- Each JSON rule needs a unique `id`, a `message`, nonempty `files`, and exactly
  one of `literal` or `pattern`. `exclude` and `severity` are optional.
- File selectors and exclusions are repository-relative globs. `*.py` matches
  Python files at any depth. `vendor/*` includes nested files under the root
  `vendor` directory: `*` can cross directory separators.
- Every matching rule runs. A rule matching several file globs reports only once
  per added line. Separate rules can report on the same line.
- Patterns are Python regexes applied independently to each added line.
  Whitespace is preserved and anchors match source text, not line numbers.
- Deleted lines, unchanged context, pure renames, and Git binary patches are
  ignored. Modified lines count as newly added lines.

Legacy example:

```python
from sourceguard.banrule import BanRule

BANRULES_MAP = {
    "*.py": [
        BanRule(
            r"\bos\.path\.join\s*\(",
            "Use pathlib.Path instead.",
            excluded_paths=["vendor/*"],
            id="use-pathlib",
            severity="warning",
        )
    ]
}
```

Legacy rules without IDs get a deterministic ID derived from their pattern.
Their default severity remains `error`, and the Python `run()` API still returns
its original four-element tuples.

JSON policies are data; `.banned` is executable Python. By default both are
loaded from the working tree, including in CI. Only load Python configs you trust. Matching is
line-based and syntax-unaware: comments and strings can match, multiline
patterns are unsupported, and rules should be reviewed for false positives.
Sourceguard is a lightweight team policy check, not a security scanner or a
replacement for language-aware linting.

## Development

```sh
python -m unittest discover -s tests -v
```

Tests use temporary Git repositories. CI also checks the full index with
`sourceguard --config-from HEAD --config examples/python.json --all`.

## Releases

Publishing a GitHub release triggers tests, package builds, and automatic PyPI
publishing. Maintainers can preview a release with `python scripts/release.py`,
build wheels locally with `python scripts/release.py --build`,
and create it with `python scripts/release.py --publish` after merging the version
change to `main`. See [the release guide](docs/releasing.md) for the one-time PyPI
setup and release steps.
