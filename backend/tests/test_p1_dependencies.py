"""Read-only provenance fixtures. Neither installed code nor package scripts run."""

import json

import pytest

from app.services.software_attribution import dependencies as deps


def blob(item):
    return json.dumps(item, indent=2).encode()


def test_npm_v1_hoisting_cycles_and_nested_versions():
    root = blob(
        {
            "name": "demo",
            "version": "0.2.0",
            "license": "MIT",
            "dependencies": {"core": "^1", "other": "*"},
        }
    )
    lock = blob(
        {
            "lockfileVersion": 1,
            "dependencies": {
                "core": {
                    "version": "1.0.0",
                    "requires": {"tiny": "1"},
                    "dependencies": {"tiny": {"version": "1.0.2", "requires": {"core": "1"}}},
                },
                "other": {"version": "0.1.0", "requires": {"tiny": "2"}},
                "tiny": {"version": "2.0.0"},
            },
        }
    )
    result = deps.analyze(
        {
            "demo-rev/package.json": root,
            "demo-rev/package-lock.json": lock,
            "demo-rev/node_modules/core/node_modules/tiny/entry.js": b"example",
            "demo-rev/node_modules/core/node_modules/tiny/package.json": b"{}",
            "demo-rev/node_modules/tiny/a.js": b"example",
        }
    )
    assert not result["partial"]
    assert len(result["roots"]) == 1
    assert result["roots"][0]["name"] == "demo"
    assert result["roots"][0]["license"] == "MIT"
    assert len(result["packages"]) == 4
    core, other, first, second = result["packages"]
    assert core["direct"] and core["declared"] == "^1"
    assert b'"core"' in root.splitlines()[core["declaration_line"] - 1]
    assert first["chain"] == ["core@1.0.0", "tiny@1.0.2"]
    assert second["chain"] == ["other@0.1.0", "tiny@2.0.0"]
    assert first["line"] != second["line"]
    assert all(b'"tiny"' in lock.splitlines()[r["line"] - 1] for r in [first, second])
    assert first["files"] == [
        "demo-rev/node_modules/core/node_modules/tiny/entry.js",
        "demo-rev/node_modules/core/node_modules/tiny/package.json",
    ]
    assert second["files"] == ["demo-rev/node_modules/tiny/a.js"]
    assert not first["direct"] and first["locked"]
    assert not core["files"]
    assert any("tiny" in message for message in result["issues"])


@pytest.mark.parametrize("version", [2, 3])
def test_npm_workspaces_and_unresolved_entries(version):
    files = {
        "package.json": blob(
            {
                "name": "root",
                "workspaces": ["apps/*"],
                "dependencies": {"@acme/one": "*", "lost": "^2"},
            }
        ),
        "apps/one/package.json": blob(
            {"name": "@acme/one", "version": "1.1.1", "dependencies": {"b": "^1"}}
        ),
        "package-lock.json": blob(
            {
                "lockfileVersion": version,
                "packages": {
                    "": {"dependencies": {"@acme/one": "*"}},
                    "node_modules/@acme/one": {"resolved": "apps/one", "link": True},
                    "apps/one": {
                        "name": "@acme/one",
                        "version": "1.1.1",
                        "dependencies": {"b": "^1"},
                    },
                    "node_modules/b": {"version": "1.0.0"},
                    "node_modules/unrelated": {"version": "1.0.0"},
                },
            }
        ),
    }
    result = deps.analyze(files)
    assert len(result["roots"]) == 2
    workspace, missing, indirect, direct, orphan = result["packages"]
    assert workspace["workspace"] == "apps/one/package.json"
    assert workspace["purl"] == "pkg:npm/%40acme/one@1.1.1"
    assert missing["line_path"] == "package.json" and not missing["locked"]
    assert indirect["chain"] == ["@acme/one@1.1.1", "b@1.0.0"]
    assert direct["manifest"] == "apps/one/package.json" and direct["direct"]
    assert not orphan["chain"] and orphan["locked"]


