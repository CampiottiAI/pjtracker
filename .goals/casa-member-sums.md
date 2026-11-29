# Casa: sum for each member

## Goal
In the Acerto card on `/casa`, show for each member (selected month only) what is assigned to them: all their expenses (split and personal) plus their share of the cards.

## Scope
- Do: per-person total in the Acerto card; one backend source of truth reusing the logic the primary person already has.
- Don't: change the split math, the Home summary, the saved month format, or the Streamlit UI.

## Complexity
Small: one backend helper + payload field, one type, one UI block. No schema change.

## Explored
- `src/pjtracker/casa/storage.py` (`compute_amounts_from_inputs`, `primary_assigned_brl`)
- `src/pjtracker/api/services/casa.py` (`build_split_payload`)
- `frontend/src/routes/casa/+page.svelte` (Acerto card, `split` state), `frontend/src/lib/api/types.ts` (`CasaSplitPayload`)
- `tests/test_casa_logic.py` (existing tests for `primary_assigned_brl`)
- Skipped: cars, fluxo, analytics, docs/api (checked below).

## Findings
`primary_assigned_brl` already computes exactly the requested number for the primary person (rael):
`amounts[i] + personal (non-split) expenses[i] + max(0, nubank_per_person[i])`.
`amounts[i]` = fixed bills + split expenses paid by that person. Negative card share (reimbursement) counts as 0, as it does today.
So the work is generalising it to every member.

## Changes
- **Where:** `src/pjtracker/casa/storage.py`
  - **What:** new `assigned_brl_per_person(person_ids, amounts, other_expenses, nubank_per_person) -> list[float]`; `primary_assigned_brl` becomes a lookup of it.
  - **How:** same formula, looped over all people. Behavior of `primary_assigned_brl` unchanged.
- **Where:** `src/pjtracker/api/services/casa.py` (`build_split_payload`)
  - **What:** add `assigned_per_person` (BRL list, same order as `person_ids`) to the payload.
  - **How:** call the new helper.
- **Where:** `frontend/src/lib/api/types.ts` (`CasaSplitPayload`)
  - **What:** add `assigned_per_person: number[]`.
- **Where:** `frontend/src/routes/casa/+page.svelte` (Acerto card, `{#if split}` block)
  - **What:** one row per member: "<Name> total" with the BRL value, above the existing "no cartão" rows.
  - **How:** loop over `split.person_names` with `split.assigned_per_person[i]`.
- **Where:** `docs/api/README.md`: no change; it does not document the split payload fields.

## Order
- [x] 1. Backend helper + payload field
- [x] 2. Type + UI block (needs 1)
- [x] 3. (dropped: docs do not cover the payload)
- [x] 4. Run the tests and check `/casa` in the browser

## Consequences
- Existing API consumers get one extra field; nothing is removed.
- The Home summary (`primary_share_brl`) keeps its value: same formula.
- The number updates live because `/casa/compute` already recomputes the split on every edit.
- Easy to undo, no data change.

## Tests (proposed, awaiting approval; per wtt)
1. **Add** `test_assigned_per_person_all_members` (`tests/test_casa_logic.py`): same inputs as `test_primary_assigned_includes_paid_card_and_personal` → `[1580.0, 540.0]` (fer: 200 + 40 personal + 300 card).
2. **Add** `test_assigned_per_person_ignores_negative_card`: reimbursement person counts card as 0.
3. **Add** one API check in `tests/test_casa_api.py`: workspace/compute payload has `assigned_per_person` with the right length.
- Existing `primary_assigned_*` tests stay unchanged and must still pass.

## Done when
- `uv run pytest` passes.
- On `/casa`, each member's total shows in Acerto and matches paid + personal + positive card share.
- Changing a percentage or an expense updates the totals.

## Open questions
- None.
