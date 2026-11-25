"""Planted defects and the layers that catch them."""

import csv
import json
import shutil
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from finkit.contract import check_contract
from finkit.files import check_folder
from finkit.refout import REFERENCE_FILES, run_reference
from finkit.tmdlread import read_model

LAYERS = ("files", "parse", "contract", "numbers")
BASELINE = ("files", "parse")
PER_CLASS = 5
CLASSES = (
    "syntax error",
    "BOM",
    "relationship direction or cardinality",
    "missing relationship",
    "account mapped to the wrong line",
    "sign flip in the bridge",
    "aging bucket boundary",
    "renamed or deleted measure",
    "changed DAX expression",
)
DEFINITION = "definition/"
TABLES = DEFINITION + "tables/"
RELATIONSHIPS = DEFINITION + "relationships.tmdl"
MAP_FILE = "statement_map.csv"
BRIDGE_FILE = "bridge.csv"


class PatchError(ValueError):
    pass


@dataclass(frozen=True)
class Patch:
    area: str
    path: str
    old: str
    new: str


@dataclass(frozen=True)
class Mutant:
    mutant_id: str
    kind: str
    patch: Patch


@dataclass(frozen=True)
class Outcome:
    mutant_id: str
    kind: str
    layer: str | None
    detail: str

    @property
    def baseline_caught(self) -> bool:
        return self.layer in BASELINE

    @property
    def pipeline_caught(self) -> bool:
        return self.layer is not None


def apply_patch(root: Path, patch: Patch) -> None:
    path = root / patch.path
    if not patch.old:
        raise PatchError(f"{patch.path}: the text to replace is empty")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise PatchError(f"{patch.path}: could not read the file ({e})") from None
    found = text.count(patch.old)
    if found != 1:
        raise PatchError(
            f"{patch.path}: expected the text once, found it {found} times"
        )
    path.write_text(text.replace(patch.old, patch.new), encoding="utf-8", newline="")


def _model(kind: str, number: int, path: str, old: str, new: str) -> Mutant:
    return Mutant(f"{kind}-{number}", kind, Patch("model", path, old, new))


def _mapping(kind: str, number: int, path: str, old: str, new: str) -> Mutant:
    return Mutant(f"{kind}-{number}", kind, Patch("mapping", path, old, new))


def _relation(name: str, start: str, end: str) -> str:
    return f"relationship {name}\n\tfromColumn: {start}\n\ttoColumn: {end}\n"


def _over_90(table: str, label: str) -> str:
    return (
        f"\tmeasure '{label} Over 90' =\n\t\t\tVAR AsOf = [As Of Date]\n"
        f"\t\t\tRETURN\n\t\t\tCALCULATE(\n\t\t\t    SUM({table}[open_cents]),\n"
        f"\t\t\t    REMOVEFILTERS(DimDate),\n"
        f"\t\t\t    {table}[due_date] < AsOf - 90\n\t\t\t) + 0\n"
        "\t\tformatString: #,0\n\n"
    )


GL_ACCOUNT = _relation(
    "FactGL_account_id_DimAccount_account_id",
    "FactGL.account_id",
    "DimAccount.account_id",
)
GL_DATE = _relation(
    "FactGL_posting_date_DimDate_date", "FactGL.posting_date", "DimDate.date"
)
BUDGET_ACCOUNT = _relation(
    "FactBudget_account_id_DimAccount_account_id",
    "FactBudget.account_id",
    "DimAccount.account_id",
)
AR_PARTY = _relation(
    "FactAROpen_party_id_DimCustomer_customer_id",
    "FactAROpen.party_id",
    "DimCustomer.customer_id",
)
AP_PARTY = _relation(
    "FactAPOpen_party_id_DimVendor_vendor_id",
    "FactAPOpen.party_id",
    "DimVendor.vendor_id",
)
BOTH = "\tcrossFilteringBehavior: bothDirections\n"
MANY = "\ttoCardinality: many\n"


