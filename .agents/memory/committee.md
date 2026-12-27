---
name: Committee revisions
description: Safety boundary for recovering approvals and retaining signed history
---
Treat an exact return to the last approved content as recoverable, not a permanent withdrawal, unless another decision intervened. Passing is an intervening decision; reactivation needs a fresh submission. Never upgrade signatures predating diligence and explicit exception acceptance to the new policy.
**Why:** Earlier signatures did not attest to these requirements. Inferring consent from a completed checklist today would misrepresent what was reviewed.
**How to apply:** Preserve historical records and closed locks. Keep unsigned changes separate from approval identity, especially when caching or archiving workbooks.
Invalidate precomputed list decisions whenever the fingerprint or blocker policy changes, even without a data migration.
**Why:** A content checksum will detect a database edit but cannot detect a different interpretation of identical content after a release.
**How to apply:** Change the guard's domain/version when policy changes and exercise older signed cases against both list and detail views. Signing must always re-evaluate the actual case.
