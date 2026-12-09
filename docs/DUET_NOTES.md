# Duet notes

One dated line per judgment call made while working on this repo.

- 2026-12-09: The default branch is feat/spike-scaffold, an old scaffold branch, so Dependabot reads its config there and opens no pull requests against main. Changing the default branch to main is a repo setting, so it was left for the owner.
- 2026-12-09: No Dependabot pull request was open, so there was nothing to review there.
- 2026-12-09: README and docs/limits.md said the TMDL round trip never ran on Linux x64 and only runs once the repo is public. The repo is public and the tmdl job passed on main, so #20 corrects those lines.
- 2026-12-09: benchtext.py was the module with the lowest coverage (96 percent), so #21 adds tests for its three untested problem messages.
- 2026-12-09: Every command in the README was checked against cli.py, the scripts and the pinned synthbiz CLI, and matched, so no readme-fix branch was opened. pip install was not run here.
- 2026-12-09: No CI badge in the README: test_readme_opens_with_problem_measured_and_result needs the three blocks after the title to be Problem, What was measured and Result, so a badge line there fails it (seen in CI on #22, then taken out).
- 2026-12-09: Added SECURITY.md (private advisory, latest main only) and CONTRIBUTING.md to match the other repos. LICENSE is unchanged.
- 2026-12-09: Coverage on main was 99.85 percent (CI log of the run for f6fe33f). Besides benchtext.py, which PR #21 covers, the only missed lines were the `if __name__ == "__main__"` lines of cli.py and reportview.py, so tests/test_duet_extra.py runs both modules as scripts with runpy, the way `python -m finkit.reportview` in the README runs them.
- 2026-12-09: No speed change: the finkit command and most tests import duckdb, which this machine does not have and the work rules did not allow installing, so nothing on the main path could be timed here.
