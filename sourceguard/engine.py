"""Apply every matching rule to newly added source lines."""

import hashlib
import re
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from typing import Dict, Iterable

from sourceguard.banrule import BanRule
from sourceguard.reporting import Finding

BanRulesMap = Dict[str, Iterable[BanRule]]


def path_matches(filepath, pattern):
    return fnmatchcase(filepath, pattern) or PurePosixPath(filepath).match(pattern)


def _compile(rule):
    if not isinstance(rule, BanRule):
        raise ValueError("Rules must be BanRule instances")
    if rule.severity not in ("error", "warning"):
        raise ValueError("Rule severity must be error or warning")
    try:
        regex = re.compile(rule.pattern)
    except (re.error, TypeError) as exc:
        label = f" for {rule.id}" if rule.id else ""
        raise ValueError(
            f"Invalid rule pattern{label} {rule.pattern!r}: {exc}"
        ) from exc
    return regex


def _added_lines(file_diff):
    for line in file_diff.diff_lines:
        number, _, source = line.partition(": ")
        yield file_diff.filepath, int(number), source


class Validator:
    def __init__(self, banrules):
        self.rules = [(rule, _compile(rule)) for rule in banrules]

    def for_path(self, path):
        for rule, regex in self.rules:
            if not any(path_matches(path, glob) for glob in rule.excluded_paths or ()):
                yield rule, regex

    def validate(self, file_diff):
        active = tuple(self.for_path(file_diff.filepath))
        for _, line, source in _added_lines(file_diff):
            for rule, regex in active:
                if regex.search(source):
                    yield rule, str(line)


class ValidationEngine:
    def __init__(self, validators):
        self.validators = validators

    def _rules_for(self, path):
        # Deduplicate overlapping globs once per file, before any regex searches.
        seen = set()
        for pattern, validator in self.validators.items():
            if not path_matches(path, pattern):
                continue
            for rule, regex in validator.for_path(path):
                if id(rule) not in seen:
                    seen.add(id(rule))
                    rule_id = (
                        rule.id
                        or "legacy-"
                        + hashlib.sha256(rule.pattern.encode("utf-8")).hexdigest()[:12]
                    )
                    yield rule, regex, rule_id

    def scan(self, additions):
        previous = None
        for path, line, source in additions:
            if path != previous:
                active = tuple(self._rules_for(path))
                previous = path
            for rule, regex, rule_id in active:
                if regex.search(source):
                    yield Finding(
                        path,
                        line,
                        rule.pattern,
                        rule.description,
                        rule_id,
                        rule.severity,
                    )

    def findings(self, file_diff):
        return self.scan(_added_lines(file_diff))

    def validate(self, file_diff):
        for finding in self.findings(file_diff):
            yield (
                finding.path,
                str(finding.line),
                finding.pattern,
                finding.description,
            )


def get_change_validation_engine(banrules_map: BanRulesMap):
    if not isinstance(banrules_map, dict):
        raise ValueError("BANRULES_MAP must map file globs to lists of BanRule")
    return ValidationEngine(
        {pattern: Validator(rules) for pattern, rules in banrules_map.items()}
    )
