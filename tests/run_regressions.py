"""Repeatable local release checks with an explicit, non-AI test selection."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / 'tests'
POLICY_EXCLUSIONS = {
    'test_v2.Safety.test_ai_cannot_invent_evidence',
    'test_v2.Safety.test_ai_failure_does_not_abort',
    'test_v2.Safety.test_remote_ai_is_prohibited',
}
BROWSER_TESTS = (
    'bank_delete', 'filter_cascade', 'stabilization', 'ui_update', 'ui_overhaul',
    'v45_improvements', 'split_ui', 'study_ui_opt', 'records_safety', 'learning',
    'publish_reviewed',
)


def flatten(tests):
    for test in tests:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test


def units(verbose):
    suite = unittest.defaultTestLoader.discover(str(TESTS), pattern='test_v*.py')
    choices = list(flatten(suite))
    allowed = [t for t in choices if t.id() not in POLICY_EXCLUSIONS]
    excluded = [t.id() for t in choices if t.id() in POLICY_EXCLUSIONS]
    print('Policy exclusions:', ', '.join(excluded), flush=True)
    result = unittest.TextTestRunner(verbosity=2 if verbose else 1).run(unittest.TestSuite(allowed))
    print('Python tests:', result.testsRun, 'skipped:', len(result.skipped),
          'failure:', len(result.failures), 'error:', len(result.errors), flush=True)
    return result.wasSuccessful()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', action='store_true', help='Run isolated Chrome regressions')
    parser.add_argument('--delivery', type=Path, help='Read existing local delivery ZIPs')
    parser.add_argument('--old-app', type=Path, help='Test an upgrade from a trusted earlier app copy')
    parser.add_argument('--all-banks', action='store_true', help='Full offline backup in temporary profiles')
    parser.add_argument('--only', choices=['unit', 'node', 'browser', 'delivery'])
    parser.add_argument('-v', '--verbose', action='store_true')
    args = parser.parse_args(argv)
    if (args.old_app or args.all_banks or args.only == 'delivery') and not args.delivery:
        parser.error('A delivery directory is required for this check.')
    if args.delivery and not args.delivery.is_dir():
        parser.error('Delivery directory not found')
    if args.delivery:
        args.delivery = args.delivery.resolve()
    if args.old_app:
        args.old_app = args.old_app.resolve()
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    os.environ.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1')
    sys.dont_write_bytecode = True
    failures = []
    started = time.monotonic()
    checks = []

    def check(name, *command, timeout=360):
        checks.append(name)
        print(f'>>> {name}', flush=True)
        try:
            result = subprocess.run(command, timeout=timeout)
            if result.returncode:
                failures.append(name)
        except (subprocess.TimeoutExpired, OSError) as exc:
            print(str(exc), file=sys.stderr)
            failures.append(name)

    def browser(name, *params, timeout=360):
        check(name, sys.executable, '-B', '-u', TESTS / f'browser_{name}.py', *params, timeout=timeout)

    if args.only in (None, 'unit') and not units(args.verbose):
        failures.append('unit')
    if args.only in (None, 'node'):
        check('flows', 'node', TESTS / 'flows.mjs')
    if args.only == 'browser' or (args.only is None and args.browser):
        for name in BROWSER_TESTS:
            browser(name)
        if not args.delivery:
            browser('media')
    if args.only in (None, 'delivery') and args.delivery:
        folder = args.delivery
        check('identity', sys.executable, '-B', TESTS / 'check_delivery_identity.py', folder)
        browser('media', '--delivery', folder)
        browser('restore_links', folder)
        browser('v44_practical', folder / '실기-31회차-개별/v44-practical-2025-round1-full18.zip',
                '--expected-count', '18')
        if args.old_app:
            browser('upgrade', args.old_app, folder)
        if args.all_banks:
            browser('all_delivery', folder, timeout=1200)
    print(f'Finished in {time.monotonic() - started:.1f}s. External checks: {len(checks)}. '
          f'Failures: {", ".join(failures) if failures else "none"}', flush=True)
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
