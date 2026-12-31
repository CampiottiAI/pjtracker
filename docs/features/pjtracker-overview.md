# pjtracker — project overview

## Summary
pjtracker is a tracker for the fiscal documents of a Brazilian PJ (Pessoa Jurídica, a small company). You upload PDFs and receipt images. An LLM, with OCR or text parsing as a fallback, extracts the fields. The data is stored in SQLite and the PDFs on disk. A dashboard shows what is still missing for each **fiscal month** (`YYYY-MM`, the accounting month a document belongs to). It also tracks household finances (Casa, Carros) and compares owner withdrawals (saques) against household costs (Fluxo). It runs as a FastAPI backend plus a SvelteKit frontend, typically on a Raspberry Pi on the LAN, with no authentication.

Terms used below:
- **NF**: nota fiscal, an invoice the company issues. These are in USD with a BRL conversion.
- **Boleto**: a Brazilian payment slip.
- **DARF**: a federal tax payment slip.
- **IRPJ/CSLL**: quarterly corporate taxes.
- **Extrato**: a bank statement. A **caixinha** is a savings pocket. **Higlobe** is a foreign-currency account.
- **Saque**: a BRL withdrawal from the company.
- **Parse-preview**: an upload step that extracts fields without saving anything.

## How it works
1. **Startup.** FastAPI mounts 14 routers under `/api/v1` ([src/pjtracker/api/main.py:26-55](src/pjtracker/api/main.py)). The lifespan hook calls `init_db()` ([src/pjtracker/app.py:16](src/pjtracker/app.py)). That creates `pdfs/` and `images/` and runs `CREATE TABLE IF NOT EXISTS` plus `ALTER TABLE ... ADD COLUMN` migrations that ignore "already exists" errors. There is no migration framework.
2. **Upload is always two steps.**
   - `POST /<domain>/parse-preview` extracts fields and saves nothing, for example [nfs.py:38](src/pjtracker/api/routers/nfs.py).
   - After the user confirms, `POST /<domain>` re-parses the file and saves it, for example [nfs.py:67](src/pjtracker/api/routers/nfs.py). It does not trust the preview, so the server re-extracts.
3. **Extraction is LLM-first, with a fallback.**
   - The LLM is Maritaca (OpenAI-compatible Responses API). It gets the PDF as base64 and a Pydantic schema, and returns structured output ([llm_extraction.py:399](src/pjtracker/llm_extraction.py)).
   - Defaults: model `s5`, service tier `default` (standard), timeout 600 s, 2 retries ([llm_extraction.py:20-22,381-392](src/pjtracker/llm_extraction.py)).
   - If a field comes back empty, the parser falls back to a text parser (NFs, [nf_parser.py:294](src/pjtracker/parsers/nf_parser.py)) or to EasyOCR (boletos and DARFs, [boleto_parser.py:132](src/pjtracker/parsers/boleto_parser.py)).
   - Each result carries `source`: `llm`, `merged` or `fallback`.
   - Results are cached in memory by file hash, 16 entries, so a preview followed by a save does not call the LLM twice ([parse_cache.py](src/pjtracker/parsers/parse_cache.py)).
4. **Saving.** Helpers in `app.py` write the PDF to `pdfs/` and the row to SQLite. Duplicates are blocked by a unique index:
   - NFs: (date, verification code, USD).
   - Boletos, DARFs, IRPJ/CSLL and extratos: a `content_hash`.
   
   On a duplicate the file is deleted and the API returns **409** with `code` such as `duplicate_nf` ([errors.py](src/pjtracker/api/errors.py)).
5. **Receipt matching** (boletos, DARFs, IRPJ/CSLL). A receipt image is parsed for its barcode. The digits are compared with the document's barcode and `receipt_match_status` becomes `match` or `mismatch` ([boletos.py:28-31,141-153](src/pjtracker/api/routers/boletos.py)). `GET /boletos/{id}/barcode-diff` returns a text diff for mismatches.
6. **Completeness.** `month_completeness()` ([services/fiscal_months.py:61](src/pjtracker/api/services/fiscal_months.py)) counts documents per fiscal month. A month is complete when it has:
   - at least 2 NFs (3 from 2027-01);
   - 1 boleto with a receipt;
   - 1 DARF with a receipt;
   - 1 extrato with a caixinha;
   - on quarter-ending months (03, 06, 09, 12) only, 1 IRPJ/CSLL with a receipt.
   
   Higlobe is reported but is not required.
