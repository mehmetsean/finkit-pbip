"""M query checker."""

import re
from dataclasses import dataclass

MAX_TEXT = 20_000
MAX_STEPS = 200
MAX_QUERIES = 200
NAME = r"[A-Za-z_][A-Za-z0-9_]*"
NAME_RE = re.compile(NAME)
WORD_RE = re.compile(NAME + r"(?:\." + NAME + ")*")
NUMBER_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?")
HEAD_RE = re.compile(r"\(([^()]*)\)(?: as (\w+))? => (.*)")
PARAM_RE = re.compile(f"({NAME}) as ({NAME})")
MARKS = "()[]{},=&<>+-*/"
KEYWORDS = frozenset(
    {"each", "if", "then", "else", "meta", "and", "or", "not", "null", "true", "false"}
)
TYPES = frozenset({"text", "number", "date", "table", "list", "logical", "any"})
FUNCTIONS = frozenset(
    {
        "Csv.Document",
        "File.Contents",
        "Table.PromoteHeaders",
        "Table.TransformColumnTypes",
        "Table.AddColumn",
        "Table.RemoveColumns",
        "Table.Combine",
        "Table.NestedJoin",
        "Table.ExpandTableColumn",
        "Table.UnpivotOtherColumns",
        "Table.Pivot",
        "List.Distinct",
        "List.Sort",
        "List.Sum",
        "Number.FromText",
        "Number.Mod",
        "Text.Start",
        "Text.End",
        "Duration.Days",
        "Int64.Type",
        "QuoteStyle.Csv",
        "JoinKind.LeftOuter",
    }
)
HASH_WORDS = frozenset({"#date"})


@dataclass(frozen=True)
class Query:
    name: str
    text: str


@dataclass(frozen=True)
class Token:
    kind: str
    text: str


def _shown(text: str) -> str:
    return ascii(text[:80])


def _fail(name: str, message: str) -> ValueError:
    return ValueError(f"query {_shown(name)}: {message}")


def _quoted(text: str, start: int, name: str) -> int:
    i = start + 1
    while i < len(text):
        if text[i] == '"':
            if text[i + 1 : i + 2] != '"':
                return i + 1
            i += 1
        i += 1
    raise _fail(name, "text in double quotes is not closed")


def tokens(text: str, name: str) -> list[Token]:
    found: list[Token] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c == " ":
            i += 1
        elif c == '"':
            end = _quoted(text, i, name)
            found.append(Token("text", text[i:end]))
            i = end
        elif c == "#":
            word = re.compile(r"#[a-z]+").match(text, i)
            if word is None or word.group() not in HASH_WORDS:
                raise _fail(name, f"{_shown(text[i : i + 12])} is not accepted")
            found.append(Token("hash", word.group()))
            i = word.end()
        elif c in MARKS:
            found.append(Token("mark", c))
            i += 1
        elif (word := WORD_RE.match(text, i)) is not None:
            found.append(Token("word", word.group()))
            i = word.end()
        elif (number := NUMBER_RE.match(text, i)) is not None:
            found.append(Token("number", number.group()))
            i = number.end()
        else:
            raise _fail(name, f"character {_shown(c)} is not accepted")
    return found


def _brackets(found: list[Token], name: str) -> None:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    for t in found:
        if t.kind != "mark":
            continue
        if t.text in "([{":
            stack.append(t.text)
        elif t.text in pairs:
            if not stack or stack.pop() != pairs[t.text]:
                raise _fail(name, "brackets do not match")
    if stack:
        raise _fail(name, "brackets do not match")


def _head(text: str, name: str) -> tuple[str, tuple[str, ...]]:
    if not text.startswith("("):
        return text, ()
    found = HEAD_RE.fullmatch(text)
    if found is None:
        raise _fail(name, "the function head is not (name as type, ...) => ")
    names: list[str] = []
    for part in found.group(1).split(", "):
        item = PARAM_RE.fullmatch(part)
        if item is None or item.group(2) not in TYPES:
            raise _fail(name, f"parameter {_shown(part)} is not name as type")
        if item.group(1) in names:
            raise _fail(name, f"parameter {_shown(item.group(1))} appears twice")
        names.append(item.group(1))
    if found.group(2) is not None and found.group(2) not in TYPES:
        raise _fail(name, f"return type {_shown(found.group(2))} is not accepted")
    return found.group(3), tuple(names)


def _split(found: list[Token], name: str) -> tuple[list[list[Token]], list[Token]]:
    if not found or found[0] != Token("word", "let"):
        raise _fail(name, "the text must start with let")
    steps: list[list[Token]] = [[]]
    depth = 0
    for position, t in enumerate(found[1:], start=1):
        if t.kind == "mark" and t.text in "([{":
            depth += 1
        elif t.kind == "mark" and t.text in ")]}":
            depth -= 1
        if depth == 0 and t == Token("word", "let"):
            raise _fail(name, "a second let is not accepted")
        if depth == 0 and t == Token("word", "in"):
            return steps, found[position + 1 :]
        if depth == 0 and t == Token("mark", ","):
            steps.append([])
        else:
            steps[-1].append(t)
    raise _fail(name, "the text has no in")


