# Model hygiene with the Best Practice Analyzer (manual)

The Best Practice Analyzer reads a semantic model and a rule file and lists rule breaks, such as missing descriptions or visible key columns. Other people write the rule files.

CI does not run it. The reasons are in docs/adr/0010-best-practice-rules-manual.md:
- The command line tool's terms for CI use are not confirmed here. Check the vendor documentation (https://docs.tabulareditor.com) before using it in CI.
- The license of the public rule file is not confirmed here, so the file is not copied.

A user can follow this guide on their own machine with their own install. No analyzer result is claimed for this model.

## Run it yourself

1. Install Tabular Editor on your own machine and accept its terms.
2. Get a rule file whose license you have read. Save it on your machine, outside this repo.
3. In Tabular Editor, open the folder `model/FinKit.SemanticModel`, then run the Best Practice Analyzer from its Tools menu (menu names can differ by version). Load your rule file there.
4. Read each finding. Some rules suit a different kind of model, so you decide which apply.
5. Do not save the model from Tabular Editor, because it rewrites the files. `finkit check model/FinKit.SemanticModel --contract contract` fails on a form it does not know.

## What CI checks instead

- The file rules and the contract with `finkit check model/FinKit.SemanticModel --contract contract`, which also checks the DAX snapshot. The workflow runs this as its own step.
- The strict TMDL reader and the contract tests in pytest.
- The accounting identities in the reference tests.
- The TMDL serializer round trip in `scripts/tmdl_check.sh`, which the tmdl job in the workflow runs when it is enabled (see ci.yml).

These checks show that the files parse and match the contract. They do not show that the model follows any analyzer rule.
