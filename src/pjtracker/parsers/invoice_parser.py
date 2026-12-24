"""Contractor invoice (USD) extraction: Bill To, quantity, unit price, subtotal."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from pjtracker.llm_extraction import extract_invoice_pdf, normalize_dd_mm_yyyy, normalize_mm_yyyy


@dataclass
class InvoiceParsed:
    company: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None  # YYYY-MM-DD
    fiscal_mes: str | None = None  # YYYY-MM, from the invoice Month/Year
    quantity: float | None = None
    unit_price_usd: float | None = None
    subtotal_usd: float | None = None
    error: str | None = None


def _to_iso(value: str | None) -> str | None:
    br = normalize_dd_mm_yyyy(value)
    if not br:
        return None
    return datetime.strptime(br, "%d/%m/%Y").date().isoformat()


def _to_fiscal_mes(value: str | None) -> str | None:
    mm_yyyy = normalize_mm_yyyy(value)
    if not mm_yyyy:
        return None
    month, year = mm_yyyy.split("/")
    return f"{year}-{month}"


def parse_invoice_pdf(pdf_bytes: bytes, *, filename: str = "invoice.pdf") -> InvoiceParsed:
    result = extract_invoice_pdf(pdf_bytes, filename=filename)
    if not result.ok:
        return InvoiceParsed(error=result.error)
    data = result.data
    subtotal = data.subtotal_usd
    if subtotal is None and data.quantidade is not None and data.preco_unitario_usd is not None:
        subtotal = round(data.quantidade * data.preco_unitario_usd, 2)
    return InvoiceParsed(
        company=(data.empresa or "").strip() or None,
        invoice_number=(data.numero or "").strip() or None,
        invoice_date=_to_iso(data.data),
        fiscal_mes=_to_fiscal_mes(data.mes_referencia),
        quantity=data.quantidade,
        unit_price_usd=data.preco_unitario_usd,
        subtotal_usd=subtotal,
    )
