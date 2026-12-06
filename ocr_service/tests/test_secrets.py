"""Secret handling: no credentials committed, .env ignored."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][A-Za-z0-9/+_\-]{16,}['\"]"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (RSA |EC )?PRIVATE KEY-----"),
]


def _files():
    skip = {".git", ".venv", "__pycache__", ".pytest_cache", "data", "build", ".dart_tool"}
    for p in ROOT.rglob("*"):
        if p.is_file() and not any(s in p.parts for s in skip) and p.suffix in {
            ".py", ".md", ".txt", ".toml", ".yaml", ".yml", ".json", ".example", ".dart", ".cfg", ".ini"}:
            yield p


def test_no_hardcoded_secrets():
    hits = [str(p) for p in _files() for pat in PATTERNS if pat.search(p.read_text(errors="ignore"))]
    assert hits == []


def test_env_files_are_gitignored():
    gi = (ROOT / ".gitignore").read_text()
    assert ".env" in gi and "!.env.example" in gi
    example = (ROOT / ".env.example").read_text()
    for line in example.splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            assert "KEY" not in k.upper() or v.strip() == ""
