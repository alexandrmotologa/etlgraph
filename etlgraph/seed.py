"""Realistic messy European sample datasets (DE/EUR, RO/RU/EN, JSON orders)."""

from __future__ import annotations

from typing import Any

DEMO_DATASETS: dict[str, dict[str, Any]] = {
    "german_invoices": {
        "id": "german_invoices",
        "title": "German Invoices (DE / EUR)",
        "description": "Mixed DE/US dates, EUR/USD formats, uppercase emails, duplicate invoice, broken IBAN Mod-97 checksum, and a spreadsheet formula payload.",
        "filename": "german_invoices_q4.csv",
        "source_format": "csv",
        "target_schema": "invoices",
        "highlights": ["Mixed dates", "EUR/USD cents", "Invalid IBAN Mod-97", "Duplicate key", "CSV formula cell"],
        "raw_content": (
            "Rechnungsnr.;Kunde;E-Mail Adresse;Datum;Betrag;IBAN;Col_7\n"
            "INV-2026-101;Müller GmbH; BILLING@MUELLER-GMBH.DE ;21.12.2026;1.250,50 EUR;DE89 3704 0044 0532 0130 00;Quarterly license\n"
            "INV-2026-102;Nordic Cloud AG;finance@nordiccloud.eu;12/21/2026;$1,250.50;DE44 5001 0517 5407 3249 31;Paid via wire\n"
            "INV-2026-103;Grüne Logistik;ap@gruenelog.de;2026-12-19;3.480,00 EUR;DE89 3704 0044 0532 0130 99;Check bank account\n"
            "INV-2026-101;Müller GmbH;billing@mueller-gmbh.de;21.12.2026;1.250,50 EUR;DE89 3704 0044 0532 0130 00;Re-sent duplicate\n"
            "INV-2026-104;Balkan Tech SRL;invoices@balkantech.ro;18.12.2026;890,99 EUR;RO49 AAAA 1B31 0075 9384 0000;\"=HYPERLINK(\"\"http://example.invalid\"\",\"\"audit\"\")\"\n"
            "INV-2026-105;Alpen Retail;bad-email-at-alpen.at;15.12.2026;420.00 EUR;AT61 1904 3002 3457 3201;Missing @ sign\n"
            "INV-2026-106;Rhein Data Systems;accounts@rheindata.de;14.12.2026;2 199,95 EUR;de12-5001-0517-0648-4898-90;Lowercase hyphen IBAN\n"
            "INV-2026-107;Danube Studio;billing@danubestudio.md;2026-12-10;650 EUR;MD24 AG00 0225 1000 1310 4168;Annual maintenance\n"
            "INV-2026-108;Nordic Cloud AG;finance@nordiccloud.eu;12/21/2026;1,250.50 USD;DE44 5001 0517 5407 3249 31;Near-duplicate check\n"
            "INV-2026-109;Kiel Maritime GmbH;payables@kielmaritime.de;2026-02-30;5.100,00 EUR;DE75 5121 0800 1245 1261 99;Invalid calendar day\n"
        ),
    },
    "md_ro_crm_leads": {
        "id": "md_ro_crm_leads",
        "title": "Moldova / Romania CRM Leads (RO / RU / EN)",
        "description": "Multilingual headers combining Romanian, Russian, and English columns with MDL/RON/EUR budgets, phone formatting noise, and duplicate leads.",
        "filename": "crm_leads_md_ro.csv",
        "source_format": "csv",
        "target_schema": "crm_contacts",
        "highlights": ["RO/RU/EN headers", "MDL/RON/EUR", "Phone hygiene", "Duplicate email"],
        "raw_content": (
            "Nume Complet,Почта,Telefon,Companie,Data Înscrierii,Buget Estimat,Țara\n"
            "Andrei Popescu, ANDREI@CARPATHIA.RO ,+40 (721) 555-123,Carpathia Soft,14.11.2026,12.500,00 RON,Romania\n"
            "Elena Rusu,elena.rusu@chi-digital.md,+373 69 123 456,Chi Digital SRL,2026-11-18,45 000 MDL,Moldova\n"
            "Maxim Moraru,maxim@novadata.md,00373-68-222-910,NovaData,09.11.2026,2.800 EUR,MD\n"
            "Andrei Popescu,andrei@carpathia.ro,+40 721 555 123,Carpathia Soft,14.11.2026,12.500,00 RON,Romania\n"
            "Irina Ceban,irina@@broken-domain.ro,+40 744 888 000,Danube Labs,20.11.2026,9500 lei,România\n"
            "Stefan Lungu,stefan@codru.ai,+373 79 441 200,,22.11.2026,1.950,50 EUR,Moldova\n"
            "Klara Weber,klara@weber-ops.de,49 30 901820,Weber Ops GmbH,2026-11-25,€ 4.200,00,Deutschland\n"
            "Ion Vasile,ion.vasile@prutcloud.ro,12345,Prut Cloud,26.11.2026,15.000 RON,RO\n"
        ),
    },
    "broken_orders": {
        "id": "broken_orders",
        "title": "Broken E-Commerce Orders (JSON)",
        "description": "JSON order feed with ambiguous slash dates (<= 12), refund amounts in parentheses, duplicate order IDs, and malformed contact emails.",
        "filename": "ecommerce_orders_feed.json",
        "source_format": "json",
        "target_schema": "ecommerce_orders",
        "highlights": ["JSON feed", "Ambiguous dates", "Negative refunds", "Duplicate order ID"],
        "raw_content": """[
  {
    "bestellnummer": "ORD-8801",
    "buyer": "Sora Lindqvist",
    "cust_mail": " SORA@LINDQVIST.SE ",
    "placed_at": "03/04/2026",
    "order_total": "249,90 EUR",
    "shipping_country": "DE",
    "status": "paid"
  },
  {
    "bestellnummer": "ORD-8802",
    "buyer": "Mihai Ionescu",
    "cust_mail": "mihai@shop.ro",
    "placed_at": "05/06/2026",
    "order_total": "$1,120.00",
    "shipping_country": "Romania",
    "status": "shipped"
  },
  {
    "bestellnummer": "ORD-8803",
    "buyer": "Lucas Meyer",
    "cust_mail": "lucas@meyer.ch",
    "placed_at": "08/09/2026",
    "order_total": "(120.50) EUR",
    "shipping_country": "CH",
    "status": "refunded"
  },
  {
    "bestellnummer": "ORD-8801",
    "buyer": "Sora Lindqvist",
    "cust_mail": "sora@lindqvist.se",
    "placed_at": "03/04/2026",
    "order_total": "249,90 EUR",
    "shipping_country": "DE",
    "status": "paid"
  },
  {
    "bestellnummer": "ORD-8804",
    "buyer": "Anna Novak",
    "cust_mail": "anna.novak-invalid",
    "placed_at": "10/11/2026",
    "order_total": "89.99 GBP",
    "shipping_country": "UK",
    "status": "pending"
  },
  {
    "bestellnummer": "ORD-8805",
    "buyer": "Matei Sandu",
    "cust_mail": "matei@sandu.md",
    "placed_at": "01/12/2026",
    "order_total": "not_a_number",
    "shipping_country": "Moldova",
    "status": "flagged"
  }
]""",
    },
}


def list_demo_datasets() -> list[dict[str, Any]]:
    return [
        {
            "id": ds["id"],
            "title": ds["title"],
            "description": ds["description"],
            "filename": ds["filename"],
            "source_format": ds["source_format"],
            "target_schema": ds["target_schema"],
            "highlights": ds["highlights"],
        }
        for ds in DEMO_DATASETS.values()
    ]


def get_demo_dataset(dataset_id: str) -> dict[str, Any] | None:
    return DEMO_DATASETS.get(dataset_id)
