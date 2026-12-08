"""Financiamento (amortização) document extraction and date/value selection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from pjtracker.llm_extraction import extract_financiamento_documento, normalize_dd_mm_yyyy


@dataclass
class FinanciamentoDocParsed:
    doc_type: str = "outro"
    date: str | None = None  # YYYY-MM-DD
    value: float | None = None
    tipo_amortizacao: str | None = None
    error: str | None = None


def _to_iso(value: str | None) -> str | None:
    br = normalize_dd_mm_yyyy((value or "").split(" ")[0])
    if not br:
        return None
    return datetime.strptime(br, "%d/%m/%Y").date().isoformat()


def parse_document(
    file_bytes: bytes,
    *,
    filename: str,
    mime_type: str,
) -> FinanciamentoDocParsed:
    result = extract_financiamento_documento(file_bytes, filename=filename, mime_type=mime_type)
    if not result.ok:
        return FinanciamentoDocParsed(error=result.error)
    data = result.data
    return FinanciamentoDocParsed(
        doc_type=data.tipo_documento,
        date=_to_iso(data.data),
        value=data.valor,
        tipo_amortizacao=data.tipo_amortizacao,
    )


def combine(docs: list[FinanciamentoDocParsed]) -> tuple[str | None, float | None, str | None]:
    """Pick (payment_date, value, tipo): comprovante first, then boleto, then any doc with both values."""
    complete = [d for d in docs if d.date and d.value is not None]
    chosen = next(
        (d for kind in ("comprovante", "boleto") for d in complete if d.doc_type == kind),
        complete[0] if complete else None,
    )
    tipo = next((d.tipo_amortizacao for d in docs if d.tipo_amortizacao), None)
    if chosen is None:
        return None, None, tipo
    return chosen.date, chosen.value, tipo
