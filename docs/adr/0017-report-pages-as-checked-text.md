# ADR 17: Report pages as checked text

Status: accepted. Built: the folder model/FinKit.Report (PBIR text), src/finkit/pbirread.py, src/finkit/pbircontract.py, contract/report.json, model/FinKit.SemanticModel/definition.pbism, src/finkit/reportview.py and the report part of `finkit check`. The report was not opened in Power BI Desktop or the service.

Context: a report names tables, columns and measures as plain text, so a renamed measure breaks a visual without any model check failing. Power BI projects can store a report as one JSON file for each page and visual (the PBIR format). Sources, all read 2026-11-25:

- The report folder, definition.pbir, the relative `byPath` reference and the PBIR file layout: https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report
- The semantic model folder, which lists definition.pbism as a required file: https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-dataset
- The published JSON schemas: https://github.com/microsoft/json-schemas/tree/main/fabric/item/report. The files name these versions: definitionProperties 2.0.0, versionMetadata 1.0.0, report 3.3.0, pagesMetadata 1.1.0, page 2.1.0 and visualContainer 2.13.0.
- The schema of definition.pbism, semantic model definitionProperties 1.0.0: https://github.com/microsoft/json-schemas/tree/main/fabric/item/semanticModel/definitionProperties. The semantic model page above says that version 4.0 or above can hold the model as TMDL in definition/.
- The license file of that repository is the MIT license: https://github.com/microsoft/json-schemas/blob/main/LICENSE

Options:

- Add no report. Nothing to check, and the model has no page a reader can look at as text.
- Copy the schemas into the repo and validate the files with a schema library. The license allows copying. It adds a dependency and many files, a schema accepts far more forms than this report uses, and a schema cannot say whether a named measure is in the model.
- Write a strict reader that accepts only the forms this report uses, and check every name against the model (chosen). No schema is copied.

Decision: the third option. The report has three pages: Statements, Aging and Line detail, a drillthrough page for one statement line. It uses the visual types `tableEx`, `clusteredColumnChart` and `slicer`. Every visual has a title and alt text, and the tab order counts from the top left. The page title is the `displayName` of the page. definition.pbir points to `../FinKit.SemanticModel`.

Left out:

- A slicer on the MetricSelector field parameter. The pages read above do not state how PBIR stores a field parameter in a visual. The schema has a `fieldParameters` entry for a query role, with no example of what Power BI writes there. The reader refuses every visual that names a field parameter or calculation group table.
- A bookmark. The bookmark schema asks for a version text and a captured state, and the pages read above do not state the values to write.
- A text box title on the canvas and any theme file. `themeCollection` is empty.

Consequences:

- With `--contract` or `--report`, `finkit check` reads the report, fails on a table, column or measure that the model does not have or hides, and with `--contract` compares the pages, visuals, positions, titles, alt text and field bindings with contract/report.json. Without both options it prints `report: not checked`, so a report saved in a form the reader refuses does not stop the model file check. Every report failure message says that the report was not opened, and a cut difference line still ends with those words. Tests: tests/test_pbirread.py and tests/test_pbircontract.py.
- A form that Power BI writes and the reader does not know (a sort, a filter on a visual, formatting) is refused until the reader and its tests grow in the same change. A file saved by Power BI Desktop is not expected to pass as it is.
- The names `tableEx`, `clusteredColumnChart`, `slicer`, `Values`, `Category` and `Y` are free text in the schemas, so nothing here shows that they are right.
- definition.pbism holds the two required keys of its schema. The reader pins it. No program of Microsoft has read it here.
- No check in this repo validates the files against the published schemas.

What is not checked is listed in docs/limits.md, "The report was not opened in Power BI". Forms and rules: docs/mapping.md, "Report".
