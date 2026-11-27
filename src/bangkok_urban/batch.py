"""Batch identity and staged publication for bounded snapshot artifacts."""

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

# Volatile paths and timestamps are deliberately excluded from content identity.
IDENTITY_FIELDS = (
    "source_kind",
    "source_url",
    "license",
    "license_url",
    "source_generator",
    "upstream_timestamp_utc",
    "source_sha256",
    "bbox",
    "pipeline_version",
    "normalizer_sha256",
    "normalized_sha256",
    "quarantine_sha256",
    "input_count",
    "accepted_count",
    "rejected_count",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def batch_identity(manifest: dict[str, Any]) -> str:
    fields = {key: manifest[key] for key in IDENTITY_FIELDS}
    return sha256(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode())


def _stage(path: Path, data: bytes) -> Path:
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    return temporary


def publish_batch(artifacts: dict[Path, bytes]) -> None:
    """Stage all content and backups, replace in order (manifest last), roll back on error.

    Across multiple file paths, a process crash can interrupt replacement; readers must verify
    the manifest and hashes before consuming. Ordinary exceptions restore the previous files.
    """
    if len({path.resolve() for path in artifacts}) != len(artifacts):
        raise ValueError("batch destinations must be distinct")
    staged: dict[Path, Path] = {}
    backups: dict[Path, Path] = {}
    published: list[Path] = []
    try:
        for path in artifacts:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise OSError(f"batch destination is not a regular file: {path}")
        for path, content in artifacts.items():
            staged[path] = _stage(path, content)
            if path.exists():
                backups[path] = _stage(path, path.read_bytes())
        for path, temporary in staged.items():
            os.replace(temporary, path)
            published.append(path)
    except BaseException:
        for path in reversed(published):
            if path in backups:
                os.replace(backups[path], path)
            else:
                path.unlink(missing_ok=True)
        raise
    finally:
        for temporary in (*staged.values(), *backups.values()):
            temporary.unlink(missing_ok=True)
