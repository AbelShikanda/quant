"""Mechanical guards for the frozen execution surface and AI isolation.

These tests are the enforcement of AGENTS.md and docs/architecture/risk_boundary_map.md:
- frozen execution/risk files may never change;
- new optional components may never import execution modules;
- execution modules may never import AI/intelligence layers.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FROZEN_SHA256 = {
    "goldbot/agent.py": "3b62c3006a73e88f03e78cb6b252f1aad96a2b8d85d8686ad608d0ac3c93d6d7",
    "goldbot/demo.py": "2c1cc83a313b3c157d1d3685f3dbe44732171081632785abdeb75d264efe5b13",
    "goldbot/exits.py": "df87f09b5374034a3ea8aef2a9a3acfb90a8e75d348391ed65a1668d6a8b3acf",
    "goldbot/killswitch.py": "918687657601865ee81de78caec86f5292be9758b5e256833406908d11337b7a",
    "goldbot/strategy.py": "9d4e3d925d676b4395fc95fbf0d6faa5c19f804d788afbb692a49da88c53eb4a",
    "goldbot/fusion.py": "7c2da0c11ed086a2d066dcfabe9fac220eeb96054f97ca1cab225369536698f9",
    "goldbot/overseer.py": "8f09837dd5c37d8d2ecaa2f6bcf04c10d887324558b639439c797b85d3c8993b",
    "goldbot/risk_corr.py": "29fd8da3603dcf7260b8fbeac7c9e1ba8f3478e678df9735221090a7e287b704",
    "goldbot/ledger.py": "20f50dba4f88a8ad96400804cbcecf01bf61f8b27349656090ece7d699661a96",
    "goldbot/data.py": "7dc68089f09c85786038ef726a8be153d5fa7de6cf76a4a32d86ecff98c3759b",
    "goldbot/contracts.py": "55ea56828f9fcfe85525f530f5538963c727a5cf4b90371f499f2aee405dccd9",
    "goldbot/reconcile.py": "616ebdbaecf0b5ff2b438e358147ce73e8a8c81aaf6ed74b8b0178f80c8191a2",
    "goldbot/manifest.py": "3aed390a946186bc2f6a85f57e1917ee1d2e2b6b8a47f970f524773abcbb244c",
    "config/scope.gold.v1.yaml": "dbc34312d83a0755aa0e1f67e1ba72631d07c4723bca6be84db862163922e540",
    "config/profiles/standard_1k.yaml": "6d3bc4c0bdb2054d53d399dca483ef06306ef2bb6e3a9575aefbf9d57c59eeaf",
    "config/profiles/micro_50.yaml": "976ee69910a588631a060b5033aefeb63d2b4a815c8f54ffdd6ea29382a399a3",
    "config/profiles/micro_100.yaml": "dfe607627ad4845600222628212ade7c2c04cb45bbcc2ca2360778beae916391",
}

EXECUTION_MODULES = {
    "agent",
    "demo",
    "exits",
    "killswitch",
    "strategy",
    "fusion",
    "overseer",
    "risk_corr",
    "ledger",
    "data",
    "reconcile",
    "manifest",
}

AI_LAYER_PREFIXES = (
    "goldbot.intelligence",
    "goldbot.prediction",
    "goldbot.research",
    "goldbot.policies",
    "goldbot.policy",
    "goldbot.gateway",
    "goldbot.snapshot",
    "goldbot.ai",
)


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_frozen_execution_files_unchanged() -> None:
    mismatches = []
    for rel, expected in FROZEN_SHA256.items():
        actual = _sha256(ROOT / rel)
        if actual != expected:
            mismatches.append(f"{rel}: {actual} != {expected}")
    assert not mismatches, "FROZEN FILE CHANGED — forbidden by AGENTS.md: " + "; ".join(mismatches)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                module = "." * node.level + module
            names.add(module)
            for alias in node.names:
                if module:
                    names.add(f"{module}.{alias.name}")
    return names


def test_foundation_modules_do_not_import_execution_modules() -> None:
    candidates = [
        "goldbot/version.py",
        "goldbot/services.py",
        "goldbot/migrations.py",
        "goldbot/api_v1.py",
        "goldbot/snapshot.py",
        "goldbot/governance.py",
    ]
    candidates += sorted(
        str(path.relative_to(ROOT)).replace("\\", "/")
        for package in ("intelligence", "prediction", "policies", "research")
        for path in (ROOT / "goldbot" / package).glob("*.py")
    )
    for rel in candidates:
        imported = _imports(ROOT / rel)
        for name in imported:
            normalized = name.lstrip(".")
            if normalized.startswith("goldbot."):
                normalized = normalized[len("goldbot."):]
            top = normalized.split(".")[0]
            assert top not in EXECUTION_MODULES, f"{rel} must not import execution module {name}"


def test_execution_modules_never_import_ai_layers() -> None:
    for rel in (
        "goldbot/agent.py",
        "goldbot/demo.py",
        "goldbot/exits.py",
        "goldbot/killswitch.py",
        "goldbot/strategy.py",
        "goldbot/fusion.py",
        "goldbot/overseer.py",
        "goldbot/risk_corr.py",
        "goldbot/ledger.py",
        "goldbot/data.py",
    ):
        imported = _imports(ROOT / rel)
        for name in imported:
            for prefix in AI_LAYER_PREFIXES:
                assert not name.startswith(prefix), f"{rel} imports AI layer {name}"
            # relative imports inside goldbot package: "..intelligence" / ".intelligence"
            stripped = name.lstrip(".")
            top = stripped.split(".")[0]
            assert top not in {"intelligence", "prediction", "research", "policies", "policy", "gateway", "snapshot", "ai"}, (
                f"{rel} imports optional/AI layer {name}"
            )


def test_frozen_module_set_matches_risk_boundary_doc() -> None:
    doc = (ROOT / "docs" / "architecture" / "risk_boundary_map.md").read_text(encoding="utf-8")
    for rel in FROZEN_SHA256:
        assert f"`{rel}`" in doc, f"{rel} missing from risk_boundary_map.md"