7. **Fluxo** (the home page). `build_fluxo()` ([services/fluxo.py:60](src/pjtracker/api/services/fluxo.py)) combines three things:
   - the withdrawals total, against a target of R$ 50,000 ([app.py:263](src/pjtracker/app.py));
   - the household split, from Casa;
   - the company remainder.
   
   The remainder is the extrato's final balance if one exists. Otherwise it is estimated as NF income − taxes − withdrawals.
8. **Casa and Carros** are not in SQLite. They are JSON files under `data/casa/` (`bills_history.json`, `fixed_bills.json`, `people.json`, `cars.json`, `maintenance/records.json`). The split math is in [casa/bills_logic.py](src/pjtracker/casa/bills_logic.py). Maintenance quotes are parsed and analysed by the LLM ([maintenance_parser.py](src/pjtracker/parsers/maintenance_parser.py)).
9. **Deadline checks (CLI).** `pjtracker-check` runs registered checks ([checks/registry.py](src/pjtracker/checks/registry.py)). Failures are emailed by Gmail SMTP, and the exit code is 1 if any check failed.
   - *Pro-labore*: from day 5, expect a withdraw of about R$ 1,442.69 whose notes contain "prolabore" ([prolabore.py](src/pjtracker/checks/prolabore.py)).
   - *Previous-month DARF receipt*: it is OVERDUE after day 20 ([darf_receipt.py](src/pjtracker/checks/darf_receipt.py)).
10. **Frontend.** SvelteKit with client-side fetching only. Every endpoint has one function in [frontend/src/lib/api/client.ts](frontend/src/lib/api/client.ts). Vite proxies `/api` to `127.0.0.1:8000` ([vite.config.ts](frontend/vite.config.ts)).

## Diagram
```mermaid
flowchart LR
  U[Browser: SvelteKit] -->|/api/v1 via Vite proxy| API[FastAPI routers]
  API --> SVC[api/services: completeness, fluxo, paths]
  API --> PAR[parsers/*]
  PAR -->|1st| LLM[Maritaca LLM]
  PAR -->|fallback| OCR[EasyOCR / pypdf text]
  API --> APP[app.py: CRUD + file saving]
  APP --> DB[(pjtracker.db)]
  APP --> FILES[pdfs/ + images/]
  API --> CASA[casa/*.py] --> JSON[data/casa/*.json]
  CRON[cron: pjtracker-check] --> APP
  CRON -->|failures| MAIL[Gmail SMTP]
```

```mermaid
sequenceDiagram
  participant UI
  participant API
  participant LLM
  participant DB
  UI->>API: POST /boletos/parse-preview (PDF)
  API->>LLM: extract (cached by hash)
  API-->>UI: value, dates, barcode, source
  UI->>API: POST /boletos (PDF, fiscal_mes, optional receipt)
  API->>LLM: parse again (cache hit)
  API->>DB: insert, or 409 duplicate_boleto
  API-->>UI: saved row with receipt_match_status
```

## How to run
Setup: `uv sync` for the backend, and `cd frontend && npm install` for the frontend. The Maritaca key must be in the `MARITACA_API_KEY` env var or on the first line of `.token` at the repo root.

| Goal | Command |
|------|---------|
| Dev (API + Vite, both reload) | `./scripts/dev.sh`, then open http://localhost:5173 (Vite's default port **(not verified)**) |
| API only | `uv run uvicorn pjtracker.api.main:app --reload` (port 8000; Swagger at `/docs`) |
| Production (Pi/LAN) | `./scripts/prod.sh` (frontend preview on `:4173`, API on `127.0.0.1:8000`) |
| systemd service on a Pi | `./scripts/install-service.sh` (unit `pjtracker`; logs: `sudo journalctl -u pjtracker -f`) |
| Tests | `uv run pytest` |
| Deadline checks | `uv run pjtracker-check --dry-run [--force-all] [--date YYYY-MM-DD]` |
| Backup / restore | `./scripts/backup.sh` (rclone to Google Drive), `./scripts/restore.sh`. The UI has a download-backup button (`POST /backups/download`). |

`prod.sh` builds the frontend only if no build exists. Set `PROD_BUILD=1` to force a rebuild.

