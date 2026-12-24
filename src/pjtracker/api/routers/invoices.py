"""Invoices: contractor invoices in USD (Bill To, quantity x unit price = subtotal)."""

from __future__ import annotations

import asyncio
from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from pjtracker.api.schemas.common import FISCAL_MES_REGEX, CreateFiscalMonthRequest
from pjtracker.api.services.paths import resolve_stored_path
from pjtracker.app import (
    delete_invoice,
    get_invoice_by_id,
    get_invoices,
    save_invoice,
    update_invoice_fiscal_mes,
)
from pjtracker.parsers.invoice_parser import parse_invoice_pdf

router = APIRouter(prefix="/invoices", tags=["invoices"])


async def _read_pdf(file: UploadFile) -> bytes:
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="Empty PDF")
    return data


@router.post("/parse-preview")
async def parse_invoice_preview(file: UploadFile = File(..., description="Invoice PDF")) -> dict:
    data = await _read_pdf(file)
    parsed = await asyncio.to_thread(parse_invoice_pdf, data, filename=file.filename or "invoice.pdf")
    return {
        "company": parsed.company,
        "invoice_number": parsed.invoice_number,
        "invoice_date": parsed.invoice_date,
        "fiscal_mes": parsed.fiscal_mes,
        "quantity": parsed.quantity,
        "unit_price_usd": parsed.unit_price_usd,
        "subtotal_usd": parsed.subtotal_usd,
        "error": parsed.error,
    }


@router.post("")
async def create_invoice(
    file: UploadFile = File(..., description="Invoice PDF"),
    fiscal_mes: str = Form(..., description="YYYY-MM"),
    quantity: float = Form(..., gt=0),
    unit_price_usd: float = Form(..., gt=0),
    subtotal_usd: float = Form(..., gt=0),
    company: str | None = Form(None),
    invoice_number: str | None = Form(None),
    invoice_date: str | None = Form(None, description="YYYY-MM-DD"),
) -> dict:
    """Save the values the user confirmed after parse-preview; the PDF is not parsed again."""
    fm = fiscal_mes.strip()
    if not FISCAL_MES_REGEX.match(fm):
        raise HTTPException(status_code=422, detail="fiscal_mes must be YYYY-MM")
    inv_date = (invoice_date or "").strip() or None
    if inv_date is not None:
        try:
            date.fromisoformat(inv_date)
        except ValueError:
            raise HTTPException(status_code=422, detail="invoice_date must be YYYY-MM-DD") from None
    invoice_id = save_invoice(
        fiscal_mes=fm,
        company=(company or "").strip() or None,
        invoice_number=(invoice_number or "").strip() or None,
        invoice_date=inv_date,
        quantity=quantity,
        unit_price_usd=unit_price_usd,
        subtotal_usd=subtotal_usd,
        pdf_bytes=await _read_pdf(file),
    )
    return get_invoice_by_id(invoice_id)


@router.get("")
def list_invoices(fiscal_mes: str | None = Query(None)) -> list[dict]:
    return get_invoices(fiscal_mes=(fiscal_mes or "").strip() or None)


@router.patch("/{invoice_id}")
def patch_invoice(invoice_id: int, body: CreateFiscalMonthRequest) -> dict:
    """Move an invoice to another fiscal month. Unlike NFs, the month cannot be cleared."""
    if not get_invoice_by_id(invoice_id):
        raise HTTPException(status_code=404, detail="Invoice not found")
    update_invoice_fiscal_mes(invoice_id, body.fiscal_mes)
    return get_invoice_by_id(invoice_id)


@router.delete("/{invoice_id}", status_code=204)
def remove_invoice(invoice_id: int) -> None:
    if not delete_invoice(invoice_id):
        raise HTTPException(status_code=404, detail="Invoice not found")


@router.get("/{invoice_id}/pdf")
def download_invoice_pdf(invoice_id: int) -> FileResponse:
    row = get_invoice_by_id(invoice_id)
    path = resolve_stored_path(row["pdf_path"]) if row else None
    if not path or not path.is_file():
        raise HTTPException(status_code=404, detail="PDF file not found")
    return FileResponse(path, media_type="application/pdf", filename=path.name, content_disposition_type="inline")
