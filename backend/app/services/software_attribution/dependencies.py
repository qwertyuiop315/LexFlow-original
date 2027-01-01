"""Local npm / pnpm provenance. Parse data only. Never resolve a package over the network.

Each manifest gets one shortest dependency chain per reachable lock node. A
lock entry without a chain is inventory only. File paths are observations,
not a claim that installed bytes correspond to a registry release.
"""

import json
import posixpath
import re
from collections import defaultdict, deque
from urllib.parse import quote

import yaml
from yaml import events

MAX_DOCUMENT = 2 * 1024 * 1024
MAX_INPUT = 8 * 1024 * 1024
MAX_NODES = 100_000
MAX_ROWS = 1000
MAX_EDGES = 40_000
MAX_CHAIN = 24
NAME = re.compile(r"(?:@[a-zA-Z0-9._~-]+/)?[a-zA-Z0-9_~-][a-zA-Z0-9._~-]*")
VERSION = re.compile(r"\d+\.\d+\.\d+(?:-[\w.-]+)?(?:\+[\w.-]+)?", re.ASCII)
LOCKS = ("package-lock.json", "pnpm-lock.yaml")
GROUPS = ("dependencies", "optionalDependencies", "devDependencies")


class Mapping(dict):
    def __init__(self):
        super().__init__()
        self.lines = {}


def _mapping(value):
    return value if isinstance(value, Mapping) else Mapping()


def _text(value, limit=200):
    if isinstance(value, str) and value.isprintable() and len(value) <= limit:
        return value
    return ""


def _version(value):
    value = _text(value)
    return value if VERSION.fullmatch(value) else ""


def _name(value):
    value = _text(value, 214)
    return value if NAME.fullmatch(value) else ""


def _declaration(value):
    """Keep common npm ranges and tags. Do not echo arbitrary locations."""
    if not isinstance(value, str) or not value:
        return ""
    spec = value.strip()
    if spec.lower().startswith(
        ("file:", "link:", "portal:", "patch:", ".", "~/", "\\", "/")
    ) or re.match(r"^[A-Za-z]:", spec):
        return "本地定位（已隐藏）"
    if len(spec) <= 200 and re.fullmatch(
        r"(?:workspace:)?(?:[vV0-9xX*~^=<>| .+-]+(?:[a-zA-Z][a-zA-Z0-9.-]*)?|latest|next|beta|alpha|stable|canary)",
        spec,
    ):
        return spec
    if spec.startswith("npm:"):
        return "npm 别名（已隐藏）"
    return "外部或其他定位（已隐藏）"


def _purl(name, version):
    return "pkg:npm/" + quote(name, safe="/") + ("@" + version if version else "")


