# ADR 6: Natural sign and cumulative balance sheet

Status: accepted. Built in the Python reference and written the same way in the DAX measures (not run on an engine).

Context: a statement line is a sum of accounts, and a subtotal is a signed sum of lines. Debit minus credit gives assets a positive sign and revenue a negative one. A balance sheet line is a balance at a date, a P&L line is the activity of a period, and the reference assumes the journal has no closing entries.

Options for the sign of a leaf line:
- Debit minus credit for every account. The sums are simple, but revenue, liabilities and equity are negative and every bridge edge needs a sign that depends on the account type.
- Natural sign: debit minus credit for a DEBIT-normal account, credit minus debit for a CREDIT-normal account. Lines read as people read statements, and the bridge sign says only whether a child is added or subtracted.

Options for the balance sheet:
- Period activity for every line. A balance sheet line would then show movement, not a balance.
- Cumulative balance at the end of each period for BS lines, activity for PL lines. A BS subtotal that has a PL child (CURRENT_EARNINGS from NET_INCOME) adds the running total of the child, so net income to date is the equity line without a closing entry.

Decision: natural sign, and cumulative balances for BS lines with the running total of a PL child. The periods are the periods present in the journal. A month without postings is not listed, and the running total carries over it.

Consequences: a contra account such as accumulated depreciation is positive and enters TOTAL_ASSETS with sign -1. Mixed normal balances inside one line are the user's choice and are summed by natural sign. A PL line cannot have a BS child, because it would mix an activity with a balance, and the layout check rejects it. The balance equation (assets equal liabilities plus equity plus current earnings) is computed from account types, not from the layout, so a wrong bridge shows as a failed identity. The identity "net income equals the change in retained earnings after close" is not built. The reference assumes the journal has no closing entries, so current earnings are cumulative net income. The DAX measures use the same convention: the helper Leaf Activity multiplies debit minus credit by 1 for a DEBIT account and by -1 for a CREDIT account, and Statement Amount takes Leaf Balance (cumulative to the last date) for a BS line and Leaf Activity for a PL line. A PL leaf under a BS line is summed as a balance, which equals the running total of the PL subtotal because the sum is linear (tests/test_leaf_factors.py compares this with `evaluate` on random layouts).
