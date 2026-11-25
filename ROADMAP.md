# Data-first roadmap

| Milestone | Work | Gate |
|---|---|---|
| 0 | Read working specification | Requirements baseline, no legal validation |
| 1 | Initialize, inventory, traceability | Executed audit and synthetic tests; gaps identified |
| 2.1 | Authorized official collection | Source coverage and rights; all relevant portal sections discovered |
| 2.2 | Excel migration | Parent/lot review, typed values, original cell lineage and formula quarantine |
| 2.3 | Legal document extraction | Native/OCR Arabic/French, article boundaries, page evidence, all outcomes |
| 2.4 | Temporal legal corpus | Original JORT texts, amendments, effective dates, scope and transition rules |
| 2.5 | Procurement model | Contracts, actors, committees, lifecycle events, evidence, confidentiality |
| 2.6 | Rules and deadlines | Typed registry, decimal arithmetic, calendars, trigger evidence, boundary tests; only approved rules active |
| 2.7 | Retrieval preparation | Trilingual benchmark, versioned chunks, candidate and validated indexes |
| 2.8 | Validation and release | Review, test results, secure stores, restore, frozen manifest, no unresolved mandatory gate without approved exception |
| 3 | Application architecture | Blocked until data foundation accepted |
| 4 | Application implementation | Out of scope |

Use PostgreSQL and Qdrant as provisional choices only; no need for GIS or OWL unless justified. Implement collection and preparation independently with bounded resources. No live collection before access authorization. For weekday portal monitoring, implement a candidate-change workflow; legal activation requires designated reviewer approval. Never silently treat an unavailable AFI manual as a public legal source.
