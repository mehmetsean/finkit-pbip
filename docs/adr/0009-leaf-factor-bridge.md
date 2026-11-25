# ADR 9: A flat table of leaf factors for the statement walk

Status: accepted. Built: `leaf_factors` in src/finkit/layout.py, BridgeLeaf.csv from `finkit build-data` and the BridgeLeaf table in the model.

Context: Statement Amount must give every subtotal from the layout data, at any depth. A DAX measure cannot call itself, and BridgeStatementLine holds only direct edges (a parent, a child and a sign).

Options:
- One measure per statement line: rejected in docs/adr/0002-data-driven-statement-layout.md.
- One measure that unrolls the bridge to a fixed number of levels. The text is simple, but a layout deeper than the unrolled levels gives a wrong subtotal without an error. The shipped layout already has six levels from TOTAL_LIABILITIES_AND_EQUITY to REVENUE.
- A flat table with one row for each line and each leaf line under it, with a signed factor, written by `finkit build-data` from the same graph that the Python reference reads. One measure sums factor times the leaf amount.

Decision: the third option. The factor of a pair is the sum, over all paths from the line down to the leaf, of the product of the edge signs. A leaf with factor 0 is left out. A leaf line lists itself with factor 1.

Consequences:
- A line on the balance sheet sums balances of its leaves and a line on the P&L sums period activity. A P&L line cannot have a balance sheet child (the layout check rejects it), so every leaf under a balance sheet line is summed as a balance, which equals the running total of a P&L subtotal because the sum is linear. tests/test_leaf_factors.py checks that the factors rebuild `evaluate` for every line and period on random layouts, and has hand-derived factors for the shipped layout and for a shared child.
- The table has at most lines times leaves rows. A hand edit of BridgeLeaf.csv can drift from bridge.csv; `finkit build-data` writes both from the same graph.
- The measures were not run on an engine, so that the DAX walk gives the same numbers is not verified. `finkit compare` is the check once someone has run the queries.
