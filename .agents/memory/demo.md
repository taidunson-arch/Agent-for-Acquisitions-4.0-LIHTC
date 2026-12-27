---
name: Demo portfolio isolation
description: Keep demo and real portfolios separate, including concurrent tabs
---
Keep the four-deal Demo Mode separate from live acquisitions, even when live and demo tabs are open simultaneously.
**Why:** The user accepted a one-click demonstration portfolio completely isolated from real acquisitions. A mutable shared browser setting could redirect a late write to the wrong portfolio.
**How to apply:** Use document-scoped navigation and the matching scoped API path for every new request, including raw fetches, exports and background jobs. Resolve role permissions against actual membership first.