def catalogue() -> tuple[Mutant, ...]:
    ar = TABLES + "FactAROpen.tmdl"
    ap = TABLES + "FactAPOpen.tmdl"
    dsl = TABLES + "DimStatementLine.tmdl"
    gl = TABLES + "FactGL.tmdl"
    syntax = [
        (
            RELATIONSHIPS,
            "\tfromColumn: FactGL.account_id",
            "\tfromColumn FactGL.account_id",
        ),
        (gl, "table FactGL\n", "tabel FactGL\n"),
        (ar, "\tcolumn invoice_id\n", "\tcolum invoice_id\n"),
        (
            DEFINITION + "expressions.tmdl",
            "expression DataFolder",
            "expresion DataFolder",
        ),
        (DEFINITION + "model.tmdl", "model Model\n", "modle Model\n"),
    ]
    bom = [
        (DEFINITION + "model.tmdl", "model Model\n"),
        (gl, "table FactGL\n"),
        (TABLES + "DimAccount.tmdl", "table DimAccount\n"),
        (RELATIONSHIPS, "relationship FactGL_account_id_DimAccount_account_id\n"),
        (DEFINITION + "expressions.tmdl", "expression DataFolder"),
    ]
    relation = [
        (GL_ACCOUNT, BOTH),
        (BUDGET_ACCOUNT, BOTH),
        (AR_PARTY, BOTH),
        (GL_DATE, MANY),
        (AP_PARTY, MANY),
    ]
    missing = [GL_ACCOUNT, GL_DATE, BUDGET_ACCOUNT, AR_PARTY, AP_PARTY]
    wrong_line = [
        ("6100,PL,OPERATING_EXPENSE", "6100,PL,COST_OF_GOODS"),
        ("5100,PL,COST_OF_GOODS", "5100,PL,OPERATING_EXPENSE"),
        ("5000,PL,COST_OF_GOODS", "5000,PL,OPERATING_EXPENSE"),
        ("6200,PL,OPERATING_EXPENSE", "6200,PL,COST_OF_GOODS"),
        ("6900,PL,OPERATING_EXPENSE", "6900,PL,COST_OF_GOODS"),
    ]
    signs = [
        ("GROSS_PROFIT,COST_OF_GOODS,-1", "GROSS_PROFIT,COST_OF_GOODS,1"),
        (
            "OPERATING_INCOME,OPERATING_EXPENSE,-1",
            "OPERATING_INCOME,OPERATING_EXPENSE,1",
        ),
        (
            "TOTAL_ASSETS,ACCUMULATED_DEPRECIATION,-1",
            "TOTAL_ASSETS,ACCUMULATED_DEPRECIATION,1",
        ),
        ("TOTAL_LIABILITIES,BANK_LOAN,1", "TOTAL_LIABILITIES,BANK_LOAN,-1"),
        ("TOTAL_EQUITY,CURRENT_EARNINGS,1", "TOTAL_EQUITY,CURRENT_EARNINGS,-1"),
    ]
    aging = [
        (
            ar,
            "FactAROpen[due_date] >= AsOf - 30\n",
            "FactAROpen[due_date] >= AsOf - 31\n",
        ),
        (ar, "FactAROpen[due_date] < AsOf - 30,", "FactAROpen[due_date] < AsOf - 31,"),
        (
            ap,
            "FactAPOpen[due_date] >= AsOf - 30\n",
            "FactAPOpen[due_date] >= AsOf - 31\n",
        ),
        (ap, "FactAPOpen[due_date] < AsOf - 60,", "FactAPOpen[due_date] < AsOf - 61,"),
        (
            ar,
            "FactAROpen[due_date] >= AsOf - 90\n",
            "FactAROpen[due_date] >= AsOf - 91\n",
        ),
    ]
    renamed = [
        (ar, "measure 'AR Current' =", "measure 'AR Now' ="),
        (dsl, "measure Variance =", "measure 'Variance Amount' ="),
        (dsl, "measure YTD =", "measure 'Year To Date' ="),
        (ar, _over_90("FactAROpen", "AR"), ""),
        (ap, _over_90("FactAPOpen", "AP"), ""),
    ]
    changed = [
        (ar, "FactAROpen[due_date] >= AsOf\n", "FactAROpen[due_date] > AsOf\n"),
        (dsl, "[Actual] - [Budget]", "[Budget] - [Actual]"),
        (dsl, '= "PL", [Statement Amount])', '= "BS", [Statement Amount])'),
        (
            gl,
            "CALCULATE(MAX(FactGL[posting_date])",
            "CALCULATE(MIN(FactGL[posting_date])",
        ),
        (gl, '= "DEBIT", 1, -1)', '= "CREDIT", 1, -1)'),
    ]
    found: list[Mutant] = []
    for n, (path, old, new) in enumerate(syntax, 1):
        found.append(_model("syntax error", n, path, old, new))
    for n, (path, first) in enumerate(bom, 1):
        found.append(_model("BOM", n, path, first, "﻿" + first))
    for n, (block, line) in enumerate(relation, 1):
        kind = "relationship direction or cardinality"
        found.append(_model(kind, n, RELATIONSHIPS, block, block + line))
    for n, block in enumerate(missing, 1):
        found.append(_model("missing relationship", n, RELATIONSHIPS, block + "\n", ""))
    for n, (old, new) in enumerate(wrong_line, 1):
        found.append(
            _mapping("account mapped to the wrong line", n, MAP_FILE, old, new)
        )
    for n, (old, new) in enumerate(signs, 1):
        found.append(_mapping("sign flip in the bridge", n, BRIDGE_FILE, old, new))
    for n, (path, old, new) in enumerate(aging, 1):
        found.append(_model("aging bucket boundary", n, path, old, new))
    for n, (path, old, new) in enumerate(renamed, 1):
        found.append(_model("renamed or deleted measure", n, path, old, new))
    for n, (path, old, new) in enumerate(changed, 1):
        found.append(_model("changed DAX expression", n, path, old, new))
    return tuple(found)


