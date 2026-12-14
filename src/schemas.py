"""Pydantic schemas for HTJ Helpdesk Agent."""

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator

IntentType = Literal[
    "check_order",
    "check_inventory",
    "gia_certification",
    "buyback_exchange",
    "custom_booking",
    "other",
]


class IntentSchema(BaseModel):
    """Structured intent classification output for HTJ customer queries."""

    intent: IntentType = Field(
        ...,
        description="Nhóm ý định của khách hàng gửi tới HTJ Helpdesk",
    )
    order_id: Optional[str] = Field(
        default=None,
        description="Mã đơn hàng HTJ (ví dụ: HTJ-2026-001) nếu khách cung cấp",
    )
    phone: Optional[str] = Field(
        default=None,
        description="Số điện thoại khách hàng (ví dụ: 0901234567) nếu có",
    )

    @field_validator("order_id", "phone", mode="before")
    @classmethod
    def _strip_empty_to_none(cls, value: Any) -> Any:
        """Strip whitespace from string inputs and convert blank strings to None."""
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value
