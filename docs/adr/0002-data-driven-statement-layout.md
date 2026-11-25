# ADR 2: Data-driven statement layout

Status: accepted. The account map, the layout graph (mapping/layout.csv and mapping/bridge.csv) and the Python side that reads them are built. The DAX side is built as text: the measure Statement Amount reads the layout through the BridgeLeaf table (docs/adr/0009-leaf-factor-bridge.md). It has not been run on an engine.

Context: statements need subtotals and signs. One measure per line would repeat logic in DAX and in Python.

Options:
- One DAX measure per statement line.
- A layout stored as data (account map and a bridge of lines and subtotals), read by one generic measure and by the Python reference.

Decision: the second option. Most of the finance logic lives in data that both sides read.

Consequences: the layout is a graph. It is checked for cycles, orphan lines and the other errors listed in docs/mapping.md, with a test for each.