## Inputs
| Name | Type | Required | Description |
|------|------|----------|-------------|
| `MARITACA_API_KEY` or `.token` | string | yes (for parsing) | LLM key. The env var wins over the file. |
| `MARITACA_MODEL` / `MARITACA_SERVICE_TIER` / `MARITACA_BASE_URL` / `MARITACA_TIMEOUT_SECONDS` | string | no | Defaults: `s5.1`, `default`, `https://chat.maritaca.ai/api`, 600. |
| `PJTRACKER_OCR` | `0`/`false`/`off` | no | Disables EasyOCR, so parsing is LLM-only ([ocr.py:25](src/pjtracker/parsers/ocr.py)). |
| `PJTRACKER_DB_PATH` | path | no | Relocates the DB, `pdfs/` and `images/`. **Only honoured by the `pjtracker-check` CLI and the backup scripts, not by the API** (see Limits). |
| `PJTRACKER_SMTP_USER`, `_SMTP_PASSWORD`, `_ALERT_TO` | string | for email | Alert email. Optional: `_ALERT_FROM`, `_SMTP_HOST` (smtp.gmail.com), `_SMTP_PORT` (587). |
| `PROD_HOST`, `PROD_PORT`, `API_PORT`, `DEV_HOST` | string/int | no | Script bindings. |
| `PUBLIC_API_BASE_URL` | URL | no | Frontend; leave empty to use same-origin `/api/v1`. |
| Uploaded files | multipart | per route | PDFs or images. JSON bodies are used for patches such as `fiscal_mes`. |

## Outputs
The API returns mostly raw DB rows as JSON. Parse-preview returns the extracted fields plus `source`. Files are served by download routes (`/{id}/pdf`, `/receipt`, `/images/{id}`), so the UI never uses stored `pdf_path` values directly. Other outputs:
- A per-month zip: `GET /fiscal-months/{fm}/pack` (NFs, NF images and extratos only).
- A backup tarball.
- The CLI report text, plus an alert email on failure.

Endpoint groups ([docs/api/README.md](docs/api/README.md) has the full contract):

| Area | Prefix |
|------|--------|
| NFs | `/nfs` (also `/{id}/spread`, `/images`) |
| Boletos / DARFs | `/boletos`, `/darfs` (also `/fields`, `/receipt`, `/barcode-diff`; boletos also have `/reprocess`) |
| IRPJ/CSLL | `/irpj-csll` (also an `/attachment-pdf`) |
| Extratos | `/extratos` (`/extrato-pdf`, `/caixinha`, `/higlobe`) |
| Withdraws | `/withdraws` |
| Fiscal months | `/fiscal-months` (`/completeness`, `/pack`) |
| Fluxo and analytics | `/fluxo`, `/fluxo/series`, `/analytics/nf-series` |
| Casa and Cars | `/casa` (`/people`, `/fixed-bills`, `/months`, `/workspace`, `/compute-split`), `/cars` (`/maintenance`) |
| Receipts | `/receipts/parse-preview` |
| Health and backup | `/health`, `/ready`, `/backups/download` |

## Errors
| Error | Cause | How to fix |
|-------|-------|------------|
| 422 `fiscal_mes must be YYYY-MM` | Bad month format | Send `2026-03`. |
| 422 `Empty PDF` / `Empty image` | Zero-byte upload | Re-select the file. |
| 422 `Could not extract USD and/or rate from PDF` | NF parse failed on both LLM and fallback | Check the PDF. Check `/ready` for the LLM key. |
| 422 receipt needs `receipt_date` | Receipt has no readable datetime | Send `receipt_date` (and `receipt_time`). |
| 409 `duplicate_nf` / `duplicate_boleto` … | The unique index already has the document | Open the existing one (`existing_id` is returned for NFs). |
| 404 `... not found` / `PDF file not found` | Unknown id, or the file is missing on disk | Restore from backup. `resolve_stored_path` already remaps stale absolute paths. |
| LLM error (not an HTTP error) | No key, timeout or no structured output | The error is swallowed into `LLMExtractionResult.error` and the fallback parser runs. With no key, extraction quality drops silently. |
| 504 / 500 on backup download | `backup.sh` took over 5 minutes or failed | See the server log: "Backup script failed". |
| `pjtracker-check` "Cannot send email" | SMTP env vars missing | Set the `PJTRACKER_SMTP_*` and `PJTRACKER_ALERT_TO` variables. |

## Logs
- Standard `logging` is used: EasyOCR init and OCR failures ([ocr.py](src/pjtracker/parsers/ocr.py)) and backup failures ([services/backups.py](src/pjtracker/api/services/backups.py)). There is no central logging config, so output goes to uvicorn's stderr, or to journald under systemd.
- `GET /api/v1/ready` reports `database`, `llm_key_configured` and `token_file_exists`. `prod.sh` polls it at startup, and the navbar polls it too.
- The `pjtracker-check` report prints `[PASS|FAIL|OVERDUE] check_id [fiscal_mes]: message` to stdout. Use a cron redirect to keep it.