def test_pnpm_v6_unquoted_names_and_virtual_install():
    lock = b"""lockfileVersion: '6.0'
dependencies:
  on:
    specifier: ^1
    version: 1.1.0
packages:
  /on@1.1.0:
    dependencies:
      '@acme/yes': 2.0.7
  /@acme/yes@2.0.7: {}
"""
    path = "base/node_modules/.pnpm/@acme+yes@2.0.7/node_modules/@acme/yes/index.js"
    result = deps.analyze({"base/pnpm-lock.yaml": lock, path: b"sample"})
    assert not result["partial"]
    first, second = result["packages"]
    assert first["name"] == "on" and first["declared"] == "^1"
    assert first["line"] == 7
    assert second["line"] == 10 and second["files"] == [path]
    assert second["chain"] == ["on@1.1.0", "@acme/yes@2.0.7"]


def test_pnpm_v9_workspace_and_peers():
    lock = b"""lockfileVersion: 9.0
importers:
  .:
    dependencies:
      feature:
        specifier: workspace:*
        version: link:apps/feature
  apps/feature:
    dependencies:
      widget:
        specifier: ^2.1.0
        version: 2.1.4(peer@3.2.0)
packages:
  widget@2.1.4: {}
  common@3.3.9: {}
snapshots:
  widget@2.1.4(peer@3.2.0):
    dependencies:
      common: 3.3.9
  common@3.3.9: {}
"""
    files = {
        "prefix/pnpm-lock.yaml": lock,
        "prefix/apps/feature/package.json": blob({"name": "feature", "version": "4.3.0"}),
        "prefix/package.json": blob({"name": "parent", "version": "0.1.1"}),
    }
    result = deps.analyze(files)
    assert not result["partial"]
    rows = result["packages"]
    assert rows[0]["workspace"] == "prefix/apps/feature/package.json"
    assert rows[0]["line"] == 5
    assert rows[2]["chain"] == ["feature@4.3.0", "widget@2.1.4", "common@3.3.9"]
    assert rows[3]["direct"] and rows[3]["manifest"] == "prefix/apps/feature/package.json"
    assert rows[3]["version"] == "2.1.4"
    assert rows[4]["line"] == 20
    assert len(rows) == 5


def test_unlocked_observed_files_and_no_cross_project_binding():
    result = deps.analyze(
        {
            "a/package.json": blob({"dependencies": {"widget": "latest"}}),
            "a/node_modules/widget/index.js": b"local",
            "b/package-lock.json": blob(
                {"lockfileVersion": 3, "packages": {"node_modules/widget": {"version": "3.4.5"}}}
            ),
        }
    )
    row = next(r for r in result["packages"] if r["manifest"] == "a/package.json")
    assert row["declared"] == "latest" and not row["version"] and not row["locked"]
    assert row["files"] == ["a/node_modules/widget/index.js"]
    assert row["line_path"] == "a/package.json" and row["line"] == 3
    assert result["issues"]


@pytest.mark.parametrize(
    "file,raw",
    [
        ("pnpm-lock.yaml", b"lockfileVersion: 9\nx: &x [ok]\ny: *x"),
        ("pnpm-lock.yaml", b"lockfileVersion: 9\nx: !test a"),
        ("pnpm-lock.yaml", b"lockfileVersion: 9\nx: 1\nx: 2"),
        ("pnpm-lock.yaml", b"lockfileVersion: 9\n---\nx: 1"),
        ("pnpm-lock.yaml", b"lockfileVersion: 9\nx: " + b"[" * 70 + b"]" * 70),
        ("pnpm-lock.yaml", b"lockfileVersion: 99"),
        ("package.json", b"not JSON"),
        pytest.param("package.json", b" " * (deps.MAX_DOCUMENT + 1), id="oversized"),
        ("package-lock.json", b'{"lockfileVersion":4}'),
    ],
)
def test_invalid_or_over_budget(file, raw):
    result = deps.analyze({file: raw})
    assert result["partial"] and result["issues"] and result["packages"] == []


def test_output_limit(monkeypatch):
    monkeypatch.setattr(deps, "MAX_ROWS", 2)
    result = deps.analyze({"package.json": blob({"dependencies": {"a": "*", "b": "*", "c": "*"}})})
    assert result["partial"] and len(result["packages"]) == 2


