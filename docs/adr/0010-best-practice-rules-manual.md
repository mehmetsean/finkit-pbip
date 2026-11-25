# ADR 10: Model hygiene rules are a manual step

Status: accepted. Built: docs/best-practice-rules.md and tests/test_best_practice_docs.py.

Context: the Best Practice Analyzer checks a semantic model against a rule file, for example for missing descriptions or unhidden keys. The usual way to run it from a command line is the Tabular Editor command line tool.

Options:
- Run the Tabular Editor command line tool in CI. It is in limited public preview, needs an account and a download behind an EULA, and we could not confirm that the EULA allows use in CI.
- Ship the public rule file in this repo. We found no license text for it, so it is not copied here.
- Write our own hygiene rules. This repeats a tool that already exists, and the contract layer already pins names, types and formats.
- Document the manual steps and run no hygiene analyzer in CI (chosen).

Decision: the fourth option. This project opens no new accounts for a check, so docs/best-practice-rules.md lists the steps a user can follow on their own machine with their own install.

Consequences:
- No README or spec text says that the analyzer runs here, and no result is claimed.
- CI checks the TMDL round trip, the strict reader, the contract and the DAX snapshot (`finkit check --contract`) and the accounting identities.
- tests/test_best_practice_docs.py fails if ci.yml loses the contract step or if the README says an analyzer run happens in CI.
- The decision can be reopened if the terms of use for CI become clear.