## Critical steps
- **Writing to SQLite and `pdfs/`.** The PDF is saved before the row insert, and it is removed if the insert is rejected as a duplicate. A crash in between leaves an orphan file.
- **LLM calls** cost money and can take minutes if the `flex` tier is enabled. Never call them from tests; mock the parsers (`tests/test_api.py` pattern).
- **Deletes** remove the row and its files ([app.py](src/pjtracker/app.py) `delete_*`). The UI asks for confirmation, but the API does not.
- **Backups** cover `pjtracker.db`, `pdfs/` and `images/` only. **`data/casa/` (household and cars) is not included** and is git-ignored, so it has no backup in the repo's scripts **(not verified for rclone beyond `backup.sh`'s header)**.
- **There is no auth.** Anything on the LAN can read, change or delete data.

## Examples
**Normal.** Upload an NF PDF, check the preview, then save:
- `POST /api/v1/nfs/parse-preview` returns `{"company":"…","usd":1000,"rate":5.2,"spread":3.0,"source":"llm","brl":{...}}`.
- `POST /api/v1/nfs` with `fiscal_mes=2026-03` returns the saved row.
- `GET /api/v1/fiscal-months/2026-03/completeness` then shows `nfs_count` go up.

The BRL math ([nf_parser.py:248](src/pjtracker/parsers/nf_parser.py)) is `brl_no_spread = usd*rate` and `brl_with_spread = usd*rate*(1 - spread/100)`. A missing spread defaults to 3%.

**Failing.** Upload the same NF twice. The second `POST /nfs` returns 409 with `{"detail":{"detail":"A nota fiscal with the same date, verification code, and USD already exists.","code":"duplicate_nf","existing_id":7}}`.

## Important files
- `src/pjtracker/app.py` (2083 lines): SQLite schema, migrations, file paths and every CRUD helper. This is the source of truth for persistence.
- `src/pjtracker/llm_extraction.py`: Maritaca client, extraction schemas, normalisers.
- `src/pjtracker/parsers/`: per-document parsers (`nf`, `boleto`, `darf`, `irpj_csll` reuses DARF, `extrato`, `maintenance`), `ocr.py`, `parse_cache.py`, `barcode_diff.py`.
- `src/pjtracker/api/routers/`: thin HTTP layer, one file per domain.
- `src/pjtracker/api/services/`: `fiscal_months` (completeness and zip pack), `fluxo`, `withdraws`, `casa`, `analytics`, `paths` (stored-path resolution), `backups`.
- `src/pjtracker/casa/`: household and cars JSON storage and split logic.
- `src/pjtracker/checks/`: deadline checks, runner, email notifier, CLI.
- `frontend/src/lib/api/client.ts` and `types.ts`: the only place the UI calls the API.
- `frontend/src/lib/components/BoletoLikePage.svelte`: shared page for boletos and DARFs.
- `scripts/`: dev, prod, backup, restore, systemd install and uninstall, `import_casa_data.py`.
- Other docs: `SYSTEM.md` (product narrative), `docs/api/README.md`, `docs/backend-migration/`.

## Limits and known issues
- **`PJTRACKER_DB_PATH` mismatch.** AGENTS.md says it relocates the DB, `pdfs/` and `images/`. In the code, `DB_PATH`, `PDF_DIR` and `IMAGES_DIR` are fixed at import ([app.py:10-13](src/pjtracker/app.py)). Only the CLI patches them after import ([checks/cli.py:36-44](src/pjtracker/checks/cli.py)). The API ignores the variable, but the backup route passes it to `backup.sh`.
- AGENTS.md lists `src/pjtracker/streamlit/`, but that folder is not in the git tree. The Streamlit UI is legacy and not to be extended. Some dependencies (`plotly`, `st-img-pastebutton`) look like leftovers **(not verified)**.
- The parse cache is per process and in memory. It is lost on restart and not shared between workers.
- Schema changes use try/except `ALTER TABLE`, with no versioning.
- Completeness counts rows, not content. An NF with the wrong fiscal month still counts toward the month it was assigned to.
- The zip pack contains only NFs, NF images and extratos, not boletos, DARFs or IRPJ/CSLL.
- The pro-labore check hard-codes R$ 1,442.69, and the withdraw target of R$ 50,000 is a constant. Both need a code change to adjust.
- Casa defaults assume two people with ids `rael` and `fer` (60/40 split) and a primary person `rael` ([casa/storage.py](src/pjtracker/casa/storage.py), [services/casa.py](src/pjtracker/api/services/casa.py)).
- The UI is Portuguese, and the API error messages are mostly English.
