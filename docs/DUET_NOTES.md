# Duet notes

One dated line per judgment call made while working on this repo.

- 2026-12-09: Coverage on main was 99.85 percent (CI log of the run for f6fe33f). Besides benchtext.py, which PR #21 covers, the only missed lines were the `if __name__ == "__main__"` lines of cli.py and reportview.py, so tests/test_duet_extra.py runs both modules as scripts with runpy, the way `python -m finkit.reportview` in the README runs them.
- 2026-12-09: No speed change: the finkit command and most tests import duckdb, which this machine does not have and the work rules did not allow installing, so nothing on the main path could be timed here.