def _read_rows(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.reader(f))[1:]


def numbers_problem(
    source: Path,
    mapping: Path,
    golden: Path,
    out: Path,
) -> str | None:
    try:
        results = run_reference(
            source,
            mapping / MAP_FILE,
            mapping / "layout.csv",
            mapping / BRIDGE_FILE,
            out,
        )
    except ValueError as e:
        return f"reference refused: {e}"
    failed = [r.name for r in results if r.status == "FAIL"]
    if failed:
        return f"identity failed: {failed[0]}"
    files = json.loads(golden.read_text(encoding="utf-8"))["files"]
    for name in REFERENCE_FILES:
        if _read_rows(out / name) != files[name]["rows"]:
            return f"{name} differs from the golden file"
    return None


def run_mutant(
    mutant: Mutant,
    model: Path,
    mapping: Path,
    contract: Path,
    source: Path,
    golden: Path,
    work: Path,
) -> Outcome:
    folder = work / mutant.mutant_id.replace(" ", "_")
    model_copy = folder / "model"
    mapping_copy = folder / "mapping"
    shutil.copytree(model, model_copy)
    shutil.copytree(mapping, mapping_copy)
    apply_patch(
        model_copy if mutant.patch.area == "model" else mapping_copy, mutant.patch
    )
    problems = check_folder(model_copy)
    if problems:
        return Outcome(mutant.mutant_id, mutant.kind, "files", problems[0].message)
    definition = model_copy / "definition"
    try:
        read_model(definition)
    except ValueError as e:
        return Outcome(mutant.mutant_id, mutant.kind, "parse", str(e))
    try:
        found = check_contract(definition, contract)
    except ValueError as e:
        return Outcome(mutant.mutant_id, mutant.kind, "contract", str(e))
    if found:
        joined = "; ".join(found)
        return Outcome(mutant.mutant_id, mutant.kind, "contract", joined)
    if mutant.patch.area == "mapping":
        text = numbers_problem(source, mapping_copy, golden, folder / "out")
        if text is not None:
            return Outcome(mutant.mutant_id, mutant.kind, "numbers", text)
    return Outcome(mutant.mutant_id, mutant.kind, None, "not caught")


def summarize(outcomes: list[Outcome]) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for kind in CLASSES:
        mine = [o for o in outcomes if o.kind == kind]
        layers = Counter(o.layer or "none" for o in mine)
        result[kind] = {
            "total": len(mine),
            "baseline": sum(o.baseline_caught for o in mine),
            "pipeline": sum(o.pipeline_caught for o in mine),
            "layers": {x: layers[x] for x in (*LAYERS, "none") if layers[x]},
        }
    return result


def results_text(outcomes: list[Outcome]) -> str:
    data = {
        "mutants": len(outcomes),
        "baseline": sum(o.baseline_caught for o in outcomes),
        "pipeline": sum(o.pipeline_caught for o in outcomes),
        "classes": summarize(outcomes),
        "each": [[o.mutant_id, o.layer or "none", o.detail] for o in outcomes],
    }
    return json.dumps(data, indent=1) + "\n"
