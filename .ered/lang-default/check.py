#!/usr/bin/env python3
"""Blood-default language check for Ered repositories.

Standard: Blood (https://github.com/anomalyco/blood) is the default language
for NEW builds. Existing products are exempt (see exempt.txt). A genuine
blocker is allowed only when it is recorded in the repo's
LANGUAGE_EXCEPTIONS.md with a reason.

A repository passes when any of these holds:
  1. It is listed in exempt.txt (repos that existed when the standard landed).
  2. It has workspace.blood with a pinned toolchain (toolchain: "X.Y.Z") and
     its primary source language is Blood.
  3. LANGUAGE_EXCEPTIONS.md exists and records a non-empty reason for every
     non-Blood component.

Otherwise it fails (exit 1) with a message that says what is missing.

"Primary source" is decided by line count over source files. Data, config,
docs, workflows, lockfiles, vendored and dependency directories do not count.
Blood manifest files (workspace.blood, package.blood) do not count as source.
A "non-Blood component" is the top-level directory holding non-Blood source
files, or "." for non-Blood source files at the repository root.

Usage:
  python3 tools/lang-default/check.py [REPO_DIR] [--repo OWNER/NAME] [--json]
  python3 tools/lang-default/check.py --list-components [REPO_DIR]

--repo defaults to $GITHUB_REPOSITORY, which GitHub Actions sets.
Exit codes: 0 pass, 1 fail, 2 usage or unreadable input.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_EXEMPT = HERE / "exempt.txt"
EXCEPTIONS_FILE = "LANGUAGE_EXCEPTIONS.md"
WORKSPACE_FILE = "workspace.blood"
BT = chr(96)

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "vendor", "third_party", "third-party",
    ".venv", "venv", "__pycache__", ".blood", ".cache", ".next", ".turbo",
    "target", "dist", "build", "out", "coverage", ".pnpm-store", "bower_components",
}

# Extension -> language. Anything not listed is treated as non-source
# (docs, data, config, images, lockfiles, fixtures).
SOURCE_EXT = {
    ".blood": "Blood",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".py": "Python", ".pyi": "Python",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby", ".rake": "Ruby", ".gemspec": "Ruby",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".scala": "Scala",
    ".cs": "C#", ".fs": "F#",
    ".php": "PHP",
    ".c": "C", ".h": "C", ".cc": "C++", ".cpp": "C++", ".cxx": "C++", ".hpp": "C++", ".hh": "C++",
    ".swift": "Swift", ".m": "Objective-C", ".mm": "Objective-C",
    ".vue": "Vue", ".svelte": "Svelte", ".astro": "Astro",
    ".lua": "Lua", ".zig": "Zig", ".ex": "Elixir", ".exs": "Elixir", ".erl": "Erlang",
    ".hs": "Haskell", ".clj": "Clojure", ".cljs": "Clojure", ".dart": "Dart",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell",
    ".pl": "Perl", ".pm": "Perl", ".r": "R", ".jl": "Julia",
    ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".scss": "CSS", ".sass": "CSS", ".less": "CSS",
    ".sql": "SQL",
}
MANIFESTS = {"workspace.blood", "package.blood"}

PIN_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
TOOLCHAIN_RE = re.compile(
    r"(?m)^\s*toolchain\s*:\s*(?:\"([^\"\n]*)\"|'([^'\n]*)'|([^,\n}]+))"
)
BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
LINE_COMMENT_RE = re.compile(r"(?m)//.*$")


def language_of(path: Path) -> str | None:
    name = path.name.lower()
    if name in MANIFESTS:
        return None
    if name.endswith(".blade.php"):
        return "PHP"
    return SOURCE_EXT.get(path.suffix.lower())


def iter_source_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            if p.is_symlink() or not p.is_file():
                continue
            lang = language_of(p)
            if lang:
                yield p, lang


def count_lines(p: Path) -> int:
    try:
        data = p.read_bytes()
    except OSError:
        return 0
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def component_of(rel: Path) -> str:
    return rel.parts[0] if len(rel.parts) > 1 else "."


def survey(root: Path) -> dict:
    lines: Counter = Counter()
    files: Counter = Counter()
    components: dict[str, Counter] = {}
    for p, lang in iter_source_files(root):
        n = count_lines(p)
        lines[lang] += n
        files[lang] += 1
        if lang != "Blood":
            components.setdefault(component_of(p.relative_to(root)), Counter())[lang] += 1
    primary = None
    if lines:
        # Most lines wins; a tie goes against Blood so a tie is never "primary Blood".
        primary = sorted(lines, key=lambda l: (-lines[l], l == "Blood", l))[0]
    return {
        "lines": dict(lines),
        "files": dict(files),
        "primary": primary,
        "components": {c: dict(v) for c, v in sorted(components.items())},
    }


def toolchain_pin(root: Path) -> tuple[bool, str | None, str]:
    """Return (workspace_exists, pinned_version_or_None, detail)."""
    ws = root / WORKSPACE_FILE
    if not ws.is_file():
        return False, None, f"no {WORKSPACE_FILE} at the repository root"
    text = ws.read_text(encoding="utf-8", errors="replace")
    text = LINE_COMMENT_RE.sub("", BLOCK_COMMENT_RE.sub("", text))
    m = TOOLCHAIN_RE.search(text)
    if not m:
        return True, None, f"{WORKSPACE_FILE} has no toolchain field"
    value = next(v for v in m.groups() if v is not None).strip()
    if PIN_RE.match(value):
        return True, value, f"toolchain pinned at {value}"
    return True, None, (
        f"{WORKSPACE_FILE} toolchain \"{value}\" is not an exact version pin "
        "(need e.g. toolchain: \"0.0.30\")"
    )


def load_exempt(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.add(line.lower())
    return out


def _clean(s: str) -> str:
    s = s.strip()
    s = re.sub(r"^[-*+]\s+", "", s)
    s = s.strip().strip(BT + "'\"").strip()
    s = s.strip("*_").strip()
    return s


PLACEHOLDERS = {"", "-", "tbd", "todo", "n/a", "na", "none", "?", "...", "reason"}


def parse_exceptions(path: Path) -> dict[str, str]:
    """Map component -> reason. Accepted entry forms:
      - component: reason        (bullet optional, backticks around the name optional)
      - component: reason
      | component | reason |     (Markdown table; header and rule rows skipped)
      ## component               (heading, reason on the following lines)
      Reason: ...
    """
    entries: dict[str, str] = {}
    if not path.is_file():
        return entries
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    heading: str | None = None
    heading_body: list[str] = []

    def flush() -> None:
        nonlocal heading, heading_body
        if heading is not None:
            body = " ".join(b.strip() for b in heading_body if b.strip())
            body = re.sub(r"(?i)^reason\s*:\s*", "", body).strip()
            entries.setdefault(heading, body)
        heading, heading_body = None, []

    in_fence = False
    fence = BT * 3
    for raw in lines:
        if re.match(r"^\s*(" + fence + r"|~~~)", raw):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = raw.rstrip()
        h = re.match(r"^\s*#{2,6}\s+(.*)$", line)
        if h:
            flush()
            name = _clean(h.group(1)).rstrip(":").strip().strip(BT + "'\"").strip()
            # Prose section headings (several words) are not component names.
            if name and (" " not in name or "/" in name):
                heading = name
            continue
        if heading is not None:
            if line.strip():
                heading_body.append(line)
            continue
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 2:
                continue
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            name = _clean(cells[0])
            if name.lower() in {"component", "components", "path", "directory"}:
                continue
            entries.setdefault(name, _clean(" ".join(cells[1:])))
            continue
        m = re.match(r"^\s*(?:[-*+]\s+)?(" + BT + r"[^" + BT + r"]+" + BT + r"|[^:\s][^:]*?)\s*:\s*(.*)$", line)
        if m:
            name = _clean(m.group(1))
            if name.lower() in {"reason", "note", "owner", "date", "status"}:
                continue
            entries.setdefault(name, m.group(2).strip())
    flush()
    return {k: v for k, v in entries.items() if k}


def reason_ok(reason: str | None) -> bool:
    if reason is None:
        return False
    return reason.strip().strip(".").lower() not in PLACEHOLDERS


def norm_component(name: str) -> str:
    n = name.strip().strip("/")
    if n in {"", ".", "./", "(root)", "root"}:
        return "."
    return n


def check(root: Path, repo: str | None, exempt_path: Path = DEFAULT_EXEMPT) -> dict:
    result: dict = {"repo": repo, "root": str(root)}
    if repo and repo.lower() in load_exempt(exempt_path):
        result.update(
            status="pass", rule="exempt",
            message=f"PASS: {repo} is on the exempt list (existed before the Blood-default standard).",
        )
        return result

    s = survey(root)
    result.update(s)
    has_ws, pin, pin_detail = toolchain_pin(root)
    result.update(workspace=has_ws, toolchain=pin)

    if has_ws and pin and s["primary"] == "Blood":
        result.update(
            status="pass", rule="blood",
            message=f"PASS: {WORKSPACE_FILE} pins toolchain {pin} and the primary source is Blood.",
        )
        return result

    problems = []
    if not has_ws or not pin:
        problems.append(pin_detail)
    if s["primary"] != "Blood":
        problems.append(
            "primary source is " + (s["primary"] or "absent (no source files found)") + ", not Blood"
        )

    exc_path = root / EXCEPTIONS_FILE
    comps = list(s["components"])
    if exc_path.is_file():
        recorded = {norm_component(k): v for k, v in parse_exceptions(exc_path).items()}
        missing = [c for c in comps if not reason_ok(recorded.get(c))]
        if not comps:
            # Nothing non-Blood, but the Blood path failed (for example an
            # unpinned toolchain). A recorded blocker must then carry a reason.
            if any(reason_ok(v) for v in recorded.values()):
                result.update(
                    status="pass", rule="exception",
                    message=f"PASS: {EXCEPTIONS_FILE} records a reason for the blocker ({'; '.join(problems)}).",
                )
                return result
            problems.append(f"{EXCEPTIONS_FILE} exists but records no non-empty reason")
        elif not missing:
            result.update(
                status="pass", rule="exception",
                message=f"PASS: {EXCEPTIONS_FILE} records a reason for every non-Blood component ({', '.join(comps)}).",
            )
            return result
        else:
            problems.append(f"{EXCEPTIONS_FILE} has no non-empty reason for: " + ", ".join(missing))
    else:
        if comps:
            problems.append(f"no {EXCEPTIONS_FILE}; non-Blood components: " + ", ".join(comps))
        else:
            problems.append(f"no {EXCEPTIONS_FILE}")

    result.update(
        status="fail", rule=None,
        message=(
            "FAIL: Blood is the default for new builds. " + "; ".join(problems)
            + f". Fix: add {WORKSPACE_FILE} with toolchain: \"0.0.30\" and write the source in Blood, "
            + f"or record a genuine blocker in {EXCEPTIONS_FILE} with a reason per non-Blood component."
        ),
    )
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check that a repository uses Blood by default.")
    ap.add_argument("repo_dir", nargs="?", default=".")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="OWNER/NAME, for the exempt list")
    ap.add_argument("--exempt-file", default=str(DEFAULT_EXEMPT))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--list-components", action="store_true", help="print non-Blood components and exit")
    args = ap.parse_args(argv)

    root = Path(args.repo_dir)
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2
    if args.list_components:
        for c, langs in survey(root)["components"].items():
            print(c + "\t" + ", ".join(f"{k} ({v})" for k, v in sorted(langs.items())))
        return 0
    res = check(root, args.repo, Path(args.exempt_file))
    if args.json:
        print(json.dumps(res, indent=2, sort_keys=True))
    else:
        print(res["message"])
    return 0 if res["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
