# Agent for Acquisitions 4.0 LIHTC

LIHTC mirror of the market-rate Agent for Acquisitions 4.0 (GitHub: taidunson-arch/Agent-for-Acquisitions-4.0): pipeline, deal workbench, compliance battery, buy boxes, deal-package intake and Excel model export for 9% and 4% bond deals.

## Run & Operate

- Managed workflows: `artifacts/api-server: API Server`, `artifacts/lihtc-agent: web`
- `pnpm run typecheck`
- `pnpm --filter @workspace/api-spec run codegen` after editing `lib/api-spec/openapi.yaml`
- `pnpm --filter @workspace/db run push` (development only)
- `pnpm --filter @workspace/api-server run test:access` — role, sign-off, locking and first-admin checks on a throwaway database (about 90s; required after changing access, committee or deal routes)
- Worker failure checks: `cd artifacts/api-server && node --test test/worker.test.mjs` (isolated tool stand-ins)
- Model regression: `python3 artifacts/api-server/lihtc/scripts/run_regression.py` (required after changing build or verify scripts)

## Where things live

- `artifacts/api-server/lihtc/` — the user's `building-lihtc-excel-model` skill (builder, verifier, references). Source of truth for all underwriting math.
- `artifacts/api-server/lihtc/engine.py` — runs build + verify and reads results back from the workbook
- `artifacts/api-server/src/routes/deals.ts`, `src/lib/` — API, required-input gate, AI extraction and review
- `lib/db/src/schema/lihtc.ts` — firm-scoped deals, buy boxes, members, activity, committee signatures (the `owner` column holds the firm)
- `artifacts/lihtc-agent/src/` — web workbench

## Architecture decisions

- No §42 math is reimplemented in TypeScript, so screen figures and the Excel model cannot drift. LibreOffice (system dependency) recalculates each build.
- The AI only extracts stated inputs and comments on results; it never produces numbers or verdicts.
- A workbook that fails verifier QC is never exported. Compliance FAILs are deal findings, not QC failures.
- Spec strings have a leading "=" stripped to prevent spreadsheet formula injection.

## Portfolio concentration

`GET /api/portfolio` applies the skill's `portfolio_rollup.concentration()` (via `lihtc/rollup.py`) to stored results of the firm's underwritten, non-Passed deals. Viewers have no access.

## Team access and committee

- Invitation only. `ACQ_FIRST_ADMIN_EMAIL_SHA256` (SHA-256 of the lowercase email) activates the first admin; after that use the Team page, or `node artifacts/api-server/assign-member.mjs <email> <role>`.
- Permissions live in `artifacts/api-server/src/lib/access.ts`; signature rules in `src/lib/committee.ts`. Every query must filter by firm.
- Submit, review and approve are three different people. IC Approved comes only from approval; Closed needs a current approval and an approver. Signed deals cannot be deleted.

## Not yet ported from 4.0

Markets, strategy, learning, execution/operations, IC slide deck and films.

## Audit checks and rollout

See `AUDIT-RESOLUTION.md` for release steps, coverage and limitations. Keep the bootstrap hash in Secrets, never in tracked configuration. The API suite includes AI and identity stand-ins, list payload limits and idle connection recovery. Run `pnpm --filter @workspace/lihtc-agent run test:inputs` for workbench, list and intake component tests. Push and PR checks are defined in `.github/workflows/checks.yml`.

## Demo Mode

Open Demo Mode from the signed-in sidebar or empty dashboard. The first visit creates the four fictional, checked workbooks atomically in a separate practice portfolio per firm. Repeat visits keep edits and deletions. Exit returns to the live dashboard. Normal permissions apply; membership management is live only. Do not use real documents for demos. No AI request is required for setup; optional AI actions use the usual integration.
