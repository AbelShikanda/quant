"""Phase 10 tests: sanitized static Pages build and workflow evidence."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "build_public_site.py"
VERIFIER = ROOT / "tools" / "verify_public_site.py"


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_public_site", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _load_verifier():
    spec = importlib.util.spec_from_file_location("verify_public_site", VERIFIER)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_build_outputs_sanitized_static_preview_without_live_data(tmp_path: Path) -> None:
    builder = _load_builder()
    out = tmp_path / "pages"
    result = builder.build(out)
    assert (out / "index.html").exists()
    assert (out / "preview" / "index.html").exists()
    assert (out / "walkthrough" / "index.html").exists()
    assert (out / "404.html").exists()
    assert (out / ".nojekyll").exists()
    assert (out / "build.json").exists()
    assert (out / "version.json").exists()
    assert (out / "assets" / "icon-192.png").exists()
    assert result["pages_url"] is None  # never invented before verification
    metadata = json.loads((out / "build.json").read_text(encoding="utf-8"))
    version_metadata = json.loads((out / "version.json").read_text(encoding="utf-8"))
    assert metadata["static_preview"] is True
    assert metadata["preview"] is True
    assert version_metadata["preview"] is True
    assert metadata["live_data"] is False
    assert metadata["pages_url"] is None
    assert metadata["application"]
    index = (out / "index.html").read_text(encoding="utf-8")
    preview = (out / "preview" / "index.html").read_text(encoding="utf-8")
    walkthrough = (out / "walkthrough" / "index.html").read_text(encoding="utf-8")
    shots = sorted((out / "assets" / "screenshots").glob("*.jpg"))
    assert len(shots) == 13
    assert "Open the client walkthrough with screenshots" in index
    assert "PUBLIC PREVIEW" in walkthrough
    assert "STATIC PREVIEW" in walkthrough.upper()
    for theme in builder.THEMES:
        theme_page = (out / "themes" / theme["id"] / "index.html").read_text(encoding="utf-8")
        assert f'data-theme="{theme["id"]}"' in theme_page
        assert "STATIC PREVIEW" in theme_page.upper()
        assert "<script" not in theme_page.lower()
    assert "Home / Overview" in walkthrough
    assert "AI configuration &amp; operations" in walkthrough
    assert "../assets/screenshots/01-home-overview.jpg" in walkthrough
    assert "sanitized synthetic demo fixture" in walkthrough.lower()
    for page in (index, preview, walkthrough):
        assert "<script" not in page.lower()
        assert "no live data" in page.lower() or "no live account data" in page.lower()
        assert "DEMO ONLY" in page
        assert "AI" in page
        for marker in builder.FORBIDDEN_MARKERS:
            assert marker not in page
    assert "STATIC PREVIEW" in index.upper()
    assert "PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION" in index
    assert "PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION" in preview
    assert "demo only" in index.lower()
    assert "not investment advice" in index.lower()
    assert "ILLUSTRATIVE ONLY" in preview
    assert "../" in preview
    # No execution controls or API fetches are shipped.
    for token in ("/api/", "EventSource", "fetch(", "startAgentBtn", "acceptBtn", "Send Order"):
        assert token not in index
        assert token not in preview
        assert token not in walkthrough


def test_repeated_builds_are_byte_identical_with_fixed_source_date_epoch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    builder = _load_builder()
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1765764000")
    first = tmp_path / "first"
    second = tmp_path / "second"
    builder.build(first)
    builder.build(second)
    first_files = {
        str(path.relative_to(first)): path.read_bytes()
        for path in sorted(first.rglob("*"))
        if path.is_file()
    }
    second_files = {
        str(path.relative_to(second)): path.read_bytes()
        for path in sorted(second.rglob("*"))
        if path.is_file()
    }
    assert first_files.keys() == second_files.keys()
    assert first_files == second_files


def test_stdlib_version_registry_parser_matches_registry() -> None:
    import re

    builder = _load_builder()
    parsed = builder.parse_version_registry_stdlib()
    text = (ROOT / "config" / "version.yaml").read_text(encoding="utf-8")
    expected = re.search(r'^application:\s*"([^"]+)"', text, re.M)
    assert expected is not None
    assert parsed["application"] == expected.group(1)
    assert parsed["api"] == "v1"
    assert parsed["scope"] == "gold.v1"
    assert isinstance(parsed["build"], dict)
    assert parsed["build"]["stamped"] is True


def test_sanitizer_refuses_forbidden_paths_and_secret_markers() -> None:
    builder = _load_builder()
    with pytest.raises(builder.BuildError):
        builder.assert_sanitized("path C:\\Users\\PRINT SHOP\\file", where="unit")
    with pytest.raises(builder.BuildError):
        builder.assert_sanitized("secret sk-live-abc", where="unit")
    with pytest.raises(builder.BuildError):
        builder.assert_sanitized("account_login=12345678", where="unit")
    builder.assert_sanitized("RISK EXITS ARE VETO-IMMUNE", where="unit")


def test_build_refuses_repository_root_and_git(tmp_path: Path) -> None:
    builder = _load_builder()
    with pytest.raises(builder.BuildError):
        builder.build(ROOT)
    with pytest.raises(builder.BuildError):
        builder.build(ROOT / ".git" / "pages")


def test_verifier_blocks_seeded_leaks(tmp_path: Path) -> None:
    builder = _load_builder()
    verifier = _load_verifier()
    out = tmp_path / "pages"
    builder.build(out)
    assert verifier.verify_tree(out)
    (out / ".env").write_text("FAKE=1\n", encoding="utf-8")
    with pytest.raises(verifier.VerifyError, match="forbidden file name"):
        verifier.verify_tree(out)
    (out / ".env").unlink()
    index = out / "index.html"
    original = index.read_text(encoding="utf-8")
    index.write_text(original + "\nC:\\Users\\someone\\secret\n", encoding="utf-8")
    with pytest.raises(verifier.VerifyError, match="forbidden marker"):
        verifier.verify_tree(out)
    index.write_text(original, encoding="utf-8")
    (out / "index.html").write_text(original.replace("</body>", "<script>fetch('/api/state')</script></body>"), encoding="utf-8")
    with pytest.raises(verifier.VerifyError, match="forbidden marker"):
        verifier.verify_tree(out)


def test_pages_workflow_uses_artifact_and_deploy_pages(tmp_path: Path) -> None:
    workflow = (ROOT / ".github" / "workflows" / "github-pages.yml").read_text(encoding="utf-8")
    assert "python tools/build_public_site.py --out dist/pages" in workflow
    assert "python tools/verify_public_site.py dist/pages" in workflow
    assert "actions/upload-pages-artifact@v3" in workflow
    assert "actions/deploy-pages@v4" in workflow
    assert "pages: write" in workflow
    assert "id-token: write" in workflow
    assert "workflow_dispatch:" in workflow
    assert "github-pages" in workflow


def test_pages_url_is_only_claimed_when_registry_has_it() -> None:
    builder = _load_builder()
    meta = builder._version_metadata()
    pages = meta.get("pages") or {}
    assert isinstance(pages, dict)
    assert pages.get("url") is None or isinstance(pages.get("url"), str)