@pytest.mark.parametrize(
    "name,version,conflict",
    [
        ("kit", "1.2.3", False),
        ("kit", "1.2.4", True),
        ("replacement", "1.2.3", True),
        ("replacement", "4.0.0", True),
    ],
)
def test_observed_identity_never_overwrites_the_lock(name, version, conflict):
    prefix = "release-abc/"
    install = prefix + "node_modules/kit/package.json"
    installed = blob({"name": name, "version": version})
    result = deps.analyze(
        {
            prefix + "package.json": blob({"name": "root", "dependencies": {"kit": "^1"}}),
            prefix + "package-lock.json": blob(
                {"lockfileVersion": 3, "packages": {"node_modules/kit": {"version": "1.2.3"}}}
            ),
            install: installed,
        }
    )
    assert not result["partial"] and len(result["roots"]) == 1
    (row,) = result["packages"]
    assert row["install_conflict"] is conflict
    assert (row["installed_name"], row["installed_version"]) == (name, version)
    assert row["installed_manifest"] == install
    assert row["installed_name_line"] == 2 and row["installed_version_line"] == 3
    assert row["name"] == "kit" and row["version"] == "1.2.3" and row["locked"]
    assert any("不一致" in entry and "kit" in entry for entry in result["issues"]) is conflict


def test_no_lock_no_root_observed_packages_and_directory_fallback():
    result = deps.analyze(
        {
            "snapshot/node_modules/@scope/kit/package.json": blob(
                {"name": "@scope/kit", "version": "4.5.6"}
            ),
            "snapshot/node_modules/@scope/kit/src/a.js": b"hello",
            "snapshot/node_modules/@scope/kit/node_modules/tiny/entry.js": b"hi",
        }
    )
    assert not result["roots"] and len(result["packages"]) == 2
    entries = {r["name"]: r for r in result["packages"]}
    assert entries["@scope/kit"]["installed_version"] == "4.5.6"
    assert entries["@scope/kit"]["version"] == "4.5.6"
    assert entries["@scope/kit"]["line"] == 2
    assert entries["tiny"]["installed_name"] == entries["tiny"]["installed_version"] == ""
    for row in entries.values():
        assert row["source"] == "installed" and not row["locked"]
        assert not row["install_conflict"] and not row["direct"]
        assert not row["chain"] and not row["lockfile"]


def test_installed_identity_comes_from_the_same_path_only():
    result = deps.analyze(
        {
            "a/package-lock.json": blob(
                {"lockfileVersion": 1, "dependencies": {"demo": {"version": "2.0.0"}}}
            ),
            "b/node_modules/demo/package.json": blob({"name": "demo", "version": "3.0.0"}),
        }
    )
    locked, actual = result["packages"]
    assert locked["locked"] and locked["installed_name"] == locked["installed_version"] == ""
    assert not actual["locked"] and actual["installed_version"] == "3.0.0"
    assert not any(row["install_conflict"] for row in result["packages"])


def test_redact_npm_and_pnpm_declared_locations():
    secrets = {
        "a": "git+https://example:privatekey@example.invalid/module",
        "b": "file:../secretlocation/a",
        "c": "git@privatedomain:source/dep.git",
        "d": "C:\\privatepath\\dir",
        "e": "https://privateurl.invalid/a.tgz",
        "f": "privateuser/privaterepo",
    }
    result = deps.analyze(
        {
            "api/package.json": blob({"dependencies": {**secrets, "good": ">=1.0.0 <3"}}),
            "lib/pnpm-lock.yaml": b"""lockfileVersion: 9.0
importers:
  .:
    dependencies:
      hook:
        specifier: https://hiddenregistry.example/api
        version: 2.4.0
snapshots:
  hook@2.4.0: {}
""",
            "cli/package-lock.json": blob(
                {
                    "lockfileVersion": 3,
                    "packages": {"": {"dependencies": {"util": "link:/hiddenpath/other"}}},
                }
            ),
        }
    )
    serialized = json.dumps(result)
    assert all(word not in serialized for word in ("private", "hidden", "secretlocation"))
    for row in result["packages"]:
        assert (
            row["declared"] == ">=1.0.0 <3" if row["name"] == "good" else "隐藏" in row["declared"]
        )
