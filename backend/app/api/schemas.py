from typing import Literal

from pydantic import BaseModel, Field

Password = Field(min_length=10, max_length=128)


class Register(BaseModel):
    email: str = Field(max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(min_length=1, max_length=200)
    password: str = Password


class Login(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=128)


class TokenIn(BaseModel):
    token: str = Field(max_length=200)


class Reset(TokenIn):
    password: str = Password


class Email(BaseModel):
    email: str = Field(max_length=320)


class Account(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    current_password: str | None = Field(default=None, max_length=128)
    new_password: str | None = Field(default=None, min_length=10, max_length=128)


class Name(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class Invite(BaseModel):
    email: str = Field(max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: Literal["admin", "editor", "reviewer", "viewer"]


class Role(BaseModel):
    role: Literal["owner", "admin", "editor", "reviewer", "viewer"]


class OrgSettings(BaseModel):
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    amount_tolerance: str = Field(default="1.00", pattern=r"^\d{1,4}(\.\d{1,2})?$")
    disabled_checks: list[str] = Field(default_factory=list, max_length=30)


class LineItem(BaseModel):
    description: str | None = Field(default=None, max_length=1000)
    quantity: str | None = Field(default=None, max_length=30)
    unit_price: str | None = Field(default=None, max_length=30)
    line_total: str | None = Field(default=None, max_length=30)


class Edit(BaseModel):
    version: int
    doc_type: Literal["invoice", "receipt", "purchase_order", "quotation", "delivery_note", "unknown"] | None = None
    fields: dict[str, str | None] = Field(default_factory=dict)
    line_items: list[LineItem] | None = Field(default=None, max_length=1000)
    tags: list[str] | None = Field(default=None, max_length=20)


class Approve(BaseModel):
    version: int
    override_reason: str | None = Field(default=None, max_length=500)


class Ids(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=500)


class ExportIn(Ids):
    format: Literal["xlsx", "csv", "line_items_csv", "json", "zip"]
    columns: list[str] = Field(default_factory=list, max_length=40)


class SavedIn(BaseModel):
    kind: Literal["filter", "template"]
    name: str = Field(min_length=1, max_length=100)
    data: dict


class Checkout(BaseModel):
    plan: str


class Verify(BaseModel):
    razorpay_payment_id: str
    razorpay_subscription_id: str
    razorpay_signature: str
