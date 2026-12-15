"""Tests for conventional-commit semantic release logic."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "semantic_release.py"


def _load():
    spec = importlib.util.spec_from_file_location("semantic_release", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_semver_bump_math() -> None:
    module = _load()
    assert module.next_version("0.2.0", "patch") == "0.2.1"
    assert module.next_version("0.2.9", "minor") == "0.3.0"
    assert module.next_version("0.2.0", "major") == "1.0.0"
    assert module.next_version("0.2.0", "none") == "0.2.0"
    with pytest.raises(module.ReleaseError):
        module.parse_version("not-a-version")


def test_conventional_commit_mapping() -> None:
    module = _load()
    assert module.bump_for_message("feat(settings): add AI settings UI") == "minor"
    assert module.bump_for_message("fix: repair stale flag") == "patch"
    assert module.bump_for_message("perf: faster state load") == "patch"
    assert module.bump_for_message("feat(api)!: break response envelope") == "major"
    assert module.bump_for_message("feat: x\n\nBREAKING CHANGE: changed") == "major"
    assert module.bump_for_message("docs: update readme") == "none"
    assert module.bump_for_message("Phase 8: not conventional") == "none"
    assert module.bump_for_message("chore(release): v0.3.0 [skip ci]") == "none"


def test_determine_bump_takes_highest_and_forces_explicit() -> None:
    module = _load()
    messages = ["docs: readme", "fix: bug", "feat: new thing"]
    assert module.determine_bump(messages, requested="auto") == "minor"
    assert module.determine_bump(["fix: bug"], requested="auto") == "patch"
    assert module.determine_bump(["docs: only"], requested="auto") == "none"
    assert module.determine_bump(["docs: only"], requested="major") == "major"
    assert module.determine_bump(["feat: thing"], requested="none") == "none"


def test_update_version_file_preserves_comments_and_stamps_build(tmp_path: Path) -> None:
    module = _load()
    target = tmp_path / "version.yaml"
    target.write_text(
        'application: "0.2.0"          # semver\n'
        "api: \"v1\"\n"
        "build:\n"
        "  id: null                    # stamped at package time\n"
        "  timestamp_utc: null\n"
        "  commit: null                # git short sha\n"
        "pages:\n"
        "  url: null\n",
        encoding="utf-8",
    )
    module.update_version_file(
        target,
        version="0.3.0",
        build_id="20261215T180000Z-abc1234",
        timestamp_utc="2026-12-15T18:00:00Z",
        commit="abc1234",
    )
    text = target.read_text(encoding="utf-8")
    assert 'application: "0.3.0"' in text
    assert '  id: "20261215T180000Z-abc1234"' in text
    assert '  timestamp_utc: "2026-12-15T18:00:00Z"' in text
    assert '  commit: "abc1234"' in text
    assert "pages:\n  url: null" in text


def test_release_and_pages_workflows_exist() -> None:
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in release
    assert "contents: write" in release
    assert "semantic_release.py" in release
    assert "gh release create" in release
    assert "chore(release): ${TAG} [skip ci]" in release
    pages = (ROOT / ".github" / "workflows" / "github-pages.yml").read_text(encoding="utf-8")
    assert "actions/deploy-pages@v4" in pages
