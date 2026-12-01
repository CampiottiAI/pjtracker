#!/usr/bin/env python3
"""Move old caixinha data to the "old" slot and attach the new-format PDFs.

For each PDF in the zip (new "Atividade das Caixinhas" format):
  - find the extrato whose fiscal_mes matches the PDF's period end (YYYY-MM)
  - copy caixinha_pdf_path / saldo / entries to caixinha_old_* (file stays in pdfs/)
  - save the new PDF and make it the active caixinha

Nothing is deleted. Already-migrated rows (old slot filled) are skipped, so it is
safe to run twice. Months without an extrato row are reported and skipped.

Usage (from the repo root):
  uv run python scripts/migrate_caixinha_v2.py extratos_novos.zip --dry-run
  uv run python scripts/migrate_caixinha_v2.py extratos_novos.zip
  # --root DIR: folder that holds pjtracker.db and pdfs/ (default: repo root)
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import pjtracker.app as app
from pjtracker.parsers.extrato_parser import is_caixinha_v2, parse_caixinha_v2_pdf


def _fmt(v: float | None) -> str:
    return "-" if v is None else f"{v:,.2f}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zip_path", type=Path)
    ap.add_argument("--root", type=Path, default=app.PROJECT_ROOT)
    ap.add_argument("--dry-run", action="store_true", help="parse and report only; write nothing")
    args = ap.parse_args()

    root = args.root.resolve()
    db_path = root / "pjtracker.db"
    if not db_path.is_file():
        print(f"DB not found: {db_path}", file=sys.stderr)
        return 1
    app.PROJECT_ROOT, app.DB_PATH, app.PDF_DIR = root, db_path, root / "pdfs"

    with zipfile.ZipFile(args.zip_path) as zf:
        pdfs = {
            Path(n).name: zf.read(n)
            for n in zf.namelist()
            if n.lower().endswith(".pdf") and "__MACOSX" not in n and not Path(n).name.startswith(".")
        }
    if not pdfs:
        print("No PDFs in the zip.", file=sys.stderr)
        return 1

    parsed = {}
    for name, data in sorted(pdfs.items()):
        if not is_caixinha_v2(data):
            print(f"SKIP {name}: not the new caixinha format")
            continue
        parsed[name] = (data, parse_caixinha_v2_pdf(data))

    if not args.dry_run:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = db_path.with_name(f"pjtracker.db.bak-caixinha-v2-{stamp}")
        with sqlite3.connect(db_path) as src, sqlite3.connect(backup) as dst:
            src.backup(dst)
        print(f"DB backup: {backup}")
        app.init_db()

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(extratos)")}
    has_old = "caixinha_old_pdf_path" in cols
    migrated = skipped = 0

    print(f"{'file':<20}{'month':<9}{'extrato':<9}{'old saldo':>14}{'new saldo':>14}  result")
    for name, (data, p) in parsed.items():
        fiscal = datetime.strptime(p.period_end, "%d/%m/%Y").strftime("%Y-%m")
        rows = conn.execute("SELECT * FROM extratos WHERE fiscal_mes = ?", (fiscal,)).fetchall()
        if len(rows) != 1:
            why = "no extrato row" if not rows else f"{len(rows)} extrato rows (ambiguous)"
            print(f"{name:<20}{fiscal:<9}{'-':<9}{'-':>14}{_fmt(p.saldo_final):>14}  SKIPPED: {why}")
            skipped += 1
            continue
        row = dict(rows[0])
        if has_old and row.get("caixinha_old_pdf_path"):
            print(f"{name:<20}{fiscal:<9}{row['id']:<9}{_fmt(row['caixinha_saldo_final']):>14}{_fmt(p.saldo_final):>14}  SKIPPED: already migrated")
            skipped += 1
            continue
        print(f"{name:<20}{fiscal:<9}{row['id']:<9}{_fmt(row['caixinha_saldo_final']):>14}{_fmt(p.saldo_final):>14}  "
              + ("would migrate" if args.dry_run else "migrated"))
        migrated += 1
        if args.dry_run:
            continue

        new_path = app.save_caixinha_pdf(data, p.period_start, p.period_end)
        try:
            with conn:
                conn.execute(
                    """
                    UPDATE extratos SET
                        caixinha_old_pdf_path = caixinha_pdf_path,
                        caixinha_old_saldo_final = caixinha_saldo_final,
                        caixinha_old_entries_json = caixinha_entries_json,
                        caixinha_pdf_path = ?, caixinha_saldo_final = ?,
                        caixinha_entries_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        str(new_path),
                        p.saldo_final,
                        json.dumps(p.entries),
                        datetime.now().astimezone().isoformat(),
                        row["id"],
                    ),
                )
        except Exception:
            new_path.unlink(missing_ok=True)
            raise

    print(f"\n{'DRY RUN - ' if args.dry_run else ''}migrated: {migrated}, skipped: {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
