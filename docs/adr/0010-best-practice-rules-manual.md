# ADR 10: Model hygiene rules are a manual step

Status: accepted. Built: docs/best-practice-rules.md and tests/test_best_practice_docs.py.

Context: the Best Practice Analyzer checks a semantic model against a rule file, for example for missing descriptions or unhidden keys. One way to run it from a command line is the Tabular Editor command line tool.

Options:
- Run the Tabular Editor command line tool in CI. Its terms for CI use are not confirmed here. Check the vendor documentation (https://docs.tabulareditor.com) before using it in CI.
- Ship the public rule file in this repo. Its license is not confirmed here, so the file is not copied.
- Write our own hygiene rules. This repeats a tool that already exists, and the contract layer already pins names, types and formats.
- Document the manual steps and run no hygiene analyzer in CI (chosen).

Decision: the fourth option. A user can follow docs/best-practice-rules.md on their own machine with their own install.

Consequences:
- No README or spec text says that the analyzer runs here, and no result is claimed.
- CI checks the TMDL round trip (when the tmdl job is enabled, see ci.yml), the strict reader, the contract and the DAX snapshot (`finkit check --contract`) and the accounting identities.
- tests/test_best_practice_docs.py checks that the test job in ci.yml has the contract step, that the tmdl job has its enabling condition, that no analyzer step is in ci.yml, and that no README or docs line (except the manual guide) claims an analyzer run in CI without a negation. It does not check the analyzer itself.
- The decision can be reopened if the terms of use for CI are confirmed.
