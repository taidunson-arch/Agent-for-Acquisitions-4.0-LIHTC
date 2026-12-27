---
name: Excel worker lifecycle
description: Local Calc startup race and long-term document identity
---
Wait for the blank spreadsheet to actually open before forwarding a conversion, and keep one profile and HOME per firm-specific slot. A listener alone did not stay alive between conversions here.
**Why:** Starting Calc and converting concurrently on a fresh profile produced competing processes and an occasional hang. An isolated anchor let repeated conversions reuse one process without a network listener.
**How to apply:** Test cold startup as well as multiple warm conversions on the target LibreOffice installation. Keep a separate cold fallback within the same total timeout.

Keep approval and closing copies distinct, even if they produce the same signed revision.
**Why:** A later day or deliberate rerun may produce different workbook bytes without a material change to the decision.
**How to apply:** Never substitute a rebuild for either archive. Make any pre-archive reconstruction explicit.
