# G: ↔ J: Synchronization — Test Guide

## Purpose

`test_sync_dirs.py` tests the existing `sync_dirs.py` program without changing its production configuration. The suite temporarily points it at unique subdirectories inside `G:\SyncTest` and `J:\SyncTest`, **not the drive roots**.

## Files to put in `F:\scripts\python\compareDirs\`

- Your existing `sync_dirs.py` (the script to test).
- `test_sync_dirs.py` (the downloadable automated test suite).

## Command (Windows PowerShell)

```powershell
& C:\python314\python.exe F:\scripts\python\compareDirs\test_sync_dirs.py
```

If your sync script has another filename, specify it explicitly:

```powershell
& C:\python314\python.exe F:\scripts\python\compareDirs\test_sync_dirs.py --sync-script "F:\scripts\python\compareDirs\sync_dirs_safe.py"
```

## Test cases

| Test | What is checked | Passing condition |
|---|---|---|
| Bidirectional G → J | Source-only file appears at destination | Same SHA-256 |
| Bidirectional J → G | Source-only file appears at destination | Same SHA-256 |
| Conflict preservation | Same file path, different contents | Neither existing file changed |
| Nested folders | Directories created recursively | File exists; hash matches |
| Long names | 200-character filename | File exists; hash matches |
| Large binary | ~8 MB non-text file | Same SHA-256 |
| Read-only data | Read-only source | Same SHA-256 |
| Read-only attribute | Windows file attribute | Destination remains read-only |
| Current temporary files | `.sync-*.tmp` | Not copied |
| Legacy temporary files | `*.sync-tmp` | Not copied |
| Dependency folders | `node_modules` | Excluded |
| Windows protected directory | `$RECYCLE.BIN` | Excluded |
| Temporary cleanup | No newly generated temp files | No leftovers |
| Idempotence | Repeat synchronization | Zero additional copies |
| Error handling | Counters after each phase | Zero errors |

## How it runs

1. Creates fresh `_validation_<timestamp>_<random>` subfolders under the two test directories.
2. Runs the production synchronization function with its root paths temporarily overridden in memory.
3. Adds conflicts and test fixtures and runs synchronization again.
4. Runs once more without changes to confirm idempotence.
5. Prints a readable PASS/FAIL summary and writes a detailed JSON report beside the test script.

**The suite never deletes anything.** Test data remains in its unique directories so you can inspect it. It does not run `sync_dirs.py` as a standalone subprocess or perform whole-drive synchronization.

## Understanding results

- **PASS** means a specific assertion succeeded.
- **FAIL** means that assertion did not hold; review the associated error in the console and the JSON report.
- Exit code `0`: all tests passed. Exit code `1`: one or more tests failed. Exit code `2`: setup or runtime problem.

## Safety / limitations

- Existing files in production directories are never accessed by these tests.
- Test suite creates new files on both drives; ensure adequate storage/permissions.
- SHA-256 checks assess copied file content. They do not prove consistent snapshots if live files are modified during a copy.
- These tests do not validate Windows ACLs, alternate streams, symlinks, open/locked files, or every possible filesystem error.
- After passing, do a separate test restore from your backup; a two-way missing-file sync is **not a substitute for a versioned backup**.
