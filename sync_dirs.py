# Replace these placeholder paths with your actual directory paths:
# DIR_A = Path("/mnt/j/APor/DirA")
# DIR_B = Path("/mnt/j/APor/DirB")
# DIR_A = Path(r"G:\Apor")
# DIR_B = Path(r"J:\Apor")

"""Bidirectional missing-file sync for Windows G: and J: (never overwrites)."""

from pathlib import Path
import logging
import os
import shutil
import stat
import uuid

# DIR_A = Path("G:/")
# DIR_B = Path("J:/")
DIR_A = Path(r"G:\SyncTest")
DIR_B = Path(r"J:\SyncTest")
SKIP_DIRS = {
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "$recycle.bin",
    "system volume information",
}
LOG_FILE = Path(__file__).with_name("sync_errors.log")
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.ERROR,
    format="%(asctime)s %(levelname)s %(message)s",
    encoding="utf-8",
)
stats = {"copied": 0, "dirs_created": 0, "skipped": 0, "errors": 0}


def is_sync_temp(name: str) -> bool:
    """Both current and legacy temporary naming conventions."""
    lower = name.lower()
    return (lower.startswith(".sync-") and lower.endswith(".tmp")) or (
        lower.startswith(".") and lower.endswith(".sync-tmp")
    )


def error(context: str, exc: BaseException) -> None:
    stats["errors"] += 1
    logging.error("%s: %s", context, exc)
    print(f"ERROR: {context}: {exc}", flush=True)


def cleanup_temp(temp: Path) -> None:
    try:
        temp.unlink(missing_ok=True)
    except PermissionError:
        # A previous run may have applied a read-only attribute.
        try:
            os.chmod(temp, stat.S_IWRITE | stat.S_IREAD)
            temp.unlink(missing_ok=True)
        except OSError as exc:
            error(f"Cleanup temp {temp}", exc)
    except OSError as exc:
        error(f"Cleanup temp {temp}", exc)


def copy_missing(source: Path, target: Path) -> None:
    if source.is_symlink() or target.is_symlink() or target.exists():
        stats["skipped"] += 1
        return
    temp = target.with_name(f".sync-{uuid.uuid4().hex}.tmp")
    try:
        # Exclusive temp creation; file data is completed before publication.
        with source.open("rb") as reader, temp.open("xb") as writer:
            shutil.copyfileobj(reader, writer, length=1024 * 1024)
        # On Windows, os.rename raises FileExistsError if target exists.
        # Do NOT use os.replace(), which would overwrite existing files.
        os.rename(temp, target)
        stats["copied"] += 1
        print(f"COPIED: {source} -> {target}", flush=True)
        # Set metadata on final name, not the temp: copying read-only flags
        # onto temp caused WinError 5 when deleting it in older versions.
        try:
            shutil.copystat(source, target)
        except OSError as exc:
            logging.warning("Metadata not preserved for %s: %s", target, exc)
    except FileExistsError:
        stats["skipped"] += 1
    except OSError as exc:
        error(f"{source} -> {target}", exc)
    finally:
        cleanup_temp(temp)


def sync_missing(src: Path, dst: Path) -> None:
    def walk_error(exc: OSError) -> None:
        error("Scanning directory", exc)

    for root, dirs, files in os.walk(
        src, topdown=True, onerror=walk_error, followlinks=False
    ):
        root_path = Path(root)
        dirs[:] = [
            name
            for name in dirs
            if name.lower() not in SKIP_DIRS and not (root_path / name).is_symlink()
        ]
        target_dir = dst / root_path.relative_to(src)
        try:
            if target_dir.is_symlink():
                stats["skipped"] += 1
                dirs.clear()
                continue
            if not target_dir.exists():
                target_dir.mkdir(parents=True, exist_ok=True)
                stats["dirs_created"] += 1
                print(f"CREATED DIR: {target_dir}", flush=True)
            if not target_dir.is_dir():
                raise NotADirectoryError(str(target_dir))
        except OSError as exc:
            error(f"Creating directory {target_dir}", exc)
            dirs.clear()
            continue

        for name in files:
            if is_sync_temp(name):
                stats["skipped"] += 1
                continue
            copy_missing(root_path / name, target_dir / name)


def main() -> None:
    a, b = DIR_A.resolve(), DIR_B.resolve()
    if not a.is_dir() or not b.is_dir():
        raise SystemExit("Both drives G: and J: must be accessible.")
    if a == b:
        raise SystemExit("Source and destination are the same directory.")
    try:
        for source, destination in ((a, b), (b, a)):
            print(f"\nSYNC {source} -> {destination}", flush=True)
            sync_missing(source, destination)
    except KeyboardInterrupt:
        print("\nInterrupted. Completed copies are retained.", flush=True)
    finally:
        print(f"\nSUMMARY: {stats}", flush=True)
        print(f"Error log: {LOG_FILE}", flush=True)


if __name__ == "__main__":
    main()
