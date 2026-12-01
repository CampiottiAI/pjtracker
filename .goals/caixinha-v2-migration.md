# Caixinha v2 migration

## Goal
Use the new bank caixinha statements (`extratos_novos.zip`, PDFs only) as the active caixinha data, keep the old caixinha PDFs and parsed data, and add a UI button to view the old version.

## Scope
- Do: add an "old caixinha" slot to `extratos` (PDF path, saldo, entries) and keep the old files in `pdfs/` untouched.
- Do: a deterministic parser for the new format ("Atividade das Caixinhas", PDF, no LLM). Use it in parse-preview, create and replace.
- Do: a migration script that moves old caixinha data to the old slot and attaches the new PDFs as active. Run it only on a **copy** of the local db and `pdfs/` (dry run). You run it on the Pi yourself.
- Do: endpoint to download the old PDF, and a "Ver versão antiga" button in the extrato detail.
- Don't: touch main extrato PDFs, Higlobe, or fiscal-month completeness rules.
- Don't: use the CSVs in the zip.
- Don't: delete or overwrite any old file or row data.

## Complexity
Large: schema change, data migration on real data, new parser, API and UI changes.

## Explored
- `src/pjtracker/app.py`: `extratos` schema (l.195-240), `save_caixinha_pdf`, `save_extrato_entry`, `update_caixinha_pdf`, `remove_caixinha_pdf`, `delete_extrato`.
- `src/pjtracker/parsers/extrato_parser.py`, `api/routers/extratos.py` (route list), `api/services/fiscal_months.py` (only checks `caixinha_pdf_path`).
- Frontend: `routes/extratos/+page.svelte` (caixinha card ~l.855-960), `lib/api/types.ts`, `client.ts`.
- Local DB: 7 extratos (ids 1-7, fiscal_mes 2026-01..2026-07), each with an old caixinha PDF. Rows 6 and 7 hold `/home/israel/...` paths (copied from the Pi); the files exist in local `pdfs/`.
- The zip PDFs (unzipped in the scratchpad, read only): jan..out 2026.
- Skipped: `casa/`, checks, other routers.

### What the new format looks like
- Old PDF: one "Extrato de Rendimentos / Caixinhas PJ" file, one RDB total balance, entries (compra/resgate/rendimento until date).
- New PDF: "Atividade das Caixinhas". One page per caixinha: **Folha de pagamento** and **Impostos e tributos** (jan has only Impostos). Each page has a summary (saldo inicial, guardado, resgatado, rendimento, saldo final) and a daily list (Data, Transação, Valor líquido, Valor bruto, IR, IOF). Dates have no year (e.g. "30 OUT"), so the year comes from the period line.
- Long months continue the list on the next page ("Mostrando 9 de 24", then "24 de 24"). The parser joins the pages and checks the count and that saldo inicial + movements = saldo final.
- Text is clean (pypdf is already a dependency), so no LLM or OCR is needed.

## Changes
- **Where:** `app.py` `init_db` (extratos ALTER list)
  **What:** add `caixinha_old_pdf_path`, `caixinha_old_saldo_final`, `caixinha_old_entries_json`.
  **How:** same ALTER-in-try pattern as the existing columns.
- **Where:** `app.py` `delete_extrato`
  **What:** also remove the old caixinha PDF when the whole extrato is deleted.
  **How:** add `caixinha_old_pdf_path` to the path_key loop. `update_caixinha_pdf` and `remove_caixinha_pdf` stay as they are: they only touch the active slot.
- **Where:** `parsers/extrato_parser.py`
  **What:** `parse_caixinha_v2_pdf`. `parse_caixinha_pdf` detects "Atividade das Caixinhas" in the text and uses it, otherwise it falls back to the LLM path.
  **How:** pypdf text plus regex. Result is `CaixinhaParsed`: entries in the existing shape (`data, movimentacao, rendimento, valor_bruto, imposto, iof, valor_liquido`) plus a `caixinha` name field. `saldo_final` is the sum of the caixinhas' final balances, and the period comes from the "Atividade do período" line. "Rendimento do dia" rows put the amount in `rendimento`.
- **Where:** `api/routers/extratos.py`
  **What:** `GET /extratos/{id}/caixinha-old-pdf`. List/get rows already return the new columns.
  **How:** copy `download_caixinha_pdf`.
