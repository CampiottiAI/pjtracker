"""Extrato and caixinha extraction using structured LLM parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO

from pypdf import PdfReader

from pjtracker.llm_extraction import (
    extract_caixinha_pdf,
    extract_extrato_pdf,
    extract_higlobe_transactions_pdf,
    normalize_dd_mm_yyyy,
)


@dataclass
class ExtratoParsed:
    """Normalized fields extracted from the main extrato PDF."""

    entries: list[dict[str, str | float | None]]
    period_start: str | None
    period_end: str | None
    saldo_inicial: float | None
    rendimento: float | None
    total_entradas: float | None
    total_saidas: float | None
    saldo_final: float | None
    source: str = "llm"


@dataclass
class CaixinhaParsed:
    """Normalized fields extracted from the optional caixinha PDF."""

    entries: list[dict[str, str | float | None]]
    period_start: str | None
    period_end: str | None
    saldo_final: float | None
    source: str = "llm"


@dataclass
class HiglobeParsed:
    """Normalized fields extracted from the optional Higlobe statement PDF."""

    entries: list[dict[str, str | float | None]]
    period_start: str | None
    period_end: str | None
    source: str = "llm"


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _infer_period(entries: list[dict[str, str | float | None]]) -> tuple[str | None, str | None]:
    dates: list[datetime] = []
    for entry in entries:
        raw_date = entry.get("data")
        if not isinstance(raw_date, str):
            continue
        normalized = normalize_dd_mm_yyyy(raw_date)
        if not normalized:
            continue
        try:
            parsed = datetime.strptime(normalized, "%d/%m/%Y")
        except ValueError:
            continue
        dates.append(parsed)
    if not dates:
        return (None, None)
    dates.sort()
    return (
        dates[0].strftime("%d/%m/%Y"),
        dates[-1].strftime("%d/%m/%Y"),
    )


def _higlobe_date_to_dd_mm_yyyy(raw: str | None) -> str | None:
    """Take first DD/MM/YYYY from strings like '30/01/2026 - 08:51'."""
    if not raw or not isinstance(raw, str):
        return None
    m = re.search(r"(\d{2}/\d{2}/\d{4})", raw.strip())
    if not m:
        return None
    return normalize_dd_mm_yyyy(m.group(1))


def _infer_period_higlobe(
    entries: list[dict[str, str | float | None]],
) -> tuple[str | None, str | None]:
    dates: list[datetime] = []
    for entry in entries:
        raw = entry.get("date")
        normalized = _higlobe_date_to_dd_mm_yyyy(raw if isinstance(raw, str) else None)
        if not normalized:
            continue
        try:
            parsed = datetime.strptime(normalized, "%d/%m/%Y")
        except ValueError:
            continue
        dates.append(parsed)
    if not dates:
        return (None, None)
    dates.sort()
    return (
        dates[0].strftime("%d/%m/%Y"),
        dates[-1].strftime("%d/%m/%Y"),
    )


def parse_extrato_pdf(pdf_bytes: bytes, filename: str = "extrato.pdf") -> ExtratoParsed:
    """Extract and normalize extrato fields from PDF bytes."""
    llm_attempt = extract_extrato_pdf(pdf_bytes, filename=filename)
    llm_data = llm_attempt.data
    if llm_data is None:
        raise RuntimeError(llm_attempt.error or "Falha ao extrair os dados do extrato.")

    entries: list[dict[str, str | float | None]] = []
    for entry in getattr(llm_data, "entries", []):
        tipo = _clean_text(getattr(entry, "tipo", None))
        if tipo:
            tipo = tipo.lower()
        entries.append(
            {
                "data": normalize_dd_mm_yyyy(getattr(entry, "data", None)),
                "nome": _clean_text(getattr(entry, "nome", None)),
                "descricao": _clean_text(getattr(entry, "descricao", None)),
                "valor": getattr(entry, "valor", None),
                "tipo": tipo,
            }
        )

    period_start, period_end = _infer_period(entries)
    return ExtratoParsed(
        entries=entries,
        period_start=period_start,
        period_end=period_end,
        saldo_inicial=getattr(llm_data, "saldo_inicial", None),
        rendimento=getattr(llm_data, "rendimento", None),
        total_entradas=getattr(llm_data, "total_entradas", None),
        total_saidas=getattr(llm_data, "total_saidas", None),
        saldo_final=getattr(llm_data, "saldo_final", None),
        source="llm",
    )


_V2_MARKER = "Atividade das Caixinhas"
_PT_MONTHS = {
    "JAN": 1, "FEV": 2, "MAR": 3, "ABR": 4, "MAI": 5, "JUN": 6,
    "JUL": 7, "AGO": 8, "SET": 9, "OUT": 10, "NOV": 11, "DEZ": 12,
}
_V2_PERIOD_RE = re.compile(r"Atividade do período de (\d{2}/\d{2}/\d{4}) a (\d{2}/\d{2}/\d{4})")
_V2_SALDO_INICIAL_RE = re.compile(r"Saldo inicial do período - \S+ R\$ ([\d.,]+)")
_V2_SALDO_FINAL_RE = re.compile(r"Saldo final do período - \S+ R\$ ([\d.,]+)")
_V2_TOTAL_RE = re.compile(r"Mostrando \d+ de (\d+) transações")
_V2_ROW_RE = re.compile(
    r"^(\d{2}) ([A-Z]{3}) (.+?) ([+-]) R\$ ([\d.,]+)"
    r"(?: R\$ ([\d.,]+) R\$ ([\d.,]+) R\$ ([\d.,]+))?$"
)


def _brl_to_float(raw: str) -> float:
    return float(raw.replace(".", "").replace(",", "."))


def _v2_page_texts(pdf_bytes: bytes) -> list[str]:
    return [page.extract_text() or "" for page in PdfReader(BytesIO(pdf_bytes)).pages]


def is_caixinha_v2(pdf_bytes: bytes) -> bool:
    """True for the newer bank format (one section per caixinha)."""
    pages = _v2_page_texts(pdf_bytes)
    return bool(pages) and _V2_MARKER in pages[0]


def parse_caixinha_v2_pdf(pdf_bytes: bytes) -> CaixinhaParsed:
    """Parse the "Atividade das Caixinhas" PDF from its text (no LLM).

    A PDF holds one or more caixinhas; each starts on a page with the period
    line and may continue on following pages. Entries get a `caixinha` name,
    and `saldo_final` is the sum of all caixinhas.
    """
    sections: list[dict] = []
    for text in _v2_page_texts(pdf_bytes):
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        idx, period = next(
            ((i, m) for i, ln in enumerate(lines) if (m := _V2_PERIOD_RE.search(ln))),
            (None, None),
        )
        if period:
            name = lines[idx - 1]
            inicial = next(m for m in map(_V2_SALDO_INICIAL_RE.search, lines) if m)
            final = next(m for m in map(_V2_SALDO_FINAL_RE.search, lines) if m)
            sections.append(
                {
                    "name": name,
                    "start": period.group(1),
                    "end": period.group(2),
                    "inicial": _brl_to_float(inicial.group(1)),
                    "final": _brl_to_float(final.group(1)),
                    "rows": [],
                    "total": None,
                }
            )
        if not sections:
            continue
        section = sections[-1]
        for ln in lines:
            row = _V2_ROW_RE.match(ln)
            if row:
                section["rows"].append(row.groups())
            total = _V2_TOTAL_RE.search(ln)
            if total:
                section["total"] = int(total.group(1))

    if not sections:
        raise RuntimeError("Nenhuma caixinha encontrada no PDF.")

    entries: list[dict[str, str | float | None]] = []
    for sec in sections:
        start_dt = datetime.strptime(sec["start"], "%d/%m/%Y")
        if sec["total"] is None or sec["total"] != len(sec["rows"]):
            raise RuntimeError(
                f"Caixinha '{sec['name']}': esperado {sec['total']} transações, "
                f"lidas {len(sec['rows'])}."
            )
        net = 0.0
        for day, mon, desc, sign, liquido, bruto, ir, iof in sec["rows"]:
            year = start_dt.year + (1 if _pt_month(mon) < start_dt.month else 0)
            value = _brl_to_float(liquido) * (1 if sign == "+" else -1)
            net += value
            is_yield = desc == "Rendimento do dia"
            entries.append(
                {
                    "caixinha": sec["name"],
                    "data": f"{day}/{_pt_month(mon):02d}/{year}",
                    "movimentacao": desc,
                    "rendimento": value if is_yield else None,
                    "valor_bruto": (
                        None if is_yield else _brl_to_float(bruto) if bruto else abs(value)
                    ),
                    "imposto": _brl_to_float(ir) if ir else None,
                    "iof": _brl_to_float(iof) if iof else None,
                    "valor_liquido": value,
                }
            )
        if abs(sec["inicial"] + net - sec["final"]) > 0.01:
            raise RuntimeError(
                f"Caixinha '{sec['name']}': saldo inicial + movimentações "
                f"({sec['inicial'] + net:.2f}) difere do saldo final ({sec['final']:.2f})."
            )

    starts = [datetime.strptime(s["start"], "%d/%m/%Y") for s in sections]
    ends = [datetime.strptime(s["end"], "%d/%m/%Y") for s in sections]
    return CaixinhaParsed(
        entries=entries,
        period_start=min(starts).strftime("%d/%m/%Y"),
        period_end=max(ends).strftime("%d/%m/%Y"),
        saldo_final=round(sum(s["final"] for s in sections), 2),
        source="pdf-text",
    )


def _pt_month(abbr: str) -> int:
    try:
        return _PT_MONTHS[abbr]
    except KeyError:
        raise RuntimeError(f"Mês desconhecido na caixinha: {abbr}") from None


def parse_caixinha_pdf(pdf_bytes: bytes, filename: str = "caixinha.pdf") -> CaixinhaParsed:
    """Extract and normalize caixinha fields from PDF bytes."""
    if is_caixinha_v2(pdf_bytes):
        return parse_caixinha_v2_pdf(pdf_bytes)
    llm_attempt = extract_caixinha_pdf(pdf_bytes, filename=filename)
    llm_data = llm_attempt.data
    if llm_data is None:
        raise RuntimeError(llm_attempt.error or "Falha ao extrair os dados da caixinha.")

    entries: list[dict[str, str | float | None]] = []
    for entry in getattr(llm_data, "entries", []):
        entries.append(
            {
                "data": normalize_dd_mm_yyyy(getattr(entry, "data", None)),
                "movimentacao": _clean_text(getattr(entry, "movimentacao", None)),
                "rendimento": getattr(entry, "rendimento", None),
                "valor_bruto": getattr(entry, "valor_bruto", None),
                "imposto": getattr(entry, "imposto", None),
                "iof": getattr(entry, "iof", None),
                "valor_liquido": getattr(entry, "valor_liquido", None),
            }
        )

    period_start, period_end = _infer_period(entries)
    return CaixinhaParsed(
        entries=entries,
        period_start=period_start,
        period_end=period_end,
        saldo_final=getattr(llm_data, "saldo_final", None),
        source="llm",
    )


def parse_higlobe_pdf(pdf_bytes: bytes, filename: str = "higlobe.pdf") -> HiglobeParsed:
    """Extract and normalize Higlobe statement fields from PDF bytes."""
    llm_attempt = extract_higlobe_transactions_pdf(pdf_bytes, filename=filename)
    llm_data = llm_attempt.data
    if llm_data is None:
        raise RuntimeError(llm_attempt.error or "Falha ao extrair os dados do extrato Higlobe.")

    entries: list[dict[str, str | float | None]] = []
    for entry in getattr(llm_data, "entries", []):
        entries.append(
            {
                "date": _clean_text(getattr(entry, "date", None)),
                "type": _clean_text(getattr(entry, "type", None)),
                "description": _clean_text(getattr(entry, "description", None)),
                "amount": getattr(entry, "amount", None),
                "currency": _clean_text(getattr(entry, "currency", None)),
            }
        )

    period_start, period_end = _infer_period_higlobe(entries)
    return HiglobeParsed(
        entries=entries,
        period_start=period_start,
        period_end=period_end,
        source="llm",
    )
