"""DAX query files."""

from dataclasses import dataclass

COLUMNS = ("measure", "key", "period", "value")

LINE_ALL = "line_all"
LINE_PL = "line_pl"
PERIOD = "period"
AGING_AR = "aging_ar"
AGING_AP = "aging_ap"


@dataclass(frozen=True)
class Query:
    measure: str
    kind: str

    @property
    def stem(self) -> str:
        return self.measure.lower().replace(" ", "_")


BUCKETS = ("Current", "1 to 30", "31 to 60", "61 to 90", "Over 90")

QUERIES = (
    Query("Statement Amount", LINE_ALL),
    Query("YTD", LINE_ALL),
    Query("Prior Year", LINE_ALL),
    Query("Actual", LINE_PL),
    Query("Budget", LINE_PL),
    Query("Variance", LINE_PL),
    Query("Variance Percent", LINE_PL),
    Query("Balance Check", PERIOD),
    Query("Cash Flow Net Change", PERIOD),
    Query("Cash Tie Check", PERIOD),
    *(Query(f"AR {b}", AGING_AR) for b in BUCKETS),
    *(Query(f"AP {b}", AGING_AP) for b in BUCKETS),
)

JOURNAL_PERIODS = "FILTER(VALUES(DimDate[period]), CALCULATE(COUNTROWS(FactGL)) > 0)"

BUDGET_PERIODS = (
    "FILTER(\n"
    "                VALUES(DimDate[period]),\n"
    "                CALCULATE(COUNTROWS(FactGL))\n"
    "                    + CALCULATE(\n"
    '                        COUNTROWS(FactBudget), DimAccount[statement] = "PL"\n'
    "                    ) > 0\n"
    "            )"
)

LINE_TEMPLATE = """EVALUATE
SELECTCOLUMNS(
    ADDCOLUMNS(
        CROSSJOIN(
            {lines},
            {periods}
        ),
        "value", [{measure}]
    ),
    "measure", "{measure}",
    "key", DimStatementLine[line_id],
    "period", DimDate[period],
    "value", [value]
)
"""

PERIOD_TEMPLATE = """EVALUATE
SELECTCOLUMNS(
    ADDCOLUMNS(
        {periods},
        "value", [{measure}]
    ),
    "measure", "{measure}",
    "key", "",
    "period", DimDate[period],
    "value", [value]
)
"""

AGING_TEMPLATE = """EVALUATE
VAR Parties =
    FILTER(
        VALUES({dim}[{key}]),
        CALCULATE(COUNTROWS({fact}), {fact}[open_cents] <> 0) > 0
    )
RETURN
UNION(
    SELECTCOLUMNS(
        ADDCOLUMNS(Parties, "value", [{measure}]),
        "measure", "{measure}",
        "key", {dim}[{key}],
        "period", "",
        "value", [value]
    ),
    ROW("measure", "{measure}", "key", "", "period", "", "value", [{measure}])
)
"""


def render(query: Query) -> str:
    measure = query.measure
    if query.kind == LINE_ALL:
        lines = "VALUES(DimStatementLine[line_id])"
        return LINE_TEMPLATE.format(
            lines=lines, periods=JOURNAL_PERIODS, measure=measure
        )
    if query.kind == LINE_PL:
        lines = (
            "CALCULATETABLE(\n"
            "                VALUES(DimStatementLine[line_id]),\n"
            '                DimStatementLine[statement] = "PL"\n'
            "            )"
        )
        return LINE_TEMPLATE.format(
            lines=lines, periods=BUDGET_PERIODS, measure=measure
        )
    if query.kind == PERIOD:
        return PERIOD_TEMPLATE.format(periods=JOURNAL_PERIODS, measure=measure)
    if query.kind == AGING_AR:
        return AGING_TEMPLATE.format(
            dim="DimCustomer", key="customer_id", fact="FactAROpen", measure=measure
        )
    return AGING_TEMPLATE.format(
        dim="DimVendor", key="vendor_id", fact="FactAPOpen", measure=measure
    )
