# Design

Status: scaffold. Only the file checks and the TMDL round trip exist. The rest is planned, see docs/spec.md.

## Problem
Text-only finance models need checks that cover both syntax and finance meaning.

## Constraints
- All checks are planned to run on a Linux machine with free tools.
- Power BI Desktop and a DAX engine are not available in CI.
- No own TMDL parser or DAX engine.

## Options
See docs/spec.md, "Design options and choice", and docs/adr/.

## Chosen design
Layers, each with its own check: files (built), parse and round trip (built), hygiene, contract, numbers (planned). The Python core is planned to be pure functions over typed frozen dataclasses. File reading and the command line sit outside it.

## Complexity
Planned core algorithms and their cost are in docs/spec.md, "Complexity". The built file check reads each file once, so its cost grows with the number of files and bytes.
