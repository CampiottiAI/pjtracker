"""API tests for financiamento (amortizações)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from pjtracker.api.main import app
from pjtracker.app import init_db
from pjtracker.parsers.financiamento_parser import FinanciamentoDocParsed, combine
from test_api import temporary_app_paths

BOLETO = ("boleto.pdf", b"%PDF-1.4 boleto", "application/pdf")
COMPROVANTE = ("comprovante.png", b"\x89PNG comprovante", "image/png")


@pytest.fixture
def client():
    return TestClient(app)


def _create(client: TestClient, files=(BOLETO, COMPROVANTE), **overrides):
    data = {
        "payment_date": "2026-11-10",
        "value": "15000.50",
        "tipo_amortizacao": "reducao_prazo",
        "doc_types": json.dumps(["boleto", "comprovante"][: len(files)]),
        **overrides,
    }
    return client.post(
        "/api/v1/financiamento",
        files=[("files", f) for f in files],
        data=data,
    )


def test_create_list_and_download_documents(client: TestClient):
    with temporary_app_paths():
        init_db()
        created = _create(client)
        assert created.status_code == 200, created.text
        _create(client, files=(BOLETO,), payment_date="2026-10-01", value="1000")

        listed = client.get("/api/v1/financiamento").json()
        assert listed["total"] == pytest.approx(16000.50)
        first = listed["items"][0]
        assert (first["payment_date"], first["value"], first["tipo"]) == (
            "2026-11-10",
            15000.50,
            "reducao_prazo",
        )
        assert [d["doc_type"] for d in first["documents"]] == ["boleto", "comprovante"]

        for doc, (_, content, mime) in zip(first["documents"], (BOLETO, COMPROVANTE)):
            r = client.get(f"/api/v1/financiamento/{first['id']}/documents/{doc['id']}")
            assert r.status_code == 200
            assert r.content == content
            assert r.headers["content-type"].startswith(mime)


def test_delete_removes_row_and_files(client: TestClient):
    with temporary_app_paths():
        init_db()
        created = _create(client).json()
        paths = [Path(d["path"]) for d in created["documents"]]
        assert all(p.is_file() for p in paths)

        assert client.delete(f"/api/v1/financiamento/{created['id']}").status_code == 204
        assert client.get("/api/v1/financiamento").json() == {"items": [], "total": 0}
        assert not any(p.exists() for p in paths)
        assert client.delete(f"/api/v1/financiamento/{created['id']}").status_code == 404


@pytest.mark.parametrize(
    "files, overrides",
    [
        ((), {}),
        ((("notes.txt", b"hello", "text/plain"),), {"doc_types": '["outro"]'}),
        ((BOLETO, COMPROVANTE), {"value": "0"}),
        ((BOLETO, COMPROVANTE), {"payment_date": "10/11/2026"}),
        ((BOLETO, COMPROVANTE), {"doc_types": '["boleto"]'}),
    ],
    ids=["no-files", "bad-extension", "non-positive-value", "bad-date", "doc-types-mismatch"],
)
def test_create_rejects_bad_input(client: TestClient, files, overrides):
    with temporary_app_paths():
        init_db()
        r = _create(client, files=files, **overrides)
        assert r.status_code == 422
        assert client.get("/api/v1/financiamento").json()["items"] == []


def test_parse_preview_prefers_comprovante_and_saves_nothing(client: TestClient):
    parsed = {
        "boleto.pdf": FinanciamentoDocParsed("boleto", "2026-11-15", 15100.0, "reducao_prazo"),
        "comprovante.png": FinanciamentoDocParsed("comprovante", "2026-11-10", 15000.5),
    }
    with temporary_app_paths():
        init_db()
        with patch(
            "pjtracker.api.routers.financiamento.parse_document",
            side_effect=lambda data, *, filename, mime_type: parsed[filename],
        ):
            r = client.post(
                "/api/v1/financiamento/parse-preview",
                files=[("files", BOLETO), ("files", COMPROVANTE)],
            )
        assert r.status_code == 200
        body = r.json()
        assert [d["doc_type"] for d in body["documents"]] == ["boleto", "comprovante"]
        assert body["suggested"] == {
            "payment_date": "2026-11-10",
            "value": 15000.5,
            "tipo_amortizacao": "reducao_prazo",
        }
        assert client.get("/api/v1/financiamento").json()["items"] == []


@pytest.mark.parametrize(
    "docs, expected",
    [
        (
            [FinanciamentoDocParsed("comprovante", "2026-11-10", 100.0)],
            ("2026-11-10", 100.0, None),
        ),
        (
            [
                FinanciamentoDocParsed("outro", "2026-11-01", 5.0, "reducao_parcela"),
                FinanciamentoDocParsed("boleto", "2026-11-15", 110.0),
            ],
            ("2026-11-15", 110.0, "reducao_parcela"),
        ),
        (
            [FinanciamentoDocParsed("boleto", None, 110.0), FinanciamentoDocParsed(error="boom")],
            (None, None, None),
        ),
    ],
    ids=["comprovante-only", "boleto-over-outro-tipo-from-any", "no-complete-values"],
)
def test_combine(docs, expected):
    assert combine(docs) == expected
