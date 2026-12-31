"""Notas fiscais."""

from __future__ import annotations

import mimetypes
from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from pjtracker.api.errors import conflict
from pjtracker.api.schemas.common import FISCAL_MES_REGEX, PatchFiscalMes
from pjtracker.api.schemas.nfs import PatchNfInvoice, PatchNfSpread
from pjtracker.api.services.paths import project_root, resolve_stored_path
from pjtracker.api.services.withdraws import previous_fiscal_mes
from pjtracker.app import (
    delete_nf,
    delete_nf_image,
    get_invoice_by_id,
    get_nf_by_id,
    get_nf_entries,
    get_nf_images,
    save_image,
    save_nf_entry,
    save_nf_image,
    save_pdf,
    update_nf_fiscal_mes,
    update_nf_invoice,
    update_nf_pdf,
    update_nf_spread,
)
from pjtracker.parsers.nf_parser import compute_brl, parse_nf_pdf

router = APIRouter(prefix="/nfs", tags=["nfs"])


def _nf_to_json(row: dict) -> dict:
    return dict(row)


def _check_invoice_link(invoice_id: int, nf_fiscal_mes: str | None, nf_id: int | None = None) -> None:
    """An NF links to one free invoice from the month before the NF's fiscal month."""
    invoice = get_invoice_by_id(invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if not nf_fiscal_mes or invoice["fiscal_mes"] != previous_fiscal_mes(nf_fiscal_mes):
        raise HTTPException(
            status_code=422,
            detail="The invoice must be from the month before the NF's fiscal_mes",
        )
    if invoice["nf_id"] not in (None, nf_id):
        raise conflict(
            "invoice_already_linked",
            "This invoice is already linked to another NF.",
            existing_id=invoice["nf_id"],
        )


@router.post("/parse-preview")
async def parse_nf_preview(
    file: UploadFile = File(..., description="NF PDF"),
) -> dict:
    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=422, detail="Empty PDF")
    parsed = parse_nf_pdf(pdf_bytes, filename=file.filename or "nota_fiscal.pdf")
    out: dict = {
        "company": parsed.company,
        "usd": parsed.usd,
        "rate": parsed.rate,
        "spread": parsed.spread,
        "spread_was_default": parsed.spread_was_default,
        "nf_date": parsed.nf_date,
        "verification_code": parsed.verification_code,
        "payment_via": parsed.payment_via,
        "source": parsed.source,
        "brl": None,
    }
    if parsed.usd is not None and parsed.rate is not None:
        brl = compute_brl(parsed.usd, parsed.rate, parsed.spread)
        out["brl"] = {
            "brl_no_spread": brl.brl_no_spread,
            "brl_with_spread": brl.brl_with_spread,
        }
    return out


@router.post("")
async def create_nf(
    file: UploadFile = File(..., description="NF PDF"),
    fiscal_mes: str = Form(..., description="YYYY-MM"),
    images: list[UploadFile] | None = File(None),
    spread: float | None = Form(None, ge=0, le=100, allow_inf_nan=False),
    invoice_id: int | None = Form(None, description="Invoice from the previous month"),
) -> dict:
    fm = fiscal_mes.strip()
    if not FISCAL_MES_REGEX.match(fm):
        raise HTTPException(status_code=422, detail="fiscal_mes must be YYYY-MM")
    if invoice_id is not None:
        _check_invoice_link(invoice_id, fm)

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=422, detail="Empty PDF")

    parsed = parse_nf_pdf(pdf_bytes, filename=file.filename or "nota_fiscal.pdf")
    if parsed.usd is None or parsed.rate is None:
        raise HTTPException(
            status_code=422,
            detail="Could not extract USD and/or rate from PDF",
        )
    effective_spread = parsed.spread if spread is None else spread
    brl = compute_brl(parsed.usd, parsed.rate, effective_spread)
    verification_code = parsed.verification_code or "-"
    nf_date = parsed.nf_date

    pdf_path_obj = save_pdf(pdf_bytes, verification_code, nf_date, parsed.usd)
    pdf_path_str = str(pdf_path_obj)
    inserted, nf_id = save_nf_entry(
        company=parsed.company,
        usd=parsed.usd,
        rate=parsed.rate,
        spread=effective_spread,
        brl_no_spread=brl.brl_no_spread,
        brl_with_spread=brl.brl_with_spread,
        nf_date=nf_date,
        verification_code=verification_code,
        payment_via=parsed.payment_via,
        pdf_path=pdf_path_str,
        fiscal_mes=fm,
    )
    if not inserted:
        pdf_path_obj.unlink(missing_ok=True)
        raise conflict(
            "duplicate_nf",
            "A nota fiscal with the same date, verification code, and USD already exists.",
            existing_id=nf_id,
        )
    if invoice_id is not None:
        update_nf_invoice(nf_id, invoice_id)

    root = project_root()
    upload_list = images if images else []
    for item in upload_list:
        img_bytes = await item.read()
        if not img_bytes:
            continue
        mime = item.content_type or "image/png"
        path_obj = save_image(img_bytes, nf_id, mime)
        try:
            rel_path = path_obj.relative_to(root)
            save_nf_image(nf_id, str(rel_path))
        except ValueError:
            save_nf_image(nf_id, str(path_obj))

    row = get_nf_by_id(nf_id)
    return _nf_to_json(row) if row else {"id": nf_id}


@router.get("")
def list_nfs(
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    fiscal_mes: str | None = Query(None),
) -> list[dict]:
    if fiscal_mes is not None:
        rows = get_nf_entries(fiscal_mes=fiscal_mes.strip() or None)
    else:
        rows = get_nf_entries(date_from=date_from, date_to=date_to)
    return [_nf_to_json(r) for r in rows]


