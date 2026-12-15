"""Read Git patches without changing the caller's working directory."""

import ast
import re
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Iterator, List, Tuple


class GitError(ValueError):
    pass


def _git(*args, cwd=None):
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode:
        raise GitError(
            result.stderr.decode("utf-8", "replace").strip() or "Git command failed"
        )
    return result.stdout.decode("utf-8")


def get_project_root_dir() -> str:
    return _git("rev-parse", "--show-toplevel").rstrip("\n")


def _commit(root, ref):
    if not ref or ref.startswith("-"):
        raise GitError(f"Invalid Git ref: {ref!r}")
    try:
        return _git("rev-parse", "--verify", f"{ref}^{{commit}}", cwd=root).strip()
    except GitError as exc:
        raise GitError(f"Cannot resolve {ref!r} to a commit: {exc}") from exc


def read_policy_at(root, ref, path):
    commit = _commit(root, ref)
    return _git("cat-file", "blob", f"{commit}:{path}", cwd=root)


def iter_diff_lines(root_dir, base=None, *, unstaged=False, all_files=False):
    """Stream a patch and check Git's exit code before accepting the result."""
    args = [
        "git",
        "-c",
        "core.quotePath=false",
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--no-relative",
        "--unified=0",
        "--find-renames",
        "--src-prefix=a/",
        "--dst-prefix=b/",
    ]
    if base is not None:
        args.append(f"{_commit(root_dir, base)}...HEAD")
    elif not unstaged:
        args.append("--cached")
        if all_files:
            # Git supplies the empty tree even in an unborn or SHA-256 repository.
            args.append(
                _git("hash-object", "-t", "tree", "--stdin", cwd=root_dir).strip()
            )

    # A file for stderr avoids deadlock when Git emits a large number of warnings.
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        [*args, "--"], cwd=root_dir, stdout=subprocess.PIPE, stderr=errors
    ) as process:
        for raw in process.stdout:
            # Only LF delimits patch records. Universal newlines split embedded CRs.
            yield raw.decode("utf-8", "replace").removesuffix("\n").removesuffix("\r")
        if process.wait():
            errors.seek(0)
            raise GitError(
                errors.read().decode("utf-8", "replace").strip() or "Git diff failed"
            )


def get_diff_output(root_dir: str, base=None) -> str:
    """Compatibility API for callers that need the entire patch."""
    return "".join(line + "\n" for line in iter_diff_lines(root_dir, base))


@dataclass(frozen=True)
class FileDiff:
    filepath: str
    diff_lines: List[str]


_HUNK = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def iter_additions(iterator: Iterator[str]) -> Iterator[Tuple[str, int, str]]:
    """Yield destination path, one-based line number and unprefixed source."""
    filename = ""
    line_no = remaining = 0
    for line in iterator:
        if line.startswith("diff --git "):
            filename, remaining = "", 0
        elif remaining and line.startswith("+"):
            if filename:
                yield filename, line_no, line[1:]
            line_no += 1
            remaining -= 1
        elif remaining and line.startswith(" "):
            line_no += 1
            remaining -= 1
        elif line.startswith("+++ "):
            path = line[4:].split("\t", 1)[0]
            if path.startswith('"'):
                path = ast.literal_eval(path)
            filename = path[2:] if path.startswith("b/") else ""
        elif line.startswith("@@ "):
            match = _HUNK.match(line)
            if match:
                line_no = int(match[1])
                remaining = int(match[2]) if match[2] is not None else 1


def parse_file_diff(iterator: Iterator[str]) -> Iterator[FileDiff]:
    filename, added_lines = "", []
    for path, line_no, source in iter_additions(iterator):
        if path != filename and added_lines:
            yield FileDiff(filename, added_lines)
            added_lines = []
        filename = path
        added_lines.append(f"{line_no}: {source}")
    if added_lines:
        yield FileDiff(filename, added_lines)


def get_changed_files_diffs(diff_output: str) -> Iterator[FileDiff]:
    yield from parse_file_diff(iter(diff_output.split("\n")))
