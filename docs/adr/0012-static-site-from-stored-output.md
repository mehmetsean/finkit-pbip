# ADR 0012: Static site from stored reference output

Status: accepted.

## Context

The site shows reference numbers with the measure, DAX text, Python function and identity checks behind each one. A visitor may also run the Python reference on their own ledger.

## Options

- A page app that computes everything in the browser.
- Pages generated in Python from the stored output in tests/golden (chosen).
- A server that runs the reference.

## Decision

Generate the pages in Python from the stored output. The numbers are plain table cells, so tests/test_site.py can read each one back and compare it with the stored file, and the pages are readable without a script. Only the local check page has a script. It loads Pyodide from a CDN after a button press, with a pinned version and an integrity hash, and runs `src/finkit/localcheck.py` on the files the visitor picks. A server is not used because it would receive the visitor's files.

## Consequences

- The pages show Python reference output, not DAX results. The DAX has not been run on an engine.
- Pyodide is a third-party download at run time. It is listed in THIRD_PARTY_NOTICES.md. The integrity hash covers the loader script; the runtime files it fetches next are not hashed by this page.
- The local check runs on the main thread of the tab. A large ledger freezes the tab until it finishes.
- A new module needed by the local check must be added to the bundle list in `src/finkit/sitelocal.py`; tests/test_site.py runs the bundle alone and fails if one is missing.