@router.get("/{nf_id}")
def get_nf(nf_id: int) -> dict:
    row = get_nf_by_id(nf_id)
    if not row:
        raise HTTPException(status_code=404, detail="NF not found")
    return _nf_to_json(row)


@router.patch("/{nf_id}")
def patch_nf(nf_id: int, body: PatchFiscalMes) -> dict:
    if not get_nf_by_id(nf_id):
        raise HTTPException(status_code=404, detail="NF not found")
    update_nf_fiscal_mes(nf_id, body.fiscal_mes)
    row = get_nf_by_id(nf_id)
    assert row
    return _nf_to_json(row)


@router.patch("/{nf_id}/spread")
def patch_nf_spread(nf_id: int, body: PatchNfSpread) -> dict:
    row = get_nf_by_id(nf_id)
    if not row:
        raise HTTPException(status_code=404, detail="NF not found")
    brl = compute_brl(row["usd"], row["rate"], body.spread)
    update_nf_spread(nf_id, body.spread, brl.brl_no_spread, brl.brl_with_spread)
    updated = get_nf_by_id(nf_id)
    assert updated
    return _nf_to_json(updated)


@router.patch("/{nf_id}/invoice")
def patch_nf_invoice(nf_id: int, body: PatchNfInvoice) -> dict:
    row = get_nf_by_id(nf_id)
    if not row:
        raise HTTPException(status_code=404, detail="NF not found")
    if body.invoice_id is not None:
        _check_invoice_link(body.invoice_id, row["fiscal_mes"], nf_id)
    update_nf_invoice(nf_id, body.invoice_id)
    updated = get_nf_by_id(nf_id)
    assert updated
    return _nf_to_json(updated)


@router.put("/{nf_id}/pdf")
async def put_nf_pdf(
    nf_id: int,
    file: UploadFile = File(..., description="Replacement NF PDF"),
) -> dict:
    row = get_nf_by_id(nf_id)
    if not row:
        raise HTTPException(status_code=404, detail="NF not found")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="Empty PDF")
    parsed = parse_nf_pdf(data, filename=file.filename or "nota_fiscal.pdf")
    if parsed.usd is None or parsed.rate is None:
        raise HTTPException(
            status_code=422,
            detail="Could not extract USD and/or rate from PDF",
        )
    brl = compute_brl(parsed.usd, parsed.rate, parsed.spread)
    ok = update_nf_pdf(
        nf_id,
        data,
        company=parsed.company,
        usd=parsed.usd,
        rate=parsed.rate,
        spread=parsed.spread,
        brl_no_spread=brl.brl_no_spread,
        brl_with_spread=brl.brl_with_spread,
        nf_date=parsed.nf_date,
        verification_code=parsed.verification_code,
        payment_via=parsed.payment_via,
    )
    if not ok:
        raise HTTPException(status_code=404, detail="NF not found")
    row2 = get_nf_by_id(nf_id)
    assert row2
    return _nf_to_json(row2)


@router.post("/{nf_id}/images")
async def add_nf_images(
    nf_id: int,
    images: list[UploadFile] = File(..., description="Image files to add"),
) -> list[dict]:
    if not get_nf_by_id(nf_id):
        raise HTTPException(status_code=404, detail="NF not found")
    root = project_root()
    for item in images:
        img_bytes = await item.read()
        if not img_bytes:
            continue
        mime = item.content_type or "image/png"
        path_obj = save_image(img_bytes, nf_id, mime)
        try:
            rel_path = path_obj.relative_to(root)
            save_nf_image(nf_id, str(rel_path))
        except ValueError:
            save_nf_image(nf_id, str(path_obj))
    return get_nf_images(nf_id)


@router.delete("/{nf_id}/images/{image_id}", status_code=204)
def remove_nf_image(nf_id: int, image_id: int) -> None:
    if not get_nf_by_id(nf_id):
        raise HTTPException(status_code=404, detail="NF not found")
    if not delete_nf_image(nf_id, image_id):
        raise HTTPException(status_code=404, detail="Image not found")


@router.delete("/{nf_id}", status_code=204)
def remove_nf(nf_id: int) -> None:
    if not delete_nf(nf_id):
        raise HTTPException(status_code=404, detail="NF not found")


@router.get("/{nf_id}/pdf")
def download_nf_pdf(nf_id: int) -> FileResponse:
    row = get_nf_by_id(nf_id)
    if not row:
        raise HTTPException(status_code=404, detail="NF not found")
    raw = row.get("pdf_path")
    path = resolve_stored_path(raw) if raw else None
    if not path or not path.is_file():
        raise HTTPException(status_code=404, detail="PDF file not found")
    mt, _ = mimetypes.guess_type(str(path))
    return FileResponse(path, media_type=mt or "application/pdf", filename=path.name)


@router.get("/{nf_id}/images")
def list_nf_images(nf_id: int) -> list[dict]:
    if not get_nf_by_id(nf_id):
        raise HTTPException(status_code=404, detail="NF not found")
    return get_nf_images(nf_id)


@router.get("/{nf_id}/images/{image_id}")
def download_nf_image(nf_id: int, image_id: int) -> FileResponse:
    if not get_nf_by_id(nf_id):
        raise HTTPException(status_code=404, detail="NF not found")
    for img in get_nf_images(nf_id):
        if img.get("id") == image_id:
            path = resolve_stored_path(img.get("image_path"))
            if not path or not path.is_file():
                raise HTTPException(status_code=404, detail="Image file not found")
            mt, _ = mimetypes.guess_type(str(path))
            return FileResponse(
                path,
                media_type=mt or "application/octet-stream",
                filename=path.name,
            )
    raise HTTPException(status_code=404, detail="Image not found")
