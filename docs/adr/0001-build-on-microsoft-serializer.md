# ADR 1: Build on the Microsoft serializer, no own parser

Status: accepted.

Context: models are stored as TMDL text. A parser is needed to know that the text is valid.

Options:
- Write a parser or linter in this repo. Writing a parser is outside the scope of this repo.
- Use the Microsoft TMDL serializer from the Analysis Services NuGet package.

Decision: use the serializer through tools/tmdlcheck. Its first run on Linux is in docs/spike.md.

Consequences: the check needs the .NET SDK. A package update is needed to follow a format change.
