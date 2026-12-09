# Duet notes

One dated line per judgment call made while working on this repo.

- 2026-12-09: The default branch is feat/spike-scaffold, an old scaffold branch, so Dependabot reads its config there and opens no pull requests against main. Changing the default branch to main is a repo setting, so it was left for the owner.
- 2026-12-09: No Dependabot pull request was open, so there was nothing to review there.
- 2026-12-09: README and docs/limits.md said the TMDL round trip never ran on Linux x64 and only runs once the repo is public. The repo is public and the tmdl job passed on main, so #20 corrects those lines.
- 2026-12-09: benchtext.py was the module with the lowest coverage (96 percent), so #21 adds tests for its three untested problem messages.
- 2026-12-09: Every command in the README was checked against cli.py, the scripts and the pinned synthbiz CLI, and matched, so no readme-fix branch was opened. pip install was not run here.
- 2026-12-09: Added a CI badge under the README title. No test reads the first lines of the README, and the badge line has no number for the README number check.
- 2026-12-09: Added SECURITY.md (private advisory, latest main only) and CONTRIBUTING.md to match the other repos. LICENSE is unchanged.
