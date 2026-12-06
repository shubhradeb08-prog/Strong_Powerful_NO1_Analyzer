"""Document storage: originals, rendered pages, variants and results kept apart.

Rules:
- Originals are written once and never overwritten.
- Every path is built from server-generated ids, never from user filenames.
- Deleting a document removes all of its artifacts.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from pathlib import Path

from .domain.models import DocumentResult

_ID_RE = re.compile(r"^[a-f0-9]{32}$")
# Keep letters of any script (Bengali names stay readable); drop control and path/reserved characters.
_SAFE_NAME_RE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]+')
KINDS = ("original", "rendered", "variants", "results", "exports")


class StorageError(Exception):
    pass


def new_id() -> str:
    return uuid.uuid4().hex


def safe_display_name(filename: str, max_len: int = 120) -> str:
    """Display-only filename: strips directories and odd characters."""
    base = filename.replace("\\", "/").split("/")[-1]
    base = _SAFE_NAME_RE.sub("_", base).strip(" .")
    return (base or "document")[:max_len]


class Storage:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.root, 0o700)
        except OSError:
            pass

    def _doc_dir(self, document_id: str) -> Path:
        if not _ID_RE.match(document_id):
            raise StorageError("invalid document id")
        p = (self.root / document_id).resolve()
        if p.parent != self.root:
            raise StorageError("path escapes storage root")
        return p

    def path(self, document_id: str, kind: str, name: str) -> Path:
        if kind not in KINDS:
            raise StorageError(f"unknown storage kind {kind}")
        if not re.match(r"^[A-Za-z0-9_.-]+$", name) or ".." in name:
            raise StorageError("unsafe artifact name")
        d = self._doc_dir(document_id) / kind
        d.mkdir(parents=True, exist_ok=True)
        p = (d / name).resolve()
        if p.parent != d.resolve():
            raise StorageError("path escapes storage root")
        return p

    def ref(self, document_id: str, kind: str, name: str) -> str:
        """Relative reference stored in results (never an absolute path)."""
        self.path(document_id, kind, name)
        return f"{document_id}/{kind}/{name}"

    def resolve_ref(self, ref: str) -> Path:
        parts = ref.split("/")
        if len(parts) != 3:
            raise StorageError("bad ref")
        return self.path(parts[0], parts[1], parts[2])

    def write_new(self, document_id: str, kind: str, name: str, data: bytes) -> str:
        """Write bytes; refuses to overwrite an existing file."""
        p = self.path(document_id, kind, name)
        with open(p, "xb") as fh:
            fh.write(data)
        return self.ref(document_id, kind, name)

    def save_result(self, result: DocumentResult) -> str:
        """Results are versioned: each save is a new file, latest.json points to it."""
        d = self._doc_dir(result.document_id) / "results"
        d.mkdir(parents=True, exist_ok=True)
        n = len(list(d.glob("result_v*.json"))) + 1
        name = f"result_v{n:04d}.json"
        self.write_new(result.document_id, "results", name, result.model_dump_json(indent=2).encode())
        tmp = d / "latest.tmp"
        tmp.write_text(json.dumps({"latest": name}), encoding="utf-8")
        os.replace(tmp, d / "latest.json")
        return self.ref(result.document_id, "results", name)

    def latest_version(self, document_id: str) -> str | None:
        """Name of the latest result file, or None if there is no result yet."""
        pointer = self._doc_dir(document_id) / "results" / "latest.json"
        if not pointer.exists():
            return None
        return json.loads(pointer.read_text(encoding="utf-8"))["latest"]

    def load_result(self, document_id: str) -> DocumentResult | None:
        d = self._doc_dir(document_id) / "results"
        pointer = d / "latest.json"
        if not pointer.exists():
            return None
        name = json.loads(pointer.read_text(encoding="utf-8"))["latest"]
        return DocumentResult.model_validate_json(self.path(document_id, "results", name).read_bytes())  # UTF-8 JSON

    def exists(self, document_id: str) -> bool:
        return self._doc_dir(document_id).exists()

    def delete(self, document_id: str) -> bool:
        d = self._doc_dir(document_id)
        if d.exists():
            shutil.rmtree(d)
            return True
        return False

    def cleanup_temporary(self, document_id: str) -> None:
        """Remove rendered pages and variants; keep the original and results."""
        d = self._doc_dir(document_id)
        for kind in ("rendered", "variants"):
            shutil.rmtree(d / kind, ignore_errors=True)

    def list_documents(self) -> list[str]:
        return sorted(c.name for c in self.root.iterdir() if c.is_dir() and _ID_RE.match(c.name))

    def purge_all(self) -> int:
        n = 0
        for child in self.root.iterdir():
            if child.is_dir() and _ID_RE.match(child.name):
                shutil.rmtree(child)
                n += 1
        return n
