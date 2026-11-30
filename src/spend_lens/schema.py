"""ExtractionResult: the shape the model must return (docs/schema.md, section 1).

Shape only. Rules such as "a value needs evidence" live in the checks, not here.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Issue = Literal["illegible", "not_present", "ambiguous"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # -> additionalProperties: false


class Extracted(Strict):
    """The field wrapper: answer + proof + reason for doubt."""

    value: str | None = Field(description="Normalized value, or null if unknown. Never guess.")
    evidence: str | None = Field(description="Exact text copied from the source that supports value.")
    issue: Issue | None = Field(description="Why value is null or uncertain; null if no problem.")


class LineItem(Strict):
    name: str = Field(description="Item name, including modifiers, e.g. 'PEPPER AUS (WELL DONE)'.")
    quantity: str | None = Field(description="Integer as a string, e.g. '2 x' -> '2'. Null if not printed.")
    line_total: str | None = Field(
        description="Total for this line (NOT the unit price), decimal string without separators."
    )
    evidence: str = Field(description="The exact source line this item came from.")


MONEY = "Decimal string without thousand separators, e.g. '1591600' or '12.50'."


class ExtractionResult(Strict):
    merchant: Extracted = Field(description="Merchant name as printed.")
    date: Extracted = Field(description="Purchase date as YYYY-MM-DD. Use issue='ambiguous' for e.g. 03/04/26.")
    currency: Extracted = Field(description="ISO 4217 code. Only if a symbol or code is printed; else not_present.")
    total: Extracted = Field(description=f"Final amount paid. {MONEY}")
    subtotal: Extracted = Field(description=MONEY)
    tax: Extracted = Field(description=MONEY)
    service_charge: Extracted = Field(description=MONEY)
    tip: Extracted = Field(description=MONEY)
    discount: Extracted = Field(description=f"Positive number. {MONEY}")
    adjustments: Extracted = Field(description=f"Signed, e.g. rounding '-45'. {MONEY}")
    line_items: list[LineItem] = Field(description="One entry per purchased line; empty if none (e.g. bank SMS).")
