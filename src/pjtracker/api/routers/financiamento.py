"""Financiamento: amortizações of the house loan (several documents per action)."""

from __future__ import annotations

import asyncio
import json
from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from pjtracker.api.services.paths import resolve_stored_path
from pjtracker.app import (
    add_financiamento_documentos,
    delete_financiamento_amortizacao,
    get_financiamento_amortizacao_by_id,
    get_financiamento_amortizacoes,
    get_financiamento_documento,
    save_financiamento_amortizacao,
)
from pjtracker.parsers.financiamento_parser import combine, parse_document

router = APIRouter(prefix="/financiamento", tags=["financiamento"])

_MIME = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}
_DOC_TYPES = {"boleto", "comprovante", "outro"}
_TIPOS = {"reducao_prazo", "reducao_parcela"}


async def _read_files(files: list[UploadFile]) -> list[tuple[bytes, str, str]]:
    out = []
    for f in files:
        filename = f.filename or "documento"
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in _MIME:
            raise HTTPException(status_code=422, detail=f"Unsupported file type: {filename}")
        data = await f.read()
        if not data:
            raise HTTPException(status_code=422, detail=f"Empty file: {filename}")
        out.append((data, filename, _MIME[ext]))
    return out


def _parse_doc_types(doc_types: str, n_files: int) -> list[str]:
    try:
        types = json.loads(doc_types)
    except json.JSONDecodeError:
        raise HTTPException(status_code=422, detail="doc_types must be a JSON list") from None
    if not isinstance(types, list) or len(types) != n_files or not set(types) <= _DOC_TYPES:
        raise HTTPException(
            status_code=422,
            detail="doc_types must list boleto, comprovante or outro once per file",
        )
    return types


@router.post("/parse-preview")
async def parse_financiamento_preview(files: list[UploadFile] = File(...)) -> dict:
    read = await _read_files(files)
    # LLM calls are blocking: run them in threads, all at once, so the API stays responsive
    # and N files take about as long as the slowest one.
    parsed = await asyncio.gather(
        *(asyncio.to_thread(parse_document, data, filename=name, mime_type=mime) for data, name, mime in read)
    )
    payment_date, value, tipo = combine(parsed)
    return {
        "documents": [
            {
                "filename": name,
                "doc_type": p.doc_type,
                "date": p.date,
                "value": p.value,
                "tipo_amortizacao": p.tipo_amortizacao,
                "error": p.error,
            }
            for (_, name, _), p in zip(read, parsed)
        ],
        "suggested": {"payment_date": payment_date, "value": value, "tipo_amortizacao": tipo},
    }


@router.post("")
async def create_financiamento(
    files: list[UploadFile] = File(...),
    payment_date: str = Form(..., description="YYYY-MM-DD"),
    value: float = Form(..., gt=0),
    doc_types: str = Form(..., description="JSON list, one per file: boleto | comprovante | outro"),
    tipo_amortizacao: str | None = Form(None),
) -> dict:
    try:
        date.fromisoformat(payment_date)
    except ValueError:
        raise HTTPException(status_code=422, detail="payment_date must be YYYY-MM-DD") from None
    tipo = (tipo_amortizacao or "").strip() or None
    if tipo is not None and tipo not in _TIPOS:
        raise HTTPException(status_code=422, detail="tipo_amortizacao must be reducao_prazo or reducao_parcela")
    types = _parse_doc_types(doc_types, len(files))
    read = await _read_files(files)
    amortizacao_id = save_financiamento_amortizacao(
        payment_date=payment_date,
        value=value,
        tipo=tipo,
        documents=[(data, name, mime, t) for (data, name, mime), t in zip(read, types)],
    )
    return get_financiamento_amortizacao_by_id(amortizacao_id)


@router.post("/{amortizacao_id}/documents")
async def add_financiamento_documents(
    amortizacao_id: int,
    files: list[UploadFile] = File(...),
    doc_types: str = Form(..., description="JSON list, one per file: boleto | comprovante | outro"),
) -> dict:
    """Attach more files to an existing amortização. Its value and date do not change."""
    types = _parse_doc_types(doc_types, len(files))
    read = await _read_files(files)
    documents = [(data, name, mime, t) for (data, name, mime), t in zip(read, types)]
    if not add_financiamento_documentos(amortizacao_id, documents):
        raise HTTPException(status_code=404, detail="Amortização not found")
    return get_financiamento_amortizacao_by_id(amortizacao_id)


@router.get("")
def list_financiamento() -> dict:
    items = get_financiamento_amortizacoes()
    return {"items": items, "total": sum(i["value"] for i in items)}


@router.delete("/{amortizacao_id}", status_code=204)
def remove_financiamento(amortizacao_id: int) -> None:
    if not delete_financiamento_amortizacao(amortizacao_id):
        raise HTTPException(status_code=404, detail="Amortização not found")


@router.get("/{amortizacao_id}/documents/{doc_id}")
def download_financiamento_document(amortizacao_id: int, doc_id: int) -> FileResponse:
    doc = get_financiamento_documento(amortizacao_id, doc_id)
    path = resolve_stored_path(doc["path"]) if doc else None
    if not path or not path.is_file():
        raise HTTPException(status_code=404, detail="Document not found")
    return FileResponse(
        path,
        media_type=doc["mime_type"],
        filename=doc["filename"],
        content_disposition_type="inline",
    )
