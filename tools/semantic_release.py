"""Semantic versioning helper for the release workflow (stdlib only).

Maps conventional commit messages to SemVer bumps:
- breaking change (`type!:` or `BREAKING CHANGE:`) -> major
- `feat:` -> minor
- `fix:`, `perf:`, `revert:` -> patch
- everything else -> no bump

Usage:
    python tools/semantic_release.py --bump auto --github-output "$GITHUB_OUTPUT"
    python tools/semantic_release.py --apply --version 0.3.0 --commit abc1234
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VERSION_FILE = REPO_ROOT / "config" / "version.yaml"
_SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_CONVENTIONAL = re.compile(
    r"^(?P<type>[A-Za-z]+)(?:\((?P<scope>[^)]+)\))?(?P<breaking>!)?:\s"
)
BUMP_ORDER = {"none": 0, "patch": 1, "minor": 2, "major": 3}
PATCH_TYPES = {"fix", "perf", "revert"}


class ReleaseError(ValueError):
    """Invalid release metadata/input."""


def parse_version(value: str) -> tuple[int, int, int]:
    match = _SEMVER.match((value or "").strip().lstrip("v"))
    if not match:
        raise ReleaseError(f"invalid SemVer version: {value!r}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def next_version(current: str, bump: str) -> str:
    major, minor, patch = parse_version(current)
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    if bump == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if bump == "none":
        return f"{major}.{minor}.{patch}"
    raise ReleaseError(f"unknown bump: {bump!r}")


def bump_for_message(message: str) -> str:
    text = (message or "").strip()
    if not text:
        return "none"
    header = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if header.startswith("chore(release):") or "[skip ci]" in header:
        return "none"
    match = _CONVENTIONAL.match(header)
    if not match:
        return "none"
    if match.group("breaking") or "BREAKING CHANGE:" in text or "BREAKING-CHANGE:" in text:
        return "major"
    kind = match.group("type").lower()
    if kind == "feat":
        return "minor"
    if kind in PATCH_TYPES:
        return "patch"
    return "none"


def determine_bump(messages: list[str], *, requested: str = "auto") -> str:
    requested = (requested or "auto").strip().lower()
    if requested not in {"auto", "none", "patch", "minor", "major"}:
        raise ReleaseError("bump must be auto, none, patch, minor or major")
    if requested != "auto":
        return requested
    best = "none"
    for message in messages:
        candidate = bump_for_message(message)
        if BUMP_ORDER[candidate] > BUMP_ORDER[best]:
            best = candidate
    return best


def update_version_file(
    path: str | Path,
    *,
    version: str,
    build_id: str,
    timestamp_utc: str,
    commit: str,
) -> None:
    target = Path(path)
    parse_version(version)
    lines = target.read_text(encoding="utf-8").splitlines()
    updated_version = False
    in_build = False
    replaced_build: set[str] = set()
    out: list[str] = []
    build_values = {
        "id": f'"{build_id}"',
        "timestamp_utc": f'"{timestamp_utc}"',
        "commit": f'"{commit}"',
    }
    for line in lines:
        if line.startswith("application:"):
            line = re.sub(r'^(application:\s*)"[^"]*"', rf'\g<1>"{version}"', line)
            updated_version = True
            out.append(line)
            continue
        if line.startswith("build:"):
            in_build = True
            out.append(line)
            continue
        if in_build and line and not line[0].isspace():
            in_build = False
        if in_build:
            for key, value in build_values.items():
                if re.match(rf"^\s+{key}:", line):
                    comment = ""
                    if "#" in line:
                        comment = "  #" + line.split("#", 1)[1]
                    line = f"  {key}: {value}{comment}"
                    replaced_build.add(key)
                    break
        out.append(line)
    if not updated_version:
        raise ReleaseError(f"application version line not found in {target}")
    if not replaced_build:
        raise ReleaseError(f"build block not found in {target}")
    target.write_text("\n".join(out) + "\n", encoding="utf-8")


def _git(repo: Path, args: list[str]) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ReleaseError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def read_current_version(path: Path) -> str:
    match = re.search(r'^application:\s*"([^"]+)"', path.read_text(encoding="utf-8"), re.M)
    if not match:
        raise ReleaseError(f"application version not found in {path}")
    version = match.group(1)
    parse_version(version)
    return version


def latest_tag(repo: Path) -> str | None:
    result = subprocess.run(
        ["git", "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    tag = result.stdout.strip()
    return tag or None


def commits_since(repo: Path, tag: str | None) -> list[str]:
    revision = f"{tag}..HEAD" if tag else "HEAD"
    raw = _git(repo, ["log", "--format=%B%x1e", revision])
    return [part.strip() for part in raw.split("\x1e") if part.strip()]


def _append_output(path: str | None, values: dict[str, str]) -> None:
    if not path:
        return
    with open(path, "a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python tools/semantic_release.py")
    parser.add_argument("--repo", default=str(REPO_ROOT))
    parser.add_argument("--version-file", default=None)
    parser.add_argument("--bump", default="auto")
    parser.add_argument("--tag", default=None, help="override last release tag (default: auto-detect)")
    parser.add_argument("--github-output", default=None)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--version", default=None, help="version for --apply")
    parser.add_argument("--commit", default=None)
    parser.add_argument("--timestamp", default=None)
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    version_file = Path(args.version_file).resolve() if args.version_file else repo / "config" / "version.yaml"
    try:
        if args.apply:
            if not args.version:
                raise ReleaseError("--version is required with --apply")
            version = args.version.strip().lstrip("v")
            parse_version(version)
            timestamp = args.timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            commit = (args.commit or "local").strip()
            try:
                moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(timezone.utc)
            except ValueError as exc:
                raise ReleaseError(f"invalid timestamp: {timestamp!r}") from exc
            build_id = f"{moment.strftime('%Y%m%dT%H%M%SZ')}-{commit[:7]}"
            update_version_file(
                version_file,
                version=version,
                build_id=build_id,
                timestamp_utc=timestamp,
                commit=commit[:7],
            )
            print(json.dumps({"applied": True, "version": version, "build_id": build_id}, indent=2))
            return 0

        current = read_current_version(version_file)
        tag = args.tag if args.tag is not None else latest_tag(repo)
        messages = commits_since(repo, tag)
        bump = determine_bump(messages, requested=args.bump)
        if bump == "none":
            if (args.bump or "auto").lower() == "auto" and not tag:
                release = True  # initial tag/release at the current version
                bump_label = "initial"
            else:
                release = False
                bump_label = "none"
        else:
            release = True
            bump_label = bump
        nxt = next_version(current, bump)
        tag_name = f"v{nxt}"
        result = {
            "current": current,
            "bump": bump_label,
            "next": nxt,
            "tag": tag_name,
            "release": "true" if release else "false",
            "last_tag": tag or "",
            "commits_considered": str(len(messages)),
        }
        print(json.dumps(result, indent=2, sort_keys=True))
        _append_output(args.github_output, result)
        return 0
    except ReleaseError as exc:
        print(f"semantic_release failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
