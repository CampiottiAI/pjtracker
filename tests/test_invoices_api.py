"""API tests for invoices (contractor invoices in USD)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from pjtracker.api.main import app
from pjtracker.app import init_db
from pjtracker.llm_extraction import InvoiceExtraida, LLMExtractionResult
from pjtracker.parsers.invoice_parser import InvoiceParsed, parse_invoice_pdf
from test_api import temporary_app_paths

PDF = ("invoice.pdf", b"%PDF-1.4 invoice", "application/pdf")


@pytest.fixture
def client():
    return TestClient(app)


def _create(client: TestClient, **overrides):
    data = {
        "fiscal_mes": "2026-12",
        "quantity": "0.83",
        "unit_price_usd": "11000",
        "subtotal_usd": "9130",
        "company": "Prediktive LLC",
        "invoice_number": "0000001",
        "invoice_date": "2026-12-23",
        **overrides,
    }
    return client.post("/api/v1/invoices", files={"file": PDF}, data=data)


def test_preview_create_list_download_and_delete(client: TestClient):
    parsed = InvoiceParsed(
        company="Prediktive LLC",
        fiscal_mes="2026-12",
        quantity=0.83,
        unit_price_usd=11000.0,
        subtotal_usd=9130.0,
    )
    with temporary_app_paths():
        init_db()
        with patch("pjtracker.api.routers.invoices.parse_invoice_pdf", return_value=parsed):
            preview = client.post("/api/v1/invoices/parse-preview", files={"file": PDF})
        assert preview.status_code == 200
        assert preview.json()["company"] == "Prediktive LLC"
        assert preview.json()["subtotal_usd"] == 9130.0
        # Parse-preview saves nothing.
        assert client.get("/api/v1/invoices").json() == []

        created = _create(client)
        assert created.status_code == 200, created.text
        invoice = created.json()
        assert (invoice["company"], invoice["quantity"], invoice["unit_price_usd"], invoice["subtotal_usd"]) == (
            "Prediktive LLC",
            0.83,
            11000.0,
            9130.0,
        )
        _create(client, fiscal_mes="2026-11")

        listed = client.get("/api/v1/invoices", params={"fiscal_mes": "2026-12"}).json()
        assert [i["id"] for i in listed] == [invoice["id"]]
        assert len(client.get("/api/v1/invoices").json()) == 2

        pdf = client.get(f"/api/v1/invoices/{invoice['id']}/pdf")
        assert pdf.status_code == 200
        assert pdf.content == PDF[1]

        path = Path(invoice["pdf_path"])
        assert path.is_file()
        assert client.delete(f"/api/v1/invoices/{invoice['id']}").status_code == 204
        assert not path.exists()
        assert client.delete(f"/api/v1/invoices/{invoice['id']}").status_code == 404


def test_invoice_required_only_from_december_2026(client: TestClient):
    with temporary_app_paths():
        init_db()
        nov = client.get("/api/v1/fiscal-months/2026-11/completeness").json()
        assert (nov["invoice_required"], nov["invoices_ok"]) == (False, True)

        dec = client.get("/api/v1/fiscal-months/2026-12/completeness").json()
        assert (dec["invoice_required"], dec["invoices_count"], dec["invoices_ok"]) == (True, 0, False)

        assert _create(client).status_code == 200
        dec = client.get("/api/v1/fiscal-months/2026-12/completeness").json()
        assert (dec["invoices_count"], dec["invoices_ok"]) == (1, True)


def test_parser_computes_subtotal_when_missing():
    extracted = InvoiceExtraida(
        empresa=" Prediktive LLC ",
        data="23/12/2026",
        mes_referencia="12/2026",
        quantidade=0.83,
        preco_unitario_usd=11000.0,
        subtotal_usd=None,
    )
    with patch(
        "pjtracker.parsers.invoice_parser.extract_invoice_pdf",
        return_value=LLMExtractionResult(data=extracted),
    ):
        parsed = parse_invoice_pdf(b"%PDF")
    assert parsed.subtotal_usd == 9130.0
    assert parsed.company == "Prediktive LLC"
    assert parsed.invoice_date == "2026-12-23"
    assert parsed.fiscal_mes == "2026-12"


@pytest.mark.parametrize(
    "overrides",
    [
        {"fiscal_mes": "12/2026"},
        {"quantity": "0"},
        {"unit_price_usd": "-1"},
        {"subtotal_usd": "0"},
        {"invoice_date": "23/12/2026"},
    ],
)
def test_create_rejects_invalid_input(client: TestClient, overrides: dict):
    with temporary_app_paths():
        init_db()
        assert _create(client, **overrides).status_code == 422
        assert client.get("/api/v1/invoices").json() == []


def test_patch_moves_invoice_to_another_fiscal_month(client: TestClient):
    with temporary_app_paths():
        init_db()
        url = f"/api/v1/invoices/{_create(client).json()['id']}"

        assert client.patch(url, json={"fiscal_mes": "2027-01"}).json()["fiscal_mes"] == "2027-01"
        assert client.get("/api/v1/invoices", params={"fiscal_mes": "2026-12"}).json() == []

        # The month is required: it can be neither cleared nor malformed.
        for invalid in ("", None, "01/2027"):
            assert client.patch(url, json={"fiscal_mes": invalid}).status_code == 422
        assert client.get("/api/v1/invoices").json()[0]["fiscal_mes"] == "2027-01"

        assert client.patch("/api/v1/invoices/999", json={"fiscal_mes": "2027-01"}).status_code == 404
