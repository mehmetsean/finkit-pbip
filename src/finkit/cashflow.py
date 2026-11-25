"""Indirect cash flow."""

from dataclasses import dataclass

from finkit.model import Inputs, MapRow
from finkit.statements import check_map, journal_periods
from finkit.tables import RESULT_TYPES

SECTIONS = ("NON_CASH", "OPERATING_WC", "INVESTING", "FINANCING")


@dataclass(frozen=True)
class CashFlowRow:
    period: str
    net_income: int
    non_cash: int
    operating_wc: int
    investing: int
    financing: int

    @property
    def net_change(self) -> int:
        return (
            self.net_income
            + self.non_cash
            + self.operating_wc
            + self.investing
            + self.financing
        )


def cash_flow(inputs: Inputs, map_rows: tuple[MapRow, ...]) -> tuple[CashFlowRow, ...]:
    by_account = check_map(inputs, map_rows)
    result_accounts = {
        a.account_id for a in inputs.accounts if a.account_type in RESULT_TYPES
    }
    periods = journal_periods(inputs)
    income = dict.fromkeys(periods, 0)
    sections = {name: dict.fromkeys(periods, 0) for name in SECTIONS}
    for x in inputs.journal_lines:
        if x.account_id in result_accounts:
            income[x.period] -= x.amount_cents
            continue
        row = by_account[x.account_id]
        if row.statement == "BS" and row.cf_class in sections:
            sections[row.cf_class][x.period] -= x.amount_cents
    return tuple(
        CashFlowRow(
            p,
            income[p],
            sections["NON_CASH"][p],
            sections["OPERATING_WC"][p],
            sections["INVESTING"][p],
            sections["FINANCING"][p],
        )
        for p in periods
    )