def _field(found: list[Token], i: int) -> bool:
    before = found[i - 1] if i > 0 else Token("none", "")
    after = found[i + 1] if i + 1 < len(found) else Token("none", "")
    if before == Token("mark", "["):
        return after.text in ("]", "=")
    return (
        before == Token("mark", ",")
        and after == Token("mark", "=")
        and _in_record(found, i)
    )


def _in_record(found: list[Token], i: int) -> bool:
    depth = 0
    for t in reversed(found[:i]):
        if t.kind != "mark" or t.text not in "()[]{}":
            continue
        if t.text in ")]}":
            depth += 1
        elif depth == 0:
            return t.text == "["
        else:
            depth -= 1
    return False


def _word(word: str, before: str, known: set[str], later: set[str]) -> str:
    if word in KEYWORDS or word in ("_", "type", "as"):
        return ""
    if word in TYPES and before in ("type", "as"):
        return ""
    if "." in word:
        if word not in FUNCTIONS:
            return f"{_shown(word)} is not an accepted function"
    elif word in known:
        return ""
    elif word in later:
        return f"{_shown(word)} is used before it is defined"
    else:
        return f"{_shown(word)} is not defined"
    return ""


def _labels(steps: list[list[Token]], name: str, taken: set[str]) -> list[str]:
    labels: list[str] = []
    for number, step in enumerate(steps, start=1):
        if (
            len(step) < 3
            or step[0].kind != "word"
            or NAME_RE.fullmatch(step[0].text) is None
            or step[0].text in KEYWORDS | {"let", "in", "type", "as"}
            or step[1] != Token("mark", "=")
        ):
            raise _fail(name, f"step {number}: expected name = expression")
        label = step[0].text
        if label in labels:
            raise _fail(name, f"step {_shown(label)} appears twice")
        if label in taken:
            raise _fail(name, f"step {_shown(label)} has the name of a shared name")
        labels.append(label)
    return labels


def check_query(query: Query, shared: frozenset[str]) -> frozenset[str]:
    name = query.name
    text = " ".join(query.text.split())
    if text == "" or len(text) > MAX_TEXT:
        raise _fail(name, f"the text must have 1 to {MAX_TEXT} characters")
    body, params = _head(text, name)
    found = tokens(body, name)
    _brackets(found, name)
    steps, after = _split(found, name)
    if len(steps) > MAX_STEPS:
        raise _fail(name, f"more than {MAX_STEPS} steps")
    labels = _labels(steps, name, set(shared))
    for p in params:
        if p in labels or p in shared:
            raise _fail(name, f"parameter {_shown(p)} has the name of a step")
    if len(after) != 1 or after[0].kind != "word":
        raise _fail(name, "after in there must be one step name")
    if after[0].text not in labels:
        raise _fail(name, f"in names {_shown(after[0].text)}, which is not a step")
    if after[0].text != labels[-1]:
        raise _fail(name, f"in names {_shown(after[0].text)}, not the last step")
    used: set[str] = set()
    for number, step in enumerate(steps):
        known = set(labels[:number]) | set(params) | set(shared)
        later = set(labels[number:])
        for i, t in enumerate(step[2:], start=2):
            if t.kind != "word" or _field(step, i):
                continue
            problem = _word(t.text, step[i - 1].text, known, later)
            if problem:
                raise _fail(name, f"step {_shown(labels[number])}: {problem}")
            if t.text in shared:
                used.add(t.text)
    return frozenset(used)


def check_queries(
    queries: tuple[Query, ...], parameters: tuple[str, ...]
) -> dict[str, frozenset[str]]:
    if len(queries) > MAX_QUERIES:
        raise ValueError(f"model: more than {MAX_QUERIES} queries")
    names = [q.name for q in queries]
    for q in queries:
        if NAME_RE.fullmatch(q.name) is None or q.name in KEYWORDS | {"_", "type"}:
            raise _fail(q.name, "the name is not accepted")
        if names.count(q.name) > 1:
            raise _fail(q.name, "appears twice")
        if q.name in parameters:
            raise _fail(q.name, "has the name of a parameter")
    shared = frozenset(names) | frozenset(parameters)
    uses = {q.name: check_query(q, shared) for q in queries}
    _circles(uses)
    return uses


def _circles(uses: dict[str, frozenset[str]]) -> None:
    done: set[str] = set()

    def visit(name: str, path: list[str]) -> None:
        if name in path:
            ring = ", ".join(_shown(x) for x in [*path[path.index(name) :], name])
            raise _fail(name, f"queries refer to each other in a circle: {ring}")
        if name in done or name not in uses:
            return
        for other in sorted(uses[name]):
            visit(other, [*path, name])
        done.add(name)

    for name in uses:
        visit(name, [])
