# Inventory and Reorder Policy (fictional)
Version 2.0 | Effective from 2026-10-01
- Usable stock = system quantity - reserved quantity.
- Forecast demand = routine demand + open unreserved breakdown jobs. Reserved jobs are excluded.
- BRG-204, 30 days from 2026-12-22: 12 routine + 3 breakdown = 15.
- Reorder when usable stock plus confirmed incoming supply is below forecast demand over lead time plus the reorder level.
- Order up to 45 days of forecast demand plus the reorder level, minus usable stock and confirmed incoming supply.
- Excess risk HIGH: stock cover above 180 days, or obsolete with stock on hand. MEDIUM: cover 90 to 180 days. LOW: below 90 days.
- A HIGH criticality spare with low use is not reduced without Maintenance Engineer review.
- A count mismatch must be verified before ordering.
