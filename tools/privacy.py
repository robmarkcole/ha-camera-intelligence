"""Offline, fail-closed repository checks. Never echo matched content or paths."""

import hashlib
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

NAME = "Camera Intelligence Contributors"
EMAIL = "contributors@camera-intelligence.invalid"
MAX_BYTES = 256 * 1024
ROOT = Path(__file__).resolve().parents[1]
SPECIAL = {
    "LICENSE",
    "hacs.json",
    "worker/Dockerfile",
    "worker/requirements.txt",
    "custom_components/camera_intelligence/manifest.json",
    "custom_components/camera_intelligence/translations/en.json",
    ".gitignore",
    ".githooks/pre-commit",
    ".githooks/commit-msg",
    ".githooks/pre-push",
    ".github/workflows/check.yml",
    ".github/ISSUE_TEMPLATE/bug.yml",
    ".github/ISSUE_TEMPLATE/feature.yml",
}
PATTERNS = {
    "encoded payload": r"[a-z0-9+/=_-]{100,}|data:[\w/+.-]+;base64,",
    "email or login": r"(?<![\w.+-])[\w.+-]{1,64}@(?!sha256:|[a-f0-9]{40}\b)[\w-]+",
    "handle": r"(?<![\w/])@(?!(?:callback|patch)\b)[a-z][\w-]{1,}",
    "personal field": r"""\b(?:username|full_name|first_name|last_name|street_address|ssid|"""
    r"""device_id|serial_number)["']?\s*[:=]\s*["']?[\w-]+""",
    "camera entity": r"""["']camera\.(?!synthetic["'])[\w-]+""",
    "unreviewed URL": r"""(?:https?|wss?|ssh|ftp)://(?!(?:www\.apache\.org/licenses/|"""
    r"""docs\.python\.org/3/license\.html|github\.com/(?:actions/checkout|"""
    r"""home-assistant/core|python-pillow/Pillow)/blob/))[\w\[]""",
    "home path": r"(?:[/\\](?:users|home)[/\\]|[a-z]:\\documents and settings\\)[^/\\\s]+",
    "network address": r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])|"
    r"(?:\b[0-9a-f]{1,4}:){3,}|(?:[0-9a-f]{0,4}::)[0-9a-f:]*[0-9a-f]\b",
    "device address": r"(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}",
    "local endpoint": r"rtsps?://|\b[\w-]{1,63}\.(?:local|lan|home|internal)\b|"
    r"https?://[^/\s]+@|(?:https?|wss?)://[^/\s]+:8123",
    "coordinates": r"""(?:latitude|longitude|lat|lon|lng)["']?\s*[:=]\s*["']?-?\d|"""
    r"-?\d{1,2}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}",
    "telephone": r"(?<![\w.])(?:\+?\d[\s().-]*){10,15}(?!\w)",
    "sensitive assignment": r"""(?:password|passphrase|api[_-]?key|secret|token|authorization)"""
    r"""["']?\s*[:=]\s*["']?[^\s'"]{4,}""",
    "credential": r"-----BEGIN [\w ]*PRIVATE KEY-----|bearer\s+\S{6,}|"
    r"\b(?:gh[pousr]_|github_pat_|sk-|AKIA|xox[baprs]-)[\w-]{12,}|"
    r"\beyJ[\w-]+\.[\w-]+\.[\w-]+",
    "personal attribution": r"(?m)^\s*(?:co-authored-by|signed-off-by|reviewed-by|author):",
}
RULES = [(label, re.compile(expr, re.I)) for label, expr in PATTERNS.items()]


class Blocked(Exception):
    pass


def git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args], cwd=ROOT, stderr=subprocess.DEVNULL
    )


MANIFEST_SOURCE = "integration manifest"


def manifest_text(data):
    """Exempt only the approved public fields, never arbitrary project links."""

    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise Blocked("Duplicate manifest fields")
        return dict(pairs)

    fields = json.loads(data, object_pairs_hook=unique)
    if not isinstance(fields, dict):
        raise Blocked("Invalid manifest")
    names = ("codeowners", "documentation", "issue_tracker")
    public = json.dumps([fields.get(key) for key in names]).encode()
    if (
        hashlib.sha256(public).hexdigest()
        == "2f0a39e853cebc128fa742d122e25987a663a863bc1166007e293e19e172eea5"
    ):
        for key in names:
            del fields[key]
    elif fields.get("codeowners") != [] or any(key in fields for key in names[1:]):
        raise Blocked("Unapproved manifest metadata")
    return json.dumps(fields, ensure_ascii=False)


