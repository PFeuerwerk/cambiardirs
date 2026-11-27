"""Non-destructive integration test suite for sync_dirs.py on G: and J:.

Only creates/reads files under G:\\SyncTest\\_validation_<id> and
J:\\SyncTest\\_validation_<id>. Never deletes test data.
"""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout
from datetime import datetime
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import secrets
import sys
import traceback


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    parser = argparse.ArgumentParser(description='Safe G:/J: sync validation suite')
    parser.add_argument('--sync-script', default=str(Path(__file__).with_name('sync_dirs.py')),
                        help='Path to the existing synchronization script')
    parser.add_argument('--drive-a', default='G:/SyncTest', help='Test parent on drive A')
    parser.add_argument('--drive-b', default='J:/SyncTest', help='Test parent on drive B')
    args = parser.parse_args()

    script_path = Path(args.sync_script).resolve()
    parent_a, parent_b = Path(args.drive_a).resolve(), Path(args.drive_b).resolve()
    if not script_path.is_file():
        print(f'ERROR: Script not found: {script_path}')
        return 2
    if parent_a == parent_b or os.path.normcase(str(parent_a)) == os.path.normcase(str(parent_b)):
        print('ERROR: Test directories must be distinct.')
        return 2
    # Explicit safety guard: no whole-drive or unintended paths.
    for parent in (parent_a, parent_b):
        if parent.name.lower() != 'synctest' or parent.parent == parent:
            print(f'ERROR: Refusing non-SyncTest parent: {parent}')
            return 2

    try:
        spec = importlib.util.spec_from_file_location('sync_under_test', script_path)
        if spec is None or spec.loader is None:
            raise RuntimeError('Unable to load synchronization script')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for required in ('main', 'DIR_A', 'DIR_B', 'stats'):
            if not hasattr(module, required):
                raise RuntimeError(f'The sync script is missing {required}')
    except Exception as exc:
        print(f'ERROR loading script: {exc}')
        return 2

    run_id = datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + secrets.token_hex(3)
    root_a, root_b = parent_a / f'_validation_{run_id}', parent_b / f'_validation_{run_id}'
    root_a.mkdir(parents=True, exist_ok=False)
    root_b.mkdir(parents=True, exist_ok=False)
    module.DIR_A, module.DIR_B = root_a, root_b
    results: list[dict[str, str]] = []
    sync_runs: list[dict] = []

    def test(name: str, action) -> None:
        try:
            action()
            results.append({'test': name, 'status': 'PASS', 'detail': ''})
            print(f'  [PASS] {name}')
        except Exception as exc:
            results.append({'test': name, 'status': 'FAIL', 'detail': str(exc)})
            print(f'  [FAIL] {name}: {exc}')

    def run_sync(label: str) -> None:
        for key in module.stats:
            module.stats[key] = 0
        output = io.StringIO()
        with redirect_stdout(output):
            module.main()
        summary = dict(module.stats)
        sync_runs.append({'phase': label, 'statistics': summary, 'console': output.getvalue()})
        print(f'  {label}: {summary}')
        if summary.get('errors', 0):
            print('  WARNING: synchronization reported errors. See report for details.')

    def write(path: Path, value: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)

    print('\n' + '=' * 74)
    print('G: ↔ J: BIDIRECTIONAL SYNCHRONIZATION — INTEGRATION TESTS')
    print('=' * 74)
    print(f'Existing script: {script_path}')
    print(f'Test source:     {root_a}')
    print(f'Test target:     {root_b}')
    print('No production-drive roots will be synchronized. Test data is retained.\n')

    write(root_a / 'only_G.txt', b'File originally on G\n')
    write(root_b / 'only_J.txt', b'File originally on J\n')
    run_sync('Phase 1 — Basic bidirectional sync')
    test('G to J: missing file copied with identical SHA-256', lambda:
         check((root_b / 'only_G.txt').is_file() and
               sha256(root_a / 'only_G.txt') == sha256(root_b / 'only_G.txt'), 'Missing or hash mismatch'))
    test('J to G: missing file copied with identical SHA-256', lambda:
         check((root_a / 'only_J.txt').is_file() and
               sha256(root_a / 'only_J.txt') == sha256(root_b / 'only_J.txt'), 'Missing or hash mismatch'))

    write(root_a / 'conflict.txt', b'VERSION G\n')
    write(root_b / 'conflict.txt', b'VERSION J\n')
    write(root_a / 'nested' / 'deep' / 'sample.txt', b'Nested folder test\n')
    long_name = 'L' * 200 + '.txt'
    write(root_a / long_name, b'Long filename test\n')
    large_bytes = (b'Sync test payload \x00\xff\n' * 400000)  # ~8 MB
    write(root_b / 'large_binary.bin', large_bytes)
    del large_bytes
    write(root_a / 'readonly.txt', b'Read-only file test\n')
    (root_a / 'readonly.txt').chmod(0o444)
    write(root_a / '.sync-deadbeef.tmp', b'Should not be copied\n')
    write(root_b / '.old-test.sync-tmp', b'Should not be copied\n')
    write(root_a / 'node_modules' / 'fake.js', b'Should not be copied\n')
    write(root_b / '$RECYCLE.BIN' / 'fake.txt', b'Should not be copied\n')
    run_sync('Phase 2 — Conflicts, nested, long name, large, read-only, exclusions')

    test('No overwrite: G conflict remains VERSION G', lambda:
         check((root_a / 'conflict.txt').read_bytes() == b'VERSION G\n', 'G file was changed'))
    test('No overwrite: J conflict remains VERSION J', lambda:
         check((root_b / 'conflict.txt').read_bytes() == b'VERSION J\n', 'J file was changed'))
    test('Nested directory created and file hash matches', lambda:
         check((root_b / 'nested' / 'deep' / 'sample.txt').is_file() and
               sha256(root_a / 'nested' / 'deep' / 'sample.txt') ==
               sha256(root_b / 'nested' / 'deep' / 'sample.txt'), 'Nested file missing or changed'))
    test('200-character filename copied accurately', lambda:
         check((root_b / long_name).is_file() and
               sha256(root_a / long_name) == sha256(root_b / long_name), 'Long filename failed'))
    test('Large binary file copied with matching SHA-256', lambda:
         check((root_a / 'large_binary.bin').is_file() and
               sha256(root_a / 'large_binary.bin') == sha256(root_b / 'large_binary.bin'),
               'Large file missing or content mismatch'))
    test('Read-only file copied with matching SHA-256', lambda:
         check((root_b / 'readonly.txt').is_file() and
               sha256(root_a / 'readonly.txt') == sha256(root_b / 'readonly.txt'),
               'Read-only content mismatch'))
    if os.name == 'nt':
        import stat
        test('Read-only attribute preserved on destination', lambda:
             check(not (root_b / 'readonly.txt').stat().st_mode & stat.S_IWRITE,
                   'Destination is writable'))
    test('Temporary .sync-*.tmp excluded', lambda:
         check(not (root_b / '.sync-deadbeef.tmp').exists(), 'Temporary file was copied'))
    test('Legacy *.sync-tmp excluded', lambda:
         check(not (root_a / '.old-test.sync-tmp').exists(), 'Legacy temporary file was copied'))
    test('node_modules excluded', lambda:
         check(not (root_b / 'node_modules' / 'fake.js').exists(), 'node_modules was copied'))
    test('Windows system directory excluded', lambda:
         check(not (root_a / '$RECYCLE.BIN' / 'fake.txt').exists(), 'System folder was copied'))
    test('No temporary files left by these test runs', lambda:
         check(not any(p.name.startswith('.sync-') and p.name.endswith('.tmp')
                       for r in (root_a, root_b) for p in r.rglob('*')
                       if p.name != '.sync-deadbeef.tmp'), 'New temporary files remain'))

    run_sync('Phase 3 — Idempotence: repeat without changes')
    test('Repeated run copies zero files', lambda:
         check(sync_runs[-1]['statistics'].get('copied') == 0, 'Files copied again'))
    test('No errors reported in any phase', lambda:
         check(all(run['statistics'].get('errors') == 0 for run in sync_runs),
               'The sync tool reported copy/scanning errors'))

    report = {
        'timestamp': datetime.now().isoformat(timespec='seconds'),
        'sync_script': str(script_path), 'roots': [str(root_a), str(root_b)],
        'results': results, 'runs': sync_runs,
        'passed': sum(r['status'] == 'PASS' for r in results),
        'failed': sum(r['status'] == 'FAIL' for r in results),
        'important_limitations': [
            'Tests prove behavior for the selected cases only, not whole-drive reliability.',
            'The test suite does not delete the test directories.',
            'This is missing-file sync, not identical-content conflict resolution.',
            'A verified independent backup and a restore drill are still recommended.',
        ],
    }
    report_path = Path(__file__).with_name(f'sync_test_report_{run_id}.json')
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print('\n' + '=' * 74)
    print(f"RESULT: {report['passed']} PASSED / {report['failed']} FAILED")
    print(f'JSON report: {report_path}')
    print(f'Test data retained: {root_a} and {root_b}')
    print('=' * 74)
    return 0 if report['failed'] == 0 else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
