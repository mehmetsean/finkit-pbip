# ADR 2: Data-driven statement layout

Status: accepted. Not built yet.

Context: statements need subtotals and signs. One measure per line would repeat logic in DAX and in Python.

Options:
- One DAX measure per statement line.
- A layout stored as data (account map and a bridge of lines and subtotals), read by one generic measure and by the Python reference.

Decision: the second option. Most of the finance logic lives in data that both sides read.

Consequences: the layout is planned to be a graph. It is planned to be checked for cycles and orphan lines.