def _read(raw, is_json):
    # Parse the event stream, without invoking any constructors, resolvers or
    # alias expansion. A scalar such as YAML 1.1 "on" remains the string "on".
    text = raw.decode("utf-8-sig")
    if is_json:
        json.loads(text)  # Require actual JSON, not a YAML superset.
    stream = yaml.parse(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    budget = MAX_NODES

    def node(first, depth):
        nonlocal budget
        budget -= 1
        if (
            depth > 48
            or budget < 0
            or getattr(first, "anchor", None) is not None
            or getattr(first, "tag", None) is not None
        ):
            raise ValueError
        if isinstance(first, events.ScalarEvent):
            return first.value
        if isinstance(first, events.SequenceStartEvent):
            for child in stream:
                if isinstance(child, events.SequenceEndEvent):
                    return None
                node(child, depth + 1)
        if isinstance(first, events.MappingStartEvent):
            result = Mapping()
            for child in stream:
                if isinstance(child, events.MappingEndEvent):
                    return result
                key = node(child, depth + 1)
                if not isinstance(key, str) or len(key) > 4096 or key in result or key == "<<":
                    raise ValueError
                result.lines[key] = child.start_mark.line + 1
                result[key] = node(next(stream), depth + 1)
        raise ValueError

    next(stream)
    next(stream)
    value = node(next(stream), 0)
    if not isinstance(value, Mapping) or not isinstance(next(stream), events.DocumentEndEvent):
        raise ValueError
    if not isinstance(next(stream), events.StreamEndEvent):
        raise ValueError
    return value


def _edges(item, groups=GROUPS):
    for group in groups:
        deps = _mapping(item.get(group))
        for name, spec in deps.items():
            if _name(name):
                yield name, spec, deps.lines[name]


def _installations(files):
    """Index only immediate installed packages, not nested dependencies."""
    paths = defaultdict(list)
    for path in files:
        prefix, marker, rest = path.rpartition("node_modules/")
        if not marker or (prefix and not prefix.endswith("/")):
            continue
        parts = rest.split("/")
        count = 2 if rest.startswith("@") else 1
        name = "/".join(parts[:count])
        if len(parts) <= count or not _name(name):
            continue
        key = prefix + marker + name
        if len(paths[key]) < 5:
            paths[key].append(path)
        elif rest == name + "/package.json":
            paths[key][-1] = path
    return paths


def _token(name, version):
    return name + ("@" + version if version else "")


def _package_id(key):
    base = key.lstrip("/").split("(", 1)[0]
    name, _, version = base.rpartition("@")
    return _name(name), _version(version)


def _local(path):
    return (
        not path.startswith("/")
        and "\\" not in path
        and ".." not in path.split("/")
        and len(path) <= 500
        and path.isprintable()
    )


def _npm(data, manifests):
    nodes = {}
    roots = {}
    aliases = {}
    if data.get("lockfileVersion") == "1":
        # v1 embeds nested installs, and declares outgoing edges in requires.
        pending = [("", data)]
        while pending:
            parent, item = pending.pop()
            for name, info, line in _edges(item, ("dependencies",)):
                info = _mapping(info)
                target = posixpath.join(parent, "node_modules", name)
                if _local(target):
                    nodes[target] = (name, _version(info.get("version")), line, info)
                    pending.append((target, info))
        roots[""] = Mapping()
    elif data.get("lockfileVersion") in ("2", "3"):
        packages = _mapping(data.get("packages"))
        if "" in manifests:
            roots[""] = Mapping()
        for key, value in packages.items():
            if not _local(key):
                continue
            info = _mapping(value)
            if not key or "node_modules/" not in key:
                roots[key] = info
                continue
            name = _name(info.get("name")) or _name(key.rsplit("node_modules/", 1)[-1])
            if not name:
                continue
            if info.get("link") == "true":
                path = _text(info.get("resolved"), 500)
                if path and _local(path):
                    aliases[key] = path
                    info = _mapping(packages.get(path)) or manifests.get(path, Mapping())
            nodes[key] = (name, _version(info.get("version")), packages.lines[key], info)
    else:
        raise ValueError("不支持的 npm 锁版本")

    def find(parent, name, spec):
        prefix = aliases.get(parent, parent)
        while True:
            key = posixpath.join(prefix, "node_modules", name)
            if key in nodes:
                return key
            if not prefix:
                return ""
            prefix = posixpath.dirname(prefix)

    return nodes, roots, aliases, find


def _pnpm(data, manifests):
    if _text(data.get("lockfileVersion")).split(".")[0] not in ("6", "9"):
        raise ValueError("不支持的 pnpm 锁版本")
    nodes = {}
    aliases = {}
    snapshots = _mapping(data.get("snapshots"))
    variants = {k.lstrip("/").split("(", 1)[0] for k in snapshots}
    for section in ("packages", "snapshots"):
        values = _mapping(data.get(section))
        for key, value in values.items():
            if section == "packages" and key.lstrip("/") in variants:
                # A package can have several peer contexts. Only the snapshot
                # records describe installs; the metadata is not another node.
                continue
            name, version = _package_id(key)
            if name and version and _local(key.lstrip("/")):
                nodes[key.lstrip("/")] = (name, version, values.lines[key], _mapping(value))
    roots = {
        ("" if p == "." else p): _mapping(info)
        for p, info in _mapping(data.get("importers")).items()
        if _local(p)
    }
    if not roots:
        roots[""] = data

    def find(parent, name, spec):
        ref = _text(spec.get("version") if isinstance(spec, Mapping) else spec, 4096)
        if ref.startswith(("link:", "file:")):
            base = aliases.get(parent, parent)
            target = posixpath.normpath(posixpath.join(base, ref.split(":", 1)[1]))
            target = "" if target == "." else target
            if _local(target) and target in roots:
                key = "workspace:" + target
                aliases[key] = target
                nodes[key] = (
                    name,
                    _version(manifests.get(target, {}).get("version")),
                    0,
                    roots[target],
                )
                return key
        if not ref:
            return ""
        key = ref.lstrip("/")
        if key not in nodes:
            key = name + "@" + key
        return key if key in nodes else ""

    return nodes, roots, aliases, find


def analyze(files: dict[str, bytes]) -> dict:
    """Return bounded package evidence, preserving the single snapshot's path prefix."""
    rows, roots, issues = [], [], []
    partial = False

    def issue(message, incomplete=True):
        nonlocal partial
        partial |= incomplete
        if len(issues) < 40 and message not in issues:
            issues.append(message)

    paths = []
    for i, path in enumerate(files):
        if i >= 50_000:
            issue("文件数超过依赖分析上限")
            break
        if _local(path):
            paths.append(path)
    paths.sort()
    installed = _installations(paths)
    manifests = {}
    locks = {}
    remaining = MAX_INPUT
    documents = 0
    identities = {}
    # Reserve the shared parse budget for project declarations and locks first.
    for path in sorted(paths, key=lambda p: "node_modules" in p.split("/")):
        folder, file = posixpath.split(path)
        installed_doc = "node_modules" in folder.split("/")
        if file not in (*LOCKS, "package.json"):
            continue
        if installed_doc and (folder not in installed or file != "package.json"):
            continue
        documents += 1
        if documents > 256:
            issue("清单数量超过上限")
            break
        size = len(files[path])
        if size > MAX_DOCUMENT or size > remaining:
            issue(f"{path} 超过清单读取预算")
            continue
        remaining -= size
        try:
            doc = _read(files[path], file.endswith(".json"))
        except (ValueError, RecursionError, StopIteration, yaml.YAMLError):
            issue(f"{path} 无法解析或结构超限")
            continue
        if installed_doc:
            identities[folder] = {
                "installed_manifest": path,
                "installed_name": _name(doc.get("name")),
                "installed_version": _version(doc.get("version")),
                "installed_name_line": doc.lines.get("name", 0),
                "installed_version_line": doc.lines.get("version", 0),
            }
        elif file in LOCKS:
            locks[path] = doc
        else:
            manifests[folder] = doc
            roots.append(
                {
                    "path": path,
                    "name": _name(doc.get("name")),
                    "version": _version(doc.get("version")),
                    "license": _text(doc.get("license")),
                    "line": doc.lines.get("name", 1),
                    "license_line": doc.lines.get("license", 0),
                }
            )

    seen_installs = set()
    conflicts = []

    def observe(row):
        install = row["install_path"]
        if row["files"]:
            seen_installs.add(install)
        identity = identities.get(install, {}) if row["files"] else {}
        found = identity.get("installed_name", "")
        version = identity.get("installed_version", "")
        conflict = bool(
            row["locked"]
            and ((found and found != row["name"]) or (version and version != row["version"]))
        )
        row.update(
            {
                "installed_name": "",
                "installed_version": "",
                "installed_manifest": "",
                "installed_name_line": 0,
                "installed_version_line": 0,
                **identity,
                "install_conflict": conflict,
            }
        )
        if conflict and len(conflicts) < 40:
            detail = (
                f"{install} 安装清单与锁定记录不一致：安装为 {found or '名称未知'}@{version or '版本未知'}，"
                f"锁定为 {row['name']}@{row['version']}。请核对原文件。"
            )
            if detail not in conflicts:
                conflicts.append(detail)
        rows.append(row)

    covered = set()
    remaining_edges = MAX_EDGES
    by_name = defaultdict(set)

    def collect(folder, lockfile, nodes, projects, aliases, find, local):
        nonlocal remaining_edges
        pnpm = lockfile.endswith("pnpm-lock.yaml")
        reached = set()

        def emit(name, declared, manifest, line, key, chain, direct, dep_line=0, parent=""):
            if len(rows) >= MAX_ROWS:
                raise OverflowError
            actual, version, lock_line, _ = nodes.get(key, (name, "", 0, None))
            lock_line = lock_line or dep_line
            install = posixpath.join(folder, key or posixpath.join(parent, "node_modules", name))
            if pnpm and key:
                virtual = key.replace("/", "+").replace("(", "_").replace(")", "")
                store = posixpath.join(
                    folder, "node_modules/.pnpm", virtual, "node_modules", actual
                )
                # A flat symlink identifies only direct deps. Transitive entries
                # need the version-specific store.
                candidates = [store]
                if direct:
                    candidates.append(posixpath.join(folder, parent, "node_modules", name))
                install = next((p for p in candidates if p in installed), candidates[0])
            samples = installed.get(install, []) if key or direct else []
            workspace = ""
            if key in aliases:
                install = posixpath.join(folder, aliases[key])
                workspace = posixpath.join(install, "package.json")
                samples = [workspace] if workspace in files else []
            if version:
                by_name[actual].add(version)
            row = {
                "name": actual,
                "version": version,
                "declared": declared,
                "direct": direct,
                "locked": bool(key and version),
                "chain": chain,
                "lockfile": lockfile,
                "manifest": manifest,
                "line": lock_line or line or 1,
                "line_path": lockfile if lock_line else manifest,
                "lock_line": lock_line,
                "declaration_line": line,
                "files": samples,
                "install_path": install,
                "workspace": workspace,
                "source": "workspace" if key in aliases else "lock" if key else "manifest",
                "purl": _purl(actual, version),
            }
            if actual != name:
                row["alias"] = name
            observe(row)
            if not row["locked"]:
                issue(f"{name} 缺少可核对的锁定版本", False)

        for root, importer in projects.items():
            if root in local:
                covered.add(posixpath.join(folder, root).rstrip("/"))
            manifest = posixpath.join(folder, root, "package.json") if root in local else ""
            if not manifest and not importer:
                continue
            todo = deque([(root, importer, [])])
            seen = set()
            while todo:
                parent, item, chain = todo.popleft()
                direct = not chain
                if len(chain) >= MAX_CHAIN:
                    issue("依赖链达到深度上限")
                    continue
                groups = GROUPS if direct else ("dependencies", "optionalDependencies")
                if (
                    lockfile.endswith("package-lock.json")
                    and locks[lockfile].get("lockfileVersion") == "1"
                ):
                    groups = ("requires",)
                edges = {name: (spec, line) for name, spec, line in _edges(item, groups)}
                declarations = (
                    {name: (_declaration(spec), line) for name, spec, line in _edges(local[root])}
                    if direct and root in local
                    else {}
                )
                for name in dict.fromkeys([*declarations, *edges]):
                    remaining_edges -= 1
                    if remaining_edges < 0:
                        raise OverflowError
                    spec, dep_line = edges.get(name, ("", 0))
                    default = spec.get("specifier") if isinstance(spec, Mapping) else spec
                    declared, line = declarations.get(
                        name, (_declaration(default) if direct else "", 0)
                    )
                    key = find(parent, name, spec)
                    if key and key in seen:
                        continue
                    actual, version, _, info = nodes.get(key, (name, "", 0, None))
                    path = [*chain, _token(actual, version)]
                    emit(name, declared, manifest, line, key, path, direct, dep_line, root)
                    if key:
                        seen.add(key)
                        reached.add(key)
                        todo.append((key, info, path))
        for key, (name, _, _, _) in nodes.items():
            if key not in reached:
                emit(name, "", "", 0, key, [], False)

    try:
        for lockfile, data in locks.items():
            folder = posixpath.dirname(lockfile)
            prefix = folder + "/" if folder else ""
            local = {
                p.removeprefix(prefix): d for p, d in manifests.items() if p.startswith(prefix)
            }
            if folder in manifests:
                local[""] = manifests[folder]
            try:
                parsed = (_npm if lockfile.endswith(".json") else _pnpm)(data, local)
            except ValueError as exc:
                issue(f"{lockfile} {exc}")
                continue
            collect(folder, lockfile, *parsed, local)
        for folder, manifest in manifests.items():
            if folder not in covered:
                collect(folder, "", {}, {"": Mapping()}, {}, lambda *_: "", {"": manifest})
        for install, samples in installed.items():
            if install in seen_installs:
                continue
            if len(rows) >= MAX_ROWS:
                raise OverflowError
            identity = identities.get(install, {})
            manifest = identity.get("installed_manifest", "")
            name = identity.get("installed_name") or install.rsplit("node_modules/", 1)[-1]
            version = identity.get("installed_version", "")
            # Observation only. No lock, declaration, reachability or version
            # guarantee may be inferred from the mere presence of a directory.
            observe(
                {
                    "name": name,
                    "version": version,
                    "declared": "",
                    "direct": False,
                    "locked": False,
                    "chain": [],
                    "lockfile": "",
                    "manifest": manifest,
                    "line_path": manifest or samples[0],
                    "line": identity.get("installed_name_line")
                    or identity.get("installed_version_line")
                    or 1,
                    "lock_line": 0,
                    "declaration_line": 0,
                    "files": samples,
                    "install_path": install,
                    "workspace": "",
                    "source": "installed",
                    "purl": _purl(name, version),
                }
            )
            issue(f"{install} 只有安装文件，未关联锁定记录", False)
    except OverflowError:
        issue("依赖结果达到数量或遍历预算上限")
    for name, versions in by_name.items():
        if len(versions) > 1:
            issue(f"{name} 存在多个锁定版本：" + "、".join(sorted(versions)[:6]), False)
    return {
        "packages": rows,
        "roots": roots,
        "issues": (conflicts + issues)[:40],
        "partial": partial,
    }
