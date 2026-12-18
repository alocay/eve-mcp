"""Set the release version in every file that records it.

Usage: python scripts/bump_version.py {none,patch,minor,major}
Prints the resulting version. `none` keeps the current version (after checking every file agrees).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PARTS = ("none", "patch", "minor", "major")
SEMVER = r"\d+\.\d+\.\d+"

# (file, pattern): group 1 is the text before the version, group 2 the version.
LOCATIONS = (
    ("src/eve_mcp/__init__.py", rf'^(__version__ = ")({SEMVER})"'),
    ("server.json", rf'^(  "version": ")({SEMVER})"'),
    ("server.json", rf'^(      "version": ")({SEMVER})"'),
    ("mcpb/manifest.json", rf'^(  "version": ")({SEMVER})"'),
    ("mcpb/pyproject.toml", rf'^(version = ")({SEMVER})"'),
    ("mcpb/pyproject.toml", rf'^(dependencies = \["eve-online-mcp==)({SEMVER})"'),
)


def _found(root: Path) -> list[tuple[str, str | None]]:
    out = []
    for file, pattern in LOCATIONS:
        m = re.search(pattern, (root / file).read_text(encoding="utf-8"), re.MULTILINE)
        out.append((file, m[2] if m else None))
    return out


def current_version(root: Path) -> str:
    found = _found(root)
    versions = {v for _, v in found}
    if None in versions or len(versions) != 1:
        sys.exit("Version files disagree or a version is missing: "
                 + ", ".join(f"{f}={v}" for f, v in found))
    return versions.pop()


def set_version(root: Path, version: str) -> None:
    for file, pattern in LOCATIONS:
        path = root / file
        text = path.read_text(encoding="utf-8")
        new, n = re.subn(pattern, lambda m: m[1] + version + '"', text, count=1, flags=re.MULTILINE)
        if n != 1:
            sys.exit(f"No version found in {file}")
        path.write_bytes(new.encode("utf-8"))


def bump(root: Path, part: str) -> str:
    if part not in PARTS:
        sys.exit(f"Unknown bump {part!r}: use one of {', '.join(PARTS)}")
    major, minor, patch = map(int, current_version(root).split("."))
    if part == "major":
        major, minor, patch = major + 1, 0, 0
    elif part == "minor":
        minor, patch = minor + 1, 0
    elif part == "patch":
        patch += 1
    version = f"{major}.{minor}.{patch}"
    set_version(root, version)
    return version


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(bump(Path(__file__).resolve().parent.parent, sys.argv[1]))
