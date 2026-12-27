# Agent for Acquisitions 4.0 LIHTC

LIHTC mirror of the market-rate Agent for Acquisitions 4.0 (GitHub: taidunson-arch/Agent-for-Acquisitions-4.0): pipeline, deal workbench, compliance battery, buy boxes, deal-package intake and Excel model export for 9% and 4% bond deals.

## Run & Operate

- Managed workflows: `artifacts/api-server: API Server`, `artifacts/lihtc-agent: web`
- `pnpm run typecheck`
- `pnpm --filter @workspace/api-spec run codegen` after editing `lib/api-spec/openapi.yaml`
- `pnpm --filter @workspace/db run push` (development only)
- Model regression: `python3 artifacts/api-server/lihtc/scripts/run_regression.py` (required after changing build or verify scripts)

## Where things live

- `artifacts/api-server/lihtc/` — the user's `building-lihtc-excel-model` skill (builder, verifier, references). Source of truth for all underwriting math.
- `artifacts/api-server/lihtc/engine.py` — runs build + verify and reads results back from the workbook
- `artifacts/api-server/src/routes/deals.ts`, `src/lib/` — API, required-input gate, AI extraction and review
- `lib/db/src/schema/lihtc.ts` — deals and buy boxes, private per signed-in user
- `artifacts/lihtc-agent/src/` — web workbench

## Architecture decisions

- No §42 math is reimplemented in TypeScript, so screen figures and the Excel model cannot drift. LibreOffice (system dependency) recalculates each build.
- The AI only extracts stated inputs and comments on results; it never produces numbers or verdicts.
- A workbook that fails verifier QC is never exported. Compliance FAILs are deal findings, not QC failures.
- Spec strings have a leading "=" stripped to prevent spreadsheet formula injection.

## Not yet ported from 4.0

Committee sign-off, team roles/firms, markets, strategy, portfolio risk, learning, execution/operations, IC slide deck and films.
