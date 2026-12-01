# NF fill guide page

## Goal
Add a read-only page in the frontend, at `/nfs/guia`, that shows the six NFS-e portal screenshots from the vault note `Preenchimento Nota Fiscal.md` and the service-description text. A copy button copies that text. The page is the reference to keep open while filling the NFS-e (USD client) on the city portal.

## Scope
- Do:
  - Copy the 6 screenshots into `frontend/static/guia-nf/` (renamed, in the note's order).
  - Create the route `frontend/src/routes/nfs/guia/+page.svelte`.
  - Link it from `/nfs` (header action) and from `/documentos` (new card).
  - Show the description text with a copy button.
- Don't:
  - No backend changes, no database, no `+page.server.ts`.
  - No editing of the vault note or the vault images.
  - No new navbar item. `/nfs/guia` already highlights "Documentos" because the active-route check uses `startsWith('/nfs')` ([Navbar.svelte:51-58](frontend/src/lib/components/Navbar.svelte)).
  - No zoom, lightbox or editing features.

## Complexity
Small: one new page, one folder of static images and two small link additions. Nothing else depends on it.

## Explored
- Frontend only, as agreed.
- `frontend/src/routes/documentos/+page.svelte`: card list (`docs` array).
- `frontend/src/routes/nfs/+page.svelte`: `PageHeader` with an `actions` snippet at line 440.
- `frontend/src/lib/components/PageHeader.svelte`, `Navbar.svelte`, `+layout.svelte`, `ui/button`, `ui/card`.
- `frontend/package.json` (no test runner; scripts are `dev`, `build`, `check`).
- `frontend/static/` (only `robots.txt`).
- The vault note and its 6 images, which I viewed.
- Skipped: backend, parsers and other routes. They are not involved.

## Changes
- **Where:** `frontend/static/guia-nf/` (new)
  - **What:** 6 PNGs copied from `~/Documents/VAULT/ISRAEL/CampiottiAI/Images/`, in note order:
    1. `01-emitente-tomador.png` (from `Pasted image 20261030084244`)
    2. `02-local-prestacao.png` (`…084839`)
    3. `03-servico-prestado.png` (`…084853`)
    4. `04-comercio-exterior.png` (`…084654`)
    5. `05-valores-tributacao.png` (`…085921`)
    6. `06-ibs-cbs.png` (`…085933`)
  - **How:** `cp` with new names. About 1.2 MB in total. They are served at `/guia-nf/<file>` and tracked by git. They contain the CNPJ, municipal registration, the client's NIF and the work email, which you accepted by choosing `static/`.
- **Where:** `frontend/src/routes/nfs/guia/+page.svelte` (new)
  - **What:** Page titled "Guia de preenchimento da NFS-e".
    - A `PageHeader` with a "Voltar para Notas Fiscais" button.
    - One `Card` per image: numbered title and a short caption (the portal section name, e.g. "Emitente / Tomador Serviço / Destinatário"), then the image at full width.
    - After card 3, a `Card` with the description text from the note and a "Copiar" button.
  - **How:** Static data array `steps` (title, file, alt text) rendered with `{#each}`. Plain `<img loading="lazy">` with descriptive `alt`. Existing tokens and components only (`bg-background`, `Card`, `Button`, lucide icons), no ad-hoc colours.
  - Copy button: use `navigator.clipboard.writeText` when it exists. Otherwise fall back to a hidden `textarea` plus `document.execCommand('copy')`. The prod app is served over plain http on the LAN (`http://raspi.local:4173`), which is not a secure context, so `navigator.clipboard` is undefined there. Show a sonner toast ("Texto copiado" or "Falha ao copiar").
  - Description text (verbatim from the note; the numbers are only an example, as you confirmed): "Prestação de serviços de análise e desenvolvimento de sistemas, incluindo programação e implementação de softwares, realizados para a empresa Luma Health Inc., localizada em 3 East 3rd Ave Suite 401, San Mateo, CA 94401, EUA. Pagamento via Higlobe. Valor em Dólar 4779,17. Cotação 5,5951 BRL. Spread de 0,2%."
  - Under the text, a small muted note that the value, rate and spread must be replaced for each invoice.
- **Where:** `frontend/src/routes/nfs/+page.svelte` (`PageHeader` actions, around line 441)
  - **What:** Add an outline button "Guia de preenchimento" that links to `/nfs/guia`, next to the existing "+ New NF" button.
  - **How:** An `<a>` or `Button` with an `href`, and a lucide icon.
- **Where:** `frontend/src/routes/documentos/+page.svelte` (`docs` array)
  - **What:** Add a card "Guia NFS-e" ("Como preencher a NFS-e no portal") with a lucide icon that is not already used there, linking to `/nfs/guia`.
  - **How:** One more entry in the array.

## Order
- [x] 1. Copy and rename the 6 images into `frontend/static/guia-nf/`.
- [x] 2. Create `nfs/guia/+page.svelte`. It needs step 1 to show the images.
- [x] 3. Add the link on `/nfs` and the card on `/documentos` (needs step 2 so the link works).
- [x] 4. Run `npm run check` and `npm run build` in `frontend/`, then look at the page in `npm run dev`.
- [x] 5. Run the `ctf` skill on the changes.

## Consequences
- Git will track about 1.2 MB of images that include business identifiers. Moving them later means rewriting history.
- The copy button depends on the browser fallback in step 2, because the app runs on plain http. I will check both the localhost and the LAN-http behaviour if possible.
- The images are a snapshot of the portal. If the portal layout changes, the screenshots must be replaced by hand.
- Nothing else is affected. No API, database or parser change. `pjtracker-backup` ignores `frontend/`.

## Tests
Proposed (needs your approval; per your rule I will not add anything without it):
- **No automated tests.** The frontend has no test runner (no vitest or playwright in `package.json`). The page is static content plus a clipboard call, so adding a test framework would cost more than the page.
- Checks instead: `npm run check` (types and Svelte diagnostics), `npm run build`, and a manual look at `/nfs/guia` for all 6 images, both links and the copy button.

## Done when
- `/nfs/guia` shows the 6 images in the note's order, with the description text and the copy button between images 3 and 4.
- The copy button puts the exact text on the clipboard and shows the toast, including over http on the LAN.
- `/nfs` and `/documentos` both link to the page, and "Documentos" is highlighted in the navbar on the guide page.
- `npm run check` and `npm run build` pass with no new errors.

## Open questions
- Do you approve the "no automated tests" proposal above?
