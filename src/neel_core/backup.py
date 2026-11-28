"""Encrypted, integrity-checked NEEL backups and non-destructive restore staging.

The restore command never replaces live data. It decrypts, extracts and validates
into a new staging directory; an operator must stop services and perform the
final volume replacement using the deployment runbook.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from contextlib import closing
from typing import Iterable


MAX_RESTORE_BYTES = 20 * 1024 * 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class BackupError(RuntimeError):
    """Backup or restore validation failed."""


_DB_SOURCES = (
    ("bridge.sqlite3", "state/bridge.sqlite3"),
    ("approval-nonces.sqlite3", "state/approval-nonces.sqlite3"),
    ("chat.sqlite3", "state/chat.sqlite3"),
    ("projects.sqlite3", "state/projects.sqlite3"),
    ("files/files.sqlite3", "state/files/files.sqlite3"),
    ("worker.sqlite3", "queue/worker.sqlite3"),
)


def _regular_file(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise BackupError(f"refusing non-regular or symlink source: {path.name}")
    return True


def _sqlite_snapshot(source: Path, destination: Path) -> None:
    if not _regular_file(source):
        return
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    uri = source.resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as src:
            with closing(sqlite3.connect(destination, timeout=10)) as dst:
                src.backup(dst)
                result = dst.execute("PRAGMA quick_check").fetchone()
                if not result or result[0] != "ok":
                    raise BackupError(f"SQLite integrity check failed: {source.name}")
                dst.commit()
        os.chmod(destination, 0o600)
    except (sqlite3.Error, OSError) as exc:
        raise BackupError(f"could not snapshot SQLite database: {source.name}") from None


def _copy_regular(source: Path, destination: Path) -> None:
    if not _regular_file(source):
        return
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    shutil.copyfile(source, destination, follow_symlinks=False)
    os.chmod(destination, 0o600)


def _copy_tree(source: Path, destination: Path) -> None:
    if not source.exists():
        return
    if source.is_symlink() or not source.is_dir():
        raise BackupError(f"refusing unsafe directory source: {source.name}")
    for item in source.rglob("*"):
        relative = item.relative_to(source)
        if item.is_symlink():
            raise BackupError(f"refusing symlink in file store: {relative}")
        if item.is_dir():
            (destination / relative).mkdir(parents=True, exist_ok=True, mode=0o700)
        elif _regular_file(item):
            _copy_regular(item, destination / relative)
        else:
            raise BackupError(f"refusing unsupported file-store entry: {relative}")


def _manifest_for(root: Path) -> dict:
    entries = []
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        if not _regular_file(path):
            raise BackupError("backup staging contains a non-regular file")
        data_hash = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                data_hash.update(chunk)
                size += len(chunk)
        entries.append({
            "path": path.relative_to(root).as_posix(),
            "size": size,
            "sha256": data_hash.hexdigest(),
        })
    return {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": entries,
    }


def build_backup_archive(state_dir: str | Path, queue_dir: str | Path, archive_path: str | Path) -> Path:
    """Create a consistent SQLite + file-store tar.gz snapshot (not encrypted)."""
    state, queue = Path(state_dir).expanduser(), Path(queue_dir).expanduser()
    target = Path(archive_path).expanduser()
    if state.is_symlink() or queue.is_symlink():
        raise BackupError("source roots must not be symlinks")
    if (state / "files").is_symlink() or (state / "files/objects").is_symlink():
        raise BackupError("private file-store paths must not be symlinks")
    if not state.is_dir() or not queue.is_dir():
        raise BackupError("state and queue directories must both exist")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    with tempfile.TemporaryDirectory(prefix="neel-backup-stage-") as temporary:
        stage = Path(temporary)
        for source_name, archive_name in _DB_SOURCES:
            source_root = queue if source_name == "worker.sqlite3" else state
            source = source_root / source_name
            destination = stage / archive_name
            _sqlite_snapshot(source, destination)

        _copy_regular(state / "audit.jsonl", stage / "state/audit.jsonl")
        for index in range(1, 6):
            _copy_regular(state / f"audit.jsonl.{index}", stage / f"state/audit.jsonl.{index}")
        _copy_tree(state / "files/objects", stage / "state/files/objects")

        manifest = _manifest_for(stage)
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
        os.chmod(stage / "manifest.json", 0o600)
        temporary_archive = target.with_suffix(target.suffix + ".partial")
        try:
            with tarfile.open(temporary_archive, "w:gz") as archive:
                for path in sorted(stage.rglob("*")):
                    archive.add(path, arcname=path.relative_to(stage).as_posix(), recursive=False)
            os.chmod(temporary_archive, 0o600)
            os.replace(temporary_archive, target)
        except Exception:
            temporary_archive.unlink(missing_ok=True)
            raise
    return target


def _safe_extract(archive_path: Path, destination: Path) -> None:
    total_size = 0
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.isfile():
                if member.size < 0:
                    raise BackupError("archive contains an invalid file size")
                total_size += member.size
                if total_size > MAX_RESTORE_BYTES:
                    raise BackupError("archive exceeds the maximum restore size")
            name = PurePosixPath(member.name)
            if name.is_absolute() or not name.parts or any(part in {"", ".", ".."} for part in name.parts):
                raise BackupError("archive contains an unsafe path")
            if not (member.isfile() or member.isdir()) or member.issym() or member.islnk():
                raise BackupError("archive contains an unsupported file type")
            target = destination.joinpath(*name.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True, mode=0o700)
                continue
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            source = archive.extractfile(member)
            if source is None:
                raise BackupError("archive file could not be read")
            with source, target.open("xb") as output:
                shutil.copyfileobj(source, output)
            os.chmod(target, 0o600)


def verify_backup_staging(staging_dir: str | Path) -> dict:
    requested_root = Path(staging_dir)
    if requested_root.is_symlink():
        raise BackupError("restore staging root must not be a symlink")
    root = requested_root.resolve()
    manifest_path = root / "manifest.json"
    if not _regular_file(manifest_path):
        raise BackupError("backup manifest is missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise BackupError("backup manifest is invalid") from None
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1 or not isinstance(manifest.get("files"), list):
        raise BackupError("unsupported backup manifest")
    expected = set()
    for entry in manifest["files"]:
        if not isinstance(entry, dict):
            raise BackupError("backup manifest entry is invalid")
        relative_value = entry.get("path", "")
        if not isinstance(relative_value, str):
            raise BackupError("backup manifest path is invalid")
        relative = PurePosixPath(relative_value)
        declared_size = entry.get("size")
        declared_hash = entry.get("sha256")
        if type(declared_size) is not int or declared_size < 0 or not isinstance(declared_hash, str) or not _SHA256_RE.fullmatch(declared_hash):
            raise BackupError("backup manifest checksum metadata is invalid")
        if relative.is_absolute() or not relative.parts or any(p in {"", ".", ".."} for p in relative.parts):
            raise BackupError("manifest contains an unsafe path")
        path = root.joinpath(*relative.parts)
        if not _regular_file(path):
            raise BackupError("a file listed in the manifest is missing")
        data_hash = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                data_hash.update(chunk)
                size += len(chunk)
        if size != declared_size or data_hash.hexdigest() != declared_hash:
            raise BackupError(f"backup integrity check failed: {relative.name}")
        if relative.as_posix() in expected:
            raise BackupError("backup manifest contains duplicate file paths")
        expected.add(relative.as_posix())
    actual = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*") if path.is_file() and path.name != "manifest.json"
    }
    if actual != expected:
        raise BackupError("backup contains missing or unlisted files")

    for relative in expected:
        if relative.endswith(".sqlite3"):
            database = root / relative
            uri = database.resolve().as_uri() + "?mode=ro"
            try:
                with closing(sqlite3.connect(uri, uri=True)) as db:
                    result = db.execute("PRAGMA quick_check").fetchone()
                if not result or result[0] != "ok":
                    raise BackupError(f"restored SQLite database failed integrity check: {Path(relative).name}")
            except sqlite3.Error:
                raise BackupError(f"restored SQLite database is unreadable: {Path(relative).name}") from None
    return manifest


def restore_archive_to_staging(archive_path: str | Path, staging_dir: str | Path) -> dict:
    """Extract and validate a plaintext archive into a new, non-live directory."""
    archive, staging = Path(archive_path), Path(staging_dir)
    if staging.exists():
        if staging.is_symlink() or not staging.is_dir() or any(staging.iterdir()):
            raise BackupError("restore staging directory must be new or empty")
    else:
        staging.mkdir(parents=True, mode=0o700)
    try:
        _safe_extract(archive, staging)
        return verify_backup_staging(staging)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def create_encrypted_backup(
    state_dir: str | Path, queue_dir: str | Path, output_dir: str | Path,
    recipient: str, *, age_binary: str = "age",
) -> Path:
    if not isinstance(recipient, str) or not recipient.startswith("age1") or any(ch.isspace() for ch in recipient):
        raise BackupError("a valid age public recipient is required")
    executable = shutil.which(age_binary)
    if executable is None:
        raise BackupError("age encryption utility is not installed")
    output = Path(output_dir).expanduser()
    if output.exists() and output.is_symlink():
        raise BackupError("backup output directory must not be a symlink")
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(output, 0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    encrypted = output / f"neel-{stamp}.tar.gz.age"
    with tempfile.TemporaryDirectory(prefix="neel-backup-") as temporary:
        archive = Path(temporary) / "neel.tar.gz"
        build_backup_archive(state_dir, queue_dir, archive)
        try:
            subprocess.run(
                [executable, "--encrypt", "--recipient", recipient, "--output", str(encrypted), str(archive)],
                check=True, capture_output=True, timeout=600,
            )
            os.chmod(encrypted, 0o600)
        except (OSError, subprocess.SubprocessError):
            encrypted.unlink(missing_ok=True)
            raise BackupError("encrypted backup could not be created") from None
    return encrypted


def restore_encrypted_backup(
    encrypted_path: str | Path, identity_file: str | Path, staging_dir: str | Path,
    *, age_binary: str = "age",
) -> dict:
    executable = shutil.which(age_binary)
    if executable is None:
        raise BackupError("age decryption utility is not installed")
    identity = Path(identity_file).expanduser()
    if not _regular_file(identity):
        raise BackupError("age identity file is missing or unsafe")
    with tempfile.TemporaryDirectory(prefix="neel-restore-") as temporary:
        archive = Path(temporary) / "neel.tar.gz"
        try:
            subprocess.run(
                [executable, "--decrypt", "--identity", str(identity),
                 "--output", str(archive), str(Path(encrypted_path).expanduser())],
                check=True, capture_output=True, timeout=600,
            )
        except (OSError, subprocess.SubprocessError):
            raise BackupError("backup decryption failed; identity or archive may be invalid") from None
        return restore_archive_to_staging(archive, staging_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description="Create encrypted NEEL backups or restore to a staging directory.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    backup = subparsers.add_parser("backup")
    backup.add_argument("--state-dir", default="/var/lib/neel")
    backup.add_argument("--queue-dir", default="/var/lib/neel/queue")
    backup.add_argument("--output-dir", default="./neel-backups")
    backup.add_argument("--recipient", default=os.environ.get("NEEL_BACKUP_RECIPIENT", ""))
    restore = subparsers.add_parser("restore")
    restore.add_argument("archive")
    restore.add_argument("--identity-file", required=True)
    restore.add_argument("--staging-dir", required=True)
    args = parser.parse_args()
    try:
        if args.command == "backup":
            path = create_encrypted_backup(args.state_dir, args.queue_dir, args.output_dir, args.recipient)
            print(path)
        else:
            manifest = restore_encrypted_backup(args.archive, args.identity_file, args.staging_dir)
            print(json.dumps({"restored_to_staging": args.staging_dir, "files": len(manifest["files"])}, ensure_ascii=False))
        return 0
    except BackupError as exc:
        print(f"backup operation failed: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
