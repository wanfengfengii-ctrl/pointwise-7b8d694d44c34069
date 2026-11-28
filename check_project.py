"""Run this project's full unittest suite from the repository root.

原回归（tests 包）与双室试听试点核验（shared_rehearsal.Pilot）在同一入口依次
执行；任一部分失败即以非零退出，保证运行清单的 verify 同时覆盖旧业务与试点。
"""
import sys
import unittest


def _summarize(result):
    for status, failed_cases in (
        ('FAIL', (test for test, _ in result.failures)),
        ('ERROR', (test for test, _ in result.errors)),
        ('UNEXPECTED_SUCCESS', result.unexpectedSuccesses),
    ):
        for test in failed_cases:
            print(f'{status} {test.id()}')


def main():
    loader = unittest.defaultTestLoader
    runner = unittest.TextTestRunner(verbosity=2)
    overall = unittest.TestResult()

    regression = loader.discover('tests', top_level_dir='.')
    if regression.countTestCases():
        regression.run(overall)
    else:
        print('No tests discovered in tests/', file=sys.stderr)

    # 试点核验：两种先后（旧帧先播 / 换单先生效）、失答核回与同号续办。
    from shared_rehearsal import Pilot
    pilot = loader.loadTestsFromTestCase(Pilot)
    pilot.run(overall)

    _summarize(overall)
    print(f'TEST SUMMARY total={overall.testsRun} failures={len(overall.failures)} '
          f'errors={len(overall.errors)} skipped={len(overall.skipped)} '
          f'expected_failures={len(overall.expectedFailures)} '
          f'unexpected_success={len(overall.unexpectedSuccesses)} '
          f'result={"PASS" if overall.wasSuccessful() and overall.testsRun > 0 else "FAIL"}')
    return 0 if overall.testsRun > 0 and overall.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
