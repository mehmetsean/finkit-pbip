# Model hygiene with the Best Practice Analyzer (manual)

The Best Practice Analyzer reads a semantic model and a rule file and lists rule breaks, such as missing descriptions or visible key columns. Other people write the rule files.

CI does not run it. The reasons are in docs/adr/0010-best-practice-rules-manual.md:
- The command line tool is in limited public preview, needs an account and a download behind an EULA, and we could not confirm the CI terms.
- The public rule file has no license text that we found, so this repo does not copy it.
- This project opens no new accounts for a check.

No analyzer result is claimed for this model.

## Run it yourself

1. Install Tabular Editor on your own machine and accept its terms.
2. Get a rule file whose license you have read. Save it on your machine, outside this repo.
3. In Tabular Editor choose File, Open, From Folder, and pick `model/FinKit.SemanticModel`.
4. Open the Best Practice Analyzer from the Tools menu, load your rule file and run it.
5. Read each finding. Some rules suit a different kind of model, so you decide which apply.
6. Do not save the model from Tabular Editor. It can write the files in a different form, and `finkit check model/FinKit.SemanticModel --contract contract` fails on a form it does not know.

## What CI checks instead

- The file rules and the contract with `finkit check model/FinKit.SemanticModel --contract contract`, which also checks the DAX snapshot. The workflow runs this as its own step.
- The strict TMDL reader and the contract tests in pytest.
- The accounting identities in the reference tests.
- The TMDL serializer round trip in `scripts/tmdl_check.sh`, which the workflow runs only for a public repo.

These checks show that the files parse and match the contract. They do not show that the model follows any analyzer rule.
