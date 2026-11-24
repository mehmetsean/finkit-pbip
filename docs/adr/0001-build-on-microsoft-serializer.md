# ADR 1: Build on the Microsoft serializer, no own parser

Status: accepted.

Context: models are stored as TMDL text. A parser is needed to know that the text is valid.

Options:
- Write a parser or linter in this repo. It is a lot of work and it would need to follow every format change.
- Use the Microsoft TMDL serializer from the Analysis Services NuGet package.

Decision: use the serializer through tools/tmdlcheck. Its first run on Linux is in docs/spike.md.

Consequences: the check needs the .NET SDK. A format change by Microsoft arrives with a package update.
