"""Read bounded release metadata in a separate interpreter. Never load uploaded binaries."""

from pathlib import Path
from hashlib import sha256
from io import BytesIO
from itertools import islice
import sys
import re
import json
import subprocess
import tempfile


def metadata(data, files, words):
    imports = set()
    exports = set()
    resources = []
    version = None
    debug = set()
    if data.startswith(b"MZ"):
        import pefile

        pe = pefile.PE(data=data, fast_load=True)
        pe.parse_data_directories(directories=[0, 1, 2, 6])
        for group in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
            imports.add(group.dll.decode("ascii", "replace")[:128])
            for sym in group.imports[:1024]:
                if sym.name:
                    imports.add(sym.name[:128].decode("ascii", "replace"))
        for sym in getattr(getattr(pe, "DIRECTORY_ENTRY_EXPORT", None), "symbols", [])[
            :4096
        ]:
            if sym.name:
                exports.add(sym.name[:128].decode("ascii", "replace"))
        for s in pe.sections:
            if s.Name.startswith(b".rsrc"):
                resources.append(sha256(s.get_data()).hexdigest())
        for entry in getattr(pe, "DIRECTORY_ENTRY_DEBUG", []):
            path = getattr(getattr(entry, "entry", None), "PdbFileName", None)
            if path:
                debug.add(
                    re.split(rb"[\\/]", path.rstrip(b"\0"))[-1][:128].decode(
                        "utf8", "replace"
                    )
                )
        for v in getattr(pe, "VS_FIXEDFILEINFO", []):
            version = ".".join(
                str(x)
                for a in (v.FileVersionMS, v.FileVersionLS)
                for x in (a >> 16, a & 65535)
            )
    else:
        from elftools.elf.elffile import ELFFile

        elf = ELFFile(BytesIO(data))
        for sec in islice(elf.iter_sections(), 512):
            if sec["sh_flags"] & 0x800:
                continue
            if sec.name == ".note.gnu.build-id":
                for note in sec.iter_notes():
                    version = str(note["n_desc"])[:128]
            if sec.name in (".dynsym", ".symtab"):
                for sym in islice(sec.iter_symbols(), 4096):
                    if sym["st_info"]["type"] == "STT_FILE":
                        debug.add(sym.name.split("/")[-1][:128])
                    if sym["st_info"]["bind"] == "STB_GLOBAL" and sym.name:
                        (imports if sym["st_shndx"] == "SHN_UNDEF" else exports).add(
                            sym.name[:128]
                        )
    strings = set()
    for pattern in (rb"[ -~]{8,256}", rb"(?:[ -~]\x00){8,256}"):
        for m in islice(re.finditer(pattern, data), 10000):
            s = m.group().replace(b"\0", b"")
            strings.add(sha256(s).digest())
            base = re.split(rb"[\\/]", s)[-1].decode("ascii")
            if base in files:
                debug.add(base)
    return dict(
        version=version,
        imports=len(imports),
        exports=len(exports),
        resources=resources,
        debug=sorted(debug)[:16],
        source_names=sorted(debug & files)[:24],
        source_symbols=sorted(exports & words)[:24],
    ), (imports, exports, strings, set(resources))


def compare(items):
    with tempfile.TemporaryDirectory() as folder:
        paths = []
        for i, (name, blob) in enumerate(items):
            file = Path(folder) / str(i)
            file.write_bytes(blob)
            paths.append([name, str(file)])
        try:
            out = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve())],
                input=json.dumps(paths).encode(),
                capture_output=True,
                timeout=12,
                check=True,
                cwd=folder,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return json.loads(out.stdout)
        except (subprocess.SubprocessError, ValueError, OSError):
            return {"error": "扩展元数据不可用，请检查文件和解析依赖。"}


if __name__ == "__main__":
    root = Path(__file__).resolve()
    sys.path[:0] = [
        str(root.parents[4] / ".local-tools" / "software-binary"),
        str(root.parents[1]),
    ]
    items = [(n, Path(p).read_bytes()) for n, p in json.load(sys.stdin)]
    files = set()
    words = set()
    digest = None
    if len(items) == 3:
        from software_worker import sources

        digest = sha256(items[2][1]).hexdigest()
        for path, blob in sources(*items[2]):
            files.add(Path(path).name)
            for m in re.finditer(rb"\b[A-Za-z_]\w{3,127}\b", blob):
                if len(words) >= 100000:
                    break
                words.add(m.group().decode())
    sides, sets = zip(*(metadata(data, files, words) for _, data in items[:2]))
    print(
        json.dumps(
            dict(sides=sides, source=digest, common=[len(a & b) for a, b in zip(*sets)])
        )
    )
