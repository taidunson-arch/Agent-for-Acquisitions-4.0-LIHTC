# LIHTC audit resolution

Coverage of the December 2026 audit of commit `621fe9c`. Measurements are local development checks, not production benchmarks. No changes to tax law interpretations. The four reference deals check agreement with pinned outputs, not statutory accuracy.

## Verification results

- **Local checks passed:** workspace typecheck, 35 disposable API tests, 4 component tests, 3 worker recovery tests and 4 reference workbooks. The CI file parsed and its shell steps passed syntax checks; remote execution is unverified.
- **100 signed Millrace cases:** the analyst list returned 60,119 bytes, versus 3.34 MB for 100 deals in the audit. The viewer list returned 31,819 bytes versus about 138 KB. The committee list returned 10,019 bytes versus 12.8 KB. These fixtures and machines differ from the audit's; sizes are uncompressed JSON.
- **Query counts:** each list used one membership SELECT and one data SELECT. The audit counted 103 statements for the committee request. Committee data rows serialized to 38,816 bytes in the new test. These are application-side measurements, not physical database disk reads.
- **Outages:** the idle connection test terminated a backend only in the disposable database. The pool served a subsequent read and the API stayed up. Four simultaneous requests shared one identity lookup. A simulated outage after expiry denied access until recovery.

## Response times and resource use

- **1.1** The Python bridge calls the builder and verifier in process, reads the already loaded checked workbook, and reuses isolated Calc processes with a bounded cold fallback. Two warm Millrace calculations in development took 2.11 and 1.93 seconds versus a 4.28 second baseline here. Cold starts and recovery can take longer.
- **1.2** A verified run can be reused for identical inputs, engine version and day within one firm and deal. Display-only edits refresh labels and cached text; explicit Re-run actually recalculates. Export reads verified bytes. Neither a later date nor a failed check qualifies for ordinary reuse.
- **1.3–1.5** Per process: two slots, six waiting requests, 12-second queue wait and a separate 35-second execution budget, including cold fallback. Interactive work takes priority. Timeouts terminate process groups; missing tools report service failures rather than a bad deal. Worker tests simulate overload, hung descendants, missing tools, restarts and isolation.
- **1.6** Dashboard, Pipeline and Compare consume projected fields rather than entire deals. Viewer projections omit team-only metrics and justifications. Successful pipeline stage edits update the row and detail cache without another list read. Conflicts refresh the list.
- **1.7** One firm-filtered data query joins latest signature metadata and checks the current case index. A checksum protects against edits outside the app. Older unindexed or changed signed rows require current case data for the canonical evaluator until the next save/sign. Historical submissions are never joined. Signing and closing always independently check the full case.
- **1.8** The register returns event metadata; opening a submission retrieves only that authorized record. Concentration projects grouping inputs and reuses a bounded per-firm roll-up keyed by the exact sorted input rows. Changes in other processes are visible on the next visit. Concurrent identity lookups share one request, not permissions. Expired addresses cannot authorize access during an outage; retry guidance replaces the generic error.

## Intake and reviews

- **2.1–2.2** One model attempt with a 45-second deadline. The UI shows response progress, supports cancellation and displays distinct timeout, rate-limit, model access, provider, empty, invalid and truncated reply errors. No partial text is committed.
- **2.3** Short documents retain their text and unused capacity goes to longer documents. The 160,500-character example included 160,000 instead of 30,500. The UI identifies each omitted suffix before extraction.
- **2.4** Validate field names and types, retain repairable rows, warn on omissions, exclude overrides. Unreadable envelopes produce no draft.
- **2.5** Closed deals are refused before generation. Simultaneous requests for the same firm/deal/version share generation and one conditional write within an API process. Obsolete writes are refused even across processes. Cancellation cannot guarantee that an upstream provider will reverse work already billed.
- **2.6** Missing or disordered prompt sections fail before generation. The configured model is in the integration's supported catalog. Tests used local stand-ins only, not live credentials or credits.

## Approvals and input integrity

- **3.1–3.2** The actual signed case determines approval. No-op saves and exact reversions preserve an applicable decision, but a new decision, changed compliance status or a changed material input cannot reuse it. No manual stage elevation. Closing refreshes prior-day underwriting.
- **3.3–3.4** Model verdict, analyst exception, justification and effective verdict are distinct. Reviewers and approvers must explicitly accept exceptions. Required diligence and buy-box terms are signed. Passing and reopening requires a new submission. Open signatures from before these safeguards require resubmission; closed deals and historical decisions are preserved.
- **3.5–3.6** Version checks and transactional compare-before-write prevent lost edits. A stale save or serialization conflict prompts a refresh rather than silently overwriting or producing a generic failure.
- **4.1–4.2** Oversized inputs fail with paths, not silent truncation. The split 107-row budget preserves the same costs; a 5,000-character note survives. Unknown keys are flagged. Formula-like prefixes are cleaned.
- **4.3–4.4** Missing dates and required years prevent underwriting; dates must be valid calendar dates in ISO format. Warnings and invalid fields are surfaced. Tab changes preserve edits; navigation prompts and version checks protect unsaved work.

## Operations

- **5.1** The database pool handles idle connection errors without exiting. The disposable suite disconnects its own idle backend and checks subsequent reads. This does not make an interrupted transaction safe to retry blindly.
- **5.2** Approved and closing workbooks are stored separately when different. Downloads verify scope and content digest. Old deals with no archive offer a labeled reconstruction, not a fabricated original. Previously omitted inputs or historical workbooks cannot be recovered automatically.
- **5.3** First-admin identity is absent from tracked configuration and Python author metadata. Existing memberships persist. Missing deletes return 404. Removed unused cookie parsing dependencies, placeholder CLI code and unused document classification. No duplicate uploaded skill was present in this checkout; duplicate upload and temporary test paths are excluded. Kept the user originals, reference fixtures, post-merge script and registered non-deployable Canvas preview service and its component kit. No Git history was rewritten; previous revisions still contain prior metadata.

## Release steps

1. Apply the additive database schema before starting the new server (including workbook archives, signature links and case indexes). Back up first. No production data was edited here.
2. For an **empty** environment only, privately configure `ACQ_FIRST_ADMIN_EMAIL_SHA256` in Secrets with the SHA-256 hex digest of the operator's lowercase email before first sign-in, or invite the operator via `assign-member.mjs` against that environment. Use the verified primary address. Existing team rows disable automatic bootstrap. Development has an admin invitation; production and real sign-in have not been verified.
3. Recheck legacy open approvals, complete diligence, rerun to archive the workbook if needed, then obtain fresh signatures. Do not treat a reconstruction as an original.
4. Push the changes when authorized and confirm GitHub Actions runs on push and pull request. The local suite uses a disposable database, real workbook tools, and stand-ins for sign-in and AI. GitHub-hosted execution, live provider behavior, authenticated browser rendering and deployment were not tested here.