def scan(raw, source):
    if len(raw) > MAX_BYTES:
        raise Blocked(f"{source} exceeds text limit")
    data = raw.decode("utf-8")
    if any(unicodedata.category(c).startswith("C") and c not in "\r\n\t" for c in data):
        raise Blocked(f"{source} contains binary or hidden characters")
    if source == MANIFEST_SOURCE:
        data = manifest_text(data)
    text = unicodedata.normalize("NFKC", data)
    text = re.sub(r"(?<![\w.+-])" + re.escape(EMAIL) + r"(?![\w.-])", "", text)
    for label, pattern in RULES:
        if match := pattern.search(text):
            line = text.count("\n", 0, match.start()) + 1
            raise Blocked(f"{source} line {line} possible {label}")


def check_path(path):
    scan(path, "path")
    name = path.decode()
    if name not in SPECIAL and not re.fullmatch(
        r"(?:(?:tools|tests|dev|custom_components/camera_intelligence)/[a-z_0-9]+\.py|"
        r"(?:[\w-]+/)*[\w.-]+\.md|\.github/PULL_REQUEST_TEMPLATE\.md)",
        name,
    ):
        raise Blocked("Unreviewed file type or location")
    if name == "custom_components/camera_intelligence/manifest.json":
        return MANIFEST_SOURCE
    return "file " + hashlib.sha256(path).hexdigest()[:10]


def check_tree(tree, seen):
    for entry in git("ls-tree", "-rz", tree).split(b"\0"):
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise Blocked("Links and submodules are prohibited")
        if (path, oid) in seen:
            continue
        source = check_path(path)
        if int(git("cat-file", "-s", oid)) > MAX_BYTES:
            raise Blocked(f"{source} exceeds text limit")
        scan(git("cat-file", "blob", oid), source)
        seen.add((path, oid))


def identity(line):
    expected = f"{NAME} <{EMAIL}> ".encode()
    if not line.startswith(expected) or not re.fullmatch(
        rb"\d+ [+-]\d{4}", line[len(expected) :]
    ):
        raise Blocked("Use the project Git identity. Run python3 tools/setup.py")


def check_history(ref="HEAD"):
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise Blocked("Full history required")
    seen = set()
    for commit in git("rev-list", ref).splitlines():
        headers, message = git("cat-file", "commit", commit).split(b"\n\n", 1)
        for field in (b"author ", b"committer "):
            values = [
                s[len(field) :] for s in headers.splitlines() if s.startswith(field)
            ]
            if len(values) != 1:
                raise Blocked("Invalid commit metadata")
            identity(values[0])
        if any(
            not line.startswith((b"tree ", b"parent ", b"author ", b"committer "))
            for line in headers.splitlines()
        ):
            raise Blocked("Unreviewed commit metadata or signature")
        scan(message, "commit message")
        check_tree(commit, seen)
    return seen


def check_worktree():
    for path in git(
        "ls-files", "-z", "--cached", "--others", "--exclude-standard"
    ).split(b"\0"):
        if not path:
            continue
        source = check_path(path)
        file = ROOT / path.decode()
        if file.is_symlink() or not file.is_file() or file.stat().st_size > MAX_BYTES:
            raise Blocked(f"{source} requires a small regular file")
        scan(file.read_bytes(), source)


def run(args):
    match args:
        case ["staged"]:
            for field in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
                identity(git("var", field).strip())
            check_tree(git("write-tree").strip(), set())
        case ["message", filename]:
            scan(Path(filename).read_bytes(), "commit message")
        case ["push"]:
            for line in sys.stdin.buffer:
                _, oid, dest, _ = line.split()
                if not oid.strip(b"0"):
                    continue
                if (
                    not dest.startswith(b"refs/heads/")
                    or git("cat-file", "-t", oid).strip() != b"commit"
                ):
                    raise Blocked("Only reviewed branch commits supported")
                scan(dest, "branch")
                check_history(oid)
        case []:
            seen = check_history()
            check_tree(git("write-tree").strip(), seen)
            check_worktree()
        case _:
            raise Blocked("Unknown privacy check")


if __name__ == "__main__":
    try:
        run(sys.argv[1:])
    except Blocked as exc:
        sys.exit(f"Privacy check blocked. {exc}")
    except (ValueError, OSError, subprocess.CalledProcessError):
        sys.exit(
            "Privacy check failed. Inspect local Git state and UTF-8 encoding privately."
        )
