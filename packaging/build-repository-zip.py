#!/usr/bin/env python3
"""Create a GitHub-ready ZIP of the repository and current release artifacts."""

from __future__ import annotations

import hashlib
import os
import stat
import sys
import zipfile
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    output = root / "dist" / ("tankopencode-github-repository-v%s.zip" % version)
    checksum = output.with_name(output.name + ".sha256")
    archive_root = "tankopencode-%s" % version
    output.parent.mkdir(parents=True, exist_ok=True)

    excluded_dirs = {".git", "__pycache__", ".venv", "venv", "node_modules"}
    excluded_suffixes = {".pyc", ".pyo", ".swp"}

    files = []
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(name for name in dirs if name not in excluded_dirs)
        for name in sorted(names):
            path = Path(current) / name
            relative = path.relative_to(root)
            if path.resolve() in (output.resolve(), checksum.resolve()):
                continue
            if name.endswith(".zip") or path.suffix in excluded_suffixes:
                continue
            files.append((path, relative))

    temporary = output.with_suffix(output.suffix + ".tmp")
    try:
        with zipfile.ZipFile(
            temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as archive:
            for path, relative in files:
                archive_name = (Path(archive_root) / relative).as_posix()
                info = zipfile.ZipInfo.from_file(path, archive_name)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (stat.S_IMODE(path.stat().st_mode) & 0xFFFF) << 16
                archive.writestr(info, path.read_bytes())
        temporary.replace(output)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass

    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    checksum.write_text("%s  %s\n" % (digest, output.name), encoding="ascii")
    print("Built: %s" % output)
    print("Checksum: %s" % checksum)
    print("Files: %d" % len(files))
    print("Size: %d bytes" % output.stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
