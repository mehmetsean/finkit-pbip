# ADR 13: Role filters as checked text

Status: accepted. Built: the three role files in model/FinKit.SemanticModel/definition/roles, src/finkit/rolefilter.py, the role reader in src/finkit/tmdlread.py, the roles section of contract/model.json, the role filter hashes in contract/dax_snapshot.json and src/finkit/roleview.py. The role filters have not been run on an engine.

Context: a finance model needs row level security, for example a payables clerk who must not see receivables. A role filter is a DAX expression, and no DAX engine runs here (docs/adr/0004-dax-snapshot-gate.md). A filter that only a hash protects can change meaning without any check noticing what rows it lets through.

Options:
- Ship no roles. Nothing to check, and the model has no security layer to read.
- Allow any DAX in a filter and only hash it, as the snapshot gate does for measures. A change is seen, but nothing here can say which rows a filter keeps.
- Dynamic filters that compare a column with the signed-in user. They need an engine identity and a table of users, and neither exists here.
- Keep every filter inside a small grammar that plain Python can read and apply, and refuse everything else (chosen).

Decision: the fourth option. A filter is `FALSE()`, or terms of the form `[column] = "text"` joined only by `&&` or only by `||`, with single spaces. A column name is ASCII letters, digits and underscores and does not start with a digit. The text is one or more ASCII letters, digits and underscores. Mixing `&&` and `||` in one filter is refused, so reading a filter needs no operator precedence rule.

Consequences:
- The strict reader refuses a role file with a line other than the role line, the permission line, filter lines and blank lines, any other filter form, and a filter that names a table or column the model does not have, or a column that is not a text column. Tests: tests/test_rolefilter.py and tests/test_tmdlread_roles.py.
- A changed, added or deleted role or filter fails `finkit check --contract` until the matching contract file changes in the same change: contract/dax_snapshot.json for the text of a filter, both contract files for an added or deleted filter, and contract/model.json for a role without filters. The failure line for a changed filter says that it is not verified on an engine. Tests: tests/test_contract_roles.py.
- src/finkit/roleview.py reads the same filter text and returns the rows of the `build-data` tables that a role is expected to see. It passes a filter from the one side of an active, single direction, many to one relationship to the many side, and refuses a model with any other active relationship shape. Tests: tests/test_roleview.py, with rows written by hand, a generated ledger compared with the raw CSV files, and property tests against a naive reference written in the test.
- For two roles the reference joins the filters table by table with OR and then follows the relationships. `test_two_roles_are_joined_table_by_table_which_is_wider_than_the_row_union` in tests/test_roleview.py pins a case where that shows more rows than the two roles show apart.
- A filter on DimAccount does not reach FactAROpen, FactAPOpen, DimCustomer or DimVendor, because no relationship joins them. Each role closes the party tables it must not see with `FALSE()`. `test_reach_of_the_shipped_roles_by_hand` pins which tables each role filters, reaches through a relationship or leaves open.
- None of this is a result from an engine. What an engine does with these files (text comparison, relationships, two roles, measures under a role) is listed as unchecked in docs/limits.md, "Role filters were not run on an engine".
- A filter that needs another form (a number comparison, a function, a user name) is outside the grammar and fails the reader until the grammar, the reference and their tests grow in the same change.
- The mutation benchmark (docs/adr/0011-mutation-benchmark.md) has no role defect class. tests/test_mutants.py asserts its counts with the role files in the model.
