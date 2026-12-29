"""Allowlisted target schemas and Pydantic API contracts."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

SAFE_IDENTIFIER_RE = re.compile(r"^[a-z][a-z0-9_]{0,48}$")
WORKSPACE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{3,64}$")

FieldDataType = Literal["string", "email", "date", "money", "iban", "phone", "country", "id"]
DateLocaleOption = Literal["auto", "DMY", "MDY"]
AnomalyPolicyAction = Literal["auto_fix", "quarantine", "skip_duplicate", "keep_flagged"]


class TargetFieldSpec(BaseModel):
    name: str
    label: str
    data_type: FieldDataType = "string"
    required: bool = False
    primary_key: bool = False
    sql_type: str = "TEXT"
    synonyms: tuple[str, ...] = ()

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        clean = value.strip().lower()
        if not SAFE_IDENTIFIER_RE.match(clean):
            raise ValueError(f"Invalid target field name: {value!r}")
        return clean


class TargetSchemaSpec(BaseModel):
    id: str
    name: str
    description: str
    table_name: str
    primary_key: str
    fields: tuple[TargetFieldSpec, ...]
    rag_template: str


class CustomFieldInput(BaseModel):
    name: str
    label: str | None = None
    data_type: FieldDataType = "string"
    required: bool = False
    primary_key: bool = False
    synonyms: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("name")
    @classmethod
    def validate_field_name(cls, value: str) -> str:
        clean = value.strip().lower()
        if not SAFE_IDENTIFIER_RE.match(clean):
            raise ValueError(
                "Custom field names must match ^[a-z][a-z0-9_]{0,48}$ (lowercase snake_case)."
            )
        return clean


TARGET_SCHEMAS: dict[str, TargetSchemaSpec] = {
    "invoices": TargetSchemaSpec(
        id="invoices",
        name="B2B Invoices & Customers",
        description="European B2B invoice ledger with integer-cent amounts, ISO dates, emails, and ISO 7064 IBAN checks.",
        table_name="etlgraph_invoices",
        primary_key="invoice_id",
        rag_template=(
            "Invoice {invoice_id} for {customer_name} ({customer_email}) dated {invoice_date}. "
            "Amount: {amount_display} ({amount_cents} cents {currency}). "
            "IBAN: {iban}. Notes: {notes}."
        ),
        fields=(
            TargetFieldSpec(
                name="invoice_id",
                label="Invoice ID",
                data_type="id",
                required=True,
                primary_key=True,
                sql_type="TEXT PRIMARY KEY",
                synonyms=(
                    "invoice_id",
                    "invoice id",
                    "invoice no",
                    "invoice number",
                    "inv no",
                    "rechnungsnr",
                    "rechnungsnummer",
                    "rechnung nr",
                    "nr factura",
                    "numar factura",
                    "factura",
                    "номер счета",
                    "счет",
                ),
            ),
            TargetFieldSpec(
                name="customer_name",
                label="Customer Name",
                data_type="string",
                required=True,
                sql_type="TEXT NOT NULL",
                synonyms=(
                    "customer",
                    "customer name",
                    "client",
                    "company",
                    "kunde",
                    "kundenname",
                    "firma",
                    "client name",
                    "companie",
                    "клиент",
                    "компания",
                    "покупатель",
                ),
            ),
            TargetFieldSpec(
                name="customer_email",
                label="Customer Email",
                data_type="email",
                required=True,
                sql_type="TEXT NOT NULL",
                synonyms=(
                    "email",
                    "e-mail",
                    "e-mail adresse",
                    "email address",
                    "cust_mail",
                    "contact_email",
                    "mail",
                    "posta",
                    "adresa email",
                    "почта",
                    "электронная почта",
                ),
            ),
            TargetFieldSpec(
                name="invoice_date",
                label="Invoice Date",
                data_type="date",
                required=True,
                sql_type="DATE NOT NULL",
                synonyms=(
                    "date",
                    "invoice date",
                    "issued",
                    "datum",
                    "rechnungsdatum",
                    "data",
                    "data emiterii",
                    "дата",
                    "дата счета",
                ),
            ),
            TargetFieldSpec(
                name="amount",
                label="Amount (cents + currency)",
                data_type="money",
                required=True,
                sql_type="BIGINT NOT NULL",
                synonyms=(
                    "amount",
                    "total",
                    "price",
                    "value",
                    "betrag",
                    "summe",
                    "gesamtbetrag",
                    "suma",
                    "valoare",
                    "сумма",
                    "итого",
                ),
            ),
            TargetFieldSpec(
                name="iban",
                label="IBAN",
                data_type="iban",
                required=False,
                sql_type="TEXT",
                synonyms=(
                    "iban",
                    "bank account",
                    "bank_iban",
                    "kontonummer",
                    "cont bancar",
                    "cont",
                    "ибан",
                    "счет банка",
                ),
            ),
            TargetFieldSpec(
                name="notes",
                label="Notes",
                data_type="string",
                required=False,
                sql_type="TEXT",
                synonyms=(
                    "notes",
                    "memo",
                    "comment",
                    "status",
                    "notizen",
                    "bemerkung",
                    "observatii",
                    "nota",
                    "примечание",
                    "комментарий",
                ),
            ),
        ),
    ),
    "crm_contacts": TargetSchemaSpec(
        id="crm_contacts",
        name="CRM Contacts & Leads",
        description="Multilingual sales leads with normalized email, E.164 phone hygiene, signup date, and estimated budget.",
        table_name="etlgraph_crm_contacts",
        primary_key="email",
        rag_template=(
            "Lead {full_name} at {company} ({country}). Email: {email}. Phone: {phone}. "
            "Signed up {signup_date}. Estimated budget: {amount_display} ({estimated_budget_cents} cents {currency})."
        ),
        fields=(
            TargetFieldSpec(
                name="full_name",
                label="Full Name",
                data_type="string",
                required=True,
                sql_type="TEXT NOT NULL",
                synonyms=(
                    "full name",
                    "name",
                    "contact name",
                    "lead name",
                    "vorname nachname",
                    "ansprechpartner",
                    "nume complet",
                    "nume",
                    "имя",
                    "фио",
                    "контакт",
                ),
            ),
            TargetFieldSpec(
                name="email",
                label="Email",
                data_type="email",
                required=True,
                primary_key=True,
                sql_type="TEXT PRIMARY KEY",
                synonyms=(
                    "email",
                    "e-mail",
                    "e-mail adresse",
                    "contact_email",
                    "work email",
                    "posta",
                    "adresa email",
                    "почта",
                    "электронная почта",
                ),
            ),
            TargetFieldSpec(
                name="phone",
                label="Phone",
                data_type="phone",
                required=False,
                sql_type="TEXT",
                synonyms=(
                    "phone",
                    "telephone",
                    "mobile",
                    "tel",
                    "telefon",
                    "telefonnummer",
                    "mobil",
                    "телефон",
                    "номер телефона",
                ),
            ),
            TargetFieldSpec(
                name="company",
                label="Company",
                data_type="string",
                required=False,
                sql_type="TEXT",
                synonyms=(
                    "company",
                    "organization",
                    "account",
                    "firma",
                    "unternehmen",
                    "companie",
                    "organizatie",
                    "компания",
                    "организация",
                ),
            ),
            TargetFieldSpec(
                name="signup_date",
                label="Signup Date",
                data_type="date",
                required=False,
                sql_type="DATE",
                synonyms=(
                    "signup date",
                    "created at",
                    "date",
                    "datum",
                    "anmeldedatum",
                    "data inscrierii",
                    "data inregistrarii",
                    "data",
                    "дата регистрации",
                    "дата",
                ),
            ),
            TargetFieldSpec(
                name="estimated_budget",
                label="Estimated Budget",
                data_type="money",
                required=False,
                sql_type="BIGINT",
                synonyms=(
                    "budget",
                    "estimated budget",
                    "deal value",
                    "betrag",
                    "buget",
                    "buget estimat",
                    "бюджет",
                    "сумма сделки",
                ),
            ),
            TargetFieldSpec(
                name="country",
                label="Country",
                data_type="country",
                required=False,
                sql_type="TEXT",
                synonyms=(
                    "country",
                    "region",
                    "land",
                    "tara",
                    "страна",
                ),
            ),
        ),
    ),
    "ecommerce_orders": TargetSchemaSpec(
        id="ecommerce_orders",
        name="E-Commerce Orders",
        description="Online store order feed with order ID deduplication, refund/amount normalization, and customer contact checks.",
        table_name="etlgraph_orders",
        primary_key="order_id",
        rag_template=(
            "Order {order_id} by {customer_name} ({customer_email}) placed {order_date}. "
            "Total: {amount_display} ({amount_cents} cents {currency}). Country: {country}. Status: {status}."
        ),
        fields=(
            TargetFieldSpec(
                name="order_id",
                label="Order ID",
                data_type="id",
                required=True,
                primary_key=True,
                sql_type="TEXT PRIMARY KEY",
                synonyms=(
                    "order_id",
                    "order id",
                    "order no",
                    "bestellnummer",
                    "bestellnr",
                    "comanda",
                    "nr comanda",
                    "номер заказа",
                    "заказ",
                ),
            ),
            TargetFieldSpec(
                name="customer_name",
                label="Customer Name",
                data_type="string",
                required=True,
                sql_type="TEXT NOT NULL",
                synonyms=(
                    "customer",
                    "customer name",
                    "buyer",
                    "kunde",
                    "client",
                    "cumparator",
                    "покупатель",
                    "клиент",
                ),
            ),
            TargetFieldSpec(
                name="customer_email",
                label="Customer Email",
                data_type="email",
                required=True,
                sql_type="TEXT NOT NULL",
                synonyms=(
                    "email",
                    "customer_email",
                    "e-mail",
                    "cust_mail",
                    "buyer_email",
                    "posta",
                    "почта",
                ),
            ),
            TargetFieldSpec(
                name="order_date",
                label="Order Date",
                data_type="date",
                required=True,
                sql_type="DATE NOT NULL",
                synonyms=(
                    "order_date",
                    "order date",
                    "date",
                    "placed_at",
                    "datum",
                    "bestelldatum",
                    "data comenzii",
                    "дата заказа",
                    "дата",
                ),
            ),
            TargetFieldSpec(
                name="amount",
                label="Order Total",
                data_type="money",
                required=True,
                sql_type="BIGINT NOT NULL",
                synonyms=(
                    "total",
                    "amount",
                    "order_total",
                    "price",
                    "betrag",
                    "summe",
                    "suma",
                    "total comanda",
                    "сумма",
                    "итого",
                ),
            ),
            TargetFieldSpec(
                name="country",
                label="Country",
                data_type="country",
                required=False,
                sql_type="TEXT",
                synonyms=("country", "shipping_country", "land", "tara", "страна"),
            ),
            TargetFieldSpec(
                name="status",
                label="Order Status",
                data_type="string",
                required=False,
                sql_type="TEXT",
                synonyms=("status", "state", "order_status", "zustand", "stare", "статус"),
            ),
        ),
    ),
}


def resolve_target_schema(
    target_schema_id: str,
    custom_fields: list[CustomFieldInput] | None = None,
) -> TargetSchemaSpec:
    """Resolve an allowlisted schema or validate a user-provided custom schema."""
    if target_schema_id == "custom":
        if not custom_fields:
            raise ValueError("Custom schema requires at least one field definition.")
        if len(custom_fields) > 30:
            raise ValueError("Custom schema allows at most 30 fields.")
        seen: set[str] = set()
        specs: list[TargetFieldSpec] = []
        pk_name = ""
        for item in custom_fields:
            if item.name in seen:
                raise ValueError(f"Duplicate custom field name: {item.name}")
            seen.add(item.name)
            if item.primary_key and not pk_name:
                pk_name = item.name
            sql_type = "BIGINT" if item.data_type == "money" else "DATE" if item.data_type == "date" else "TEXT"
            if item.primary_key:
                sql_type = f"{sql_type} PRIMARY KEY"
            elif item.required:
                sql_type = f"{sql_type} NOT NULL"
            specs.append(
                TargetFieldSpec(
                    name=item.name,
                    label=item.label or item.name.replace("_", " ").title(),
                    data_type=item.data_type,
                    required=item.required,
                    primary_key=item.primary_key,
                    sql_type=sql_type,
                    synonyms=tuple([item.name, *(s.strip().lower() for s in item.synonyms if s.strip())]),
                )
            )
        if not pk_name:
            pk_name = specs[0].name
        template = " ".join(f"{f.label}: {{{f.name}}}." for f in specs)
        return TargetSchemaSpec(
            id="custom",
            name="Custom Target Schema",
            description="User-defined validated JSON target schema.",
            table_name="etlgraph_custom_records",
            primary_key=pk_name,
            fields=tuple(specs),
            rag_template=template,
        )

    spec = TARGET_SCHEMAS.get(target_schema_id)
    if spec is None:
        raise ValueError(
            f"Unknown target schema {target_schema_id!r}. Allowed: {', '.join(TARGET_SCHEMAS)} or 'custom'."
        )
    return spec


def serialize_schema(spec: TargetSchemaSpec) -> dict[str, Any]:
    return {
        "id": spec.id,
        "name": spec.name,
        "description": spec.description,
        "table_name": spec.table_name,
        "primary_key": spec.primary_key,
        "fields": [
            {
                "name": f.name,
                "label": f.label,
                "data_type": f.data_type,
                "required": f.required,
                "primary_key": f.primary_key,
                "sql_type": f.sql_type,
                "synonyms": list(f.synonyms),
            }
            for f in spec.fields
        ],
    }


def validate_workspace_id(value: str | None) -> str:
    if not value:
        return "demo"
    clean = value.strip()
    if not WORKSPACE_ID_RE.match(clean):
        raise ValueError("X-Workspace-Id must be 3-64 chars of letters, digits, underscores, or hyphens.")
    return clean


class AnalyzeJsonRequest(BaseModel):
    dataset_id: str | None = None
    filename: str = Field(default="upload.csv", max_length=120)
    raw_content: str | None = None
    source_format: Literal["auto", "csv", "tsv", "json"] = "auto"
    target_schema: str = "invoices"
    custom_fields: list[CustomFieldInput] | None = None
    date_locale: DateLocaleOption = "auto"


class PreviewRequest(BaseModel):
    mapping_overrides: dict[str, str | None] = Field(default_factory=dict)
    date_locale: DateLocaleOption = "auto"
    policies: dict[str, AnomalyPolicyAction] = Field(default_factory=dict)


class CommitRequest(BaseModel):
    mapping_overrides: dict[str, str | None] = Field(default_factory=dict)
    date_locale: DateLocaleOption = "auto"
    policies: dict[str, AnomalyPolicyAction] = Field(default_factory=dict)
    reviewer_note: str | None = Field(default=None, max_length=300)