- **Where:** new `scripts/migrate_caixinha_v2.py`
  **What:** one-off, idempotent migration with `--dry-run`.
  **How:** (1) make a backup of the db and `pdfs/` (`scripts/backup.sh`) and stop if it fails. (2) Unzip into a temp dir and ignore `__MACOSX` and CSVs. (3) Map each file to an extrato by fiscal month (`fiscal_mes`). (4) If the old slot is empty, copy the `caixinha_*` columns to `caixinha_old_*` (the file stays where it is). (5) Parse the new PDF, save it with `save_caixinha_pdf`, and set the active columns. (6) Skip rows already migrated. Print a report: months migrated, months with no extrato row, old vs new saldo.
- **Where:** `frontend/src/lib/api/types.ts`, `routes/extratos/+page.svelte`
  **What:** new fields in `ExtratoEntry`. In the caixinha card, a "Ver versão antiga" button, shown only when `caixinha_old_pdf_path` exists. It shows the old saldo and entries and a download/open PDF button for `/caixinha-old-pdf`. The active view keeps its current layout. For new entries, show the `caixinha` name column.
  **How:** a toggle in the detail dialog, same table renderer as the active entries. No new routes, no SSR.
- **Where:** `docs/api/README.md`
  **What:** document the new columns, the new route and the v2 parsing.

## Order
- [x] 1. Schema columns + `delete_extrato` update (`app.py`)
- [x] 2. v2 parser + dispatch in `parse_caixinha_pdf` (check against all 10 zip PDFs)
- [x] 3. Old-PDF download route
- [x] 4. Migration script. Verify with `--dry-run`, then a real run on a copy of the local db and pdfs in the scratchpad. The real local db is not modified.
- [x] 5. Frontend types + "Ver versão antiga" button
- [x] 6. Docs
- [x] 7. Run the existing `uv run pytest` (no new tests), check the UI against the copy
- [x] 8. Write the Pi runbook (in the script's `--help` and the final message)
- Steps 2 and 4 depend on 1. Step 4 must not run before 2 works. Step 5 depends on 3.

## Consequences
- The new PDFs hold two caixinhas, so one extrato's active caixinha is now one PDF with two sections. Fiscal-month completeness is unchanged (it only checks that a PDF is attached).
- **Saldo differs between formats.** Example, Jul 2026: old saldo 110,876.86, new sum 93,608.43 + 16,067.57 = 109,676.00. The migration report will list the differences per month. It is expected that the two statements do not match exactly, but you should look at it.
- Months jan..jul have an extrato row. **Aug, Sep and Oct have no extrato row in the local db**, and `extrato_pdf_path` is NOT NULL. See open questions.
- The local db is not the Pi's db. The columns are added automatically by `init_db` on the Pi, but the migration has to be run there too, with the zip.
- Rows 6 and 7 store absolute `/home/israel/...` paths. The old-slot copy keeps the same string, so it resolves the same way the active one does today (`resolve_stored_path`).
- Hard to undo: the DB update. Mitigated by the backup and by never deleting files; reverting is moving `caixinha_old_*` back.
- The old-slot is read-only in the UI: no replace/remove buttons for it.

## Tests
None. You decided not to add tests for this task. The checks are the dry run and the manual UI check below.

## Done when
- All 10 zip PDFs parse, and the migration report shows each month's saldo.
- Local db: jan..jul have the new PDF active and the old one in the old slot. Old files in `pdfs/` are still there (same file list plus the new ones).
- The extratos page shows the new caixinha, and "Ver versão antiga" shows the old saldo, entries and PDF. The button does not appear when there is no old version.
- Existing `uv run pytest` still passes.
- The migration on the db copy gives the result above, a second run changes nothing, and the old files are byte-identical.

## Decisions
- No tests (user decision).
- Dry run only here, on a copy. The user runs the real migration on the Pi.
- Aug..Oct: migrate only months that already have an extrato row. The script reports months with no row and skips them. Same for Nov (no PDF in the zip). On the Pi the script maps by `fiscal_mes`, so any extrato rows that exist there are used.

## Result
- Dry run and a real run on a copy of the local db/pdfs worked: 7 migrated (Jan..Jul), Aug/Sep/Oct skipped (no extrato row), second run changed nothing, old files byte-identical. The real local db was not modified.
- Existing `uv run pytest`: 102 passed, 2 failed (`test_create_empty_fiscal_month_and_list_it`, `test_create_fiscal_month_is_idempotent`). They fail the same way without my changes, so they are not caused by this task.
