"""Source observations, not underwriting decisions or issued insurance contracts."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext


@dataclass(frozen=True, slots=True)
class BillOfLading:
    source_row: int
    number: str
    date: date
    product: str
    weight_mt: Decimal
    value_usd_100: Decimal
    volume_bbl: Decimal | None = None


@dataclass(frozen=True, slots=True)
class Declaration:
    form_version: str
    operator: str | None
    # All fields from the specific layout, plus no invented defaults.
    summary: dict[str, str | None]
    bills: tuple[BillOfLading, ...]
    warnings: tuple[str, ...]

    @property
    def total_weight_mt(self) -> Decimal:
        with localcontext() as ctx:
            ctx.prec = 50
            return sum((b.weight_mt for b in self.bills), Decimal(0))

    @property
    def total_value_usd_100(self) -> Decimal:
        with localcontext() as ctx:
            ctx.prec = 50
            return sum((b.value_usd_100 for b in self.bills), Decimal(0))
