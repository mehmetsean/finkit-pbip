# ADR 5: Integer cents in every table

Status: accepted. Built for the loader, the CSV files that `finkit build-data` writes and the Python reference. The model tables carry the cents as int64 columns and every DAX measure sums integers (tests/test_dax_measures.py rejects division and rounding words in every expression). No display scaling is applied.

Context: money passes through CSV files, Python and DAX. Each tool rounds in its own way, so a sum can differ by a cent between them.

Options:
- Decimal numbers with a fixed number of places in the files, and `decimal.Decimal` in Python.
- Binary floating point. It cannot store most decimal fractions exactly. Check: `python3 -c "print(0.1 + 0.2 == 0.3)"` prints False.
- Integer cents in every file and column.

Decision: integer cents everywhere. Measures return cents with the format string `#,0`. A view in whole currency units is not part of the model; a report that wants one needs its own display measure.

Consequences: the loader accepts an amount only through an integer pattern with a digit cap, so Python integer arithmetic stays exact and `int()` never sees a huge text (see INT_RE in src/finkit/io.py and the cents tests in tests/test_io.py). A source file in dollars needs a conversion before it is read; there is no dollar mode. The Python reference sums integers. The DAX measures sum integers. That they agree to the cent with the Python reference is not checked, because no engine has run them; `finkit compare` is the check once someone has.
