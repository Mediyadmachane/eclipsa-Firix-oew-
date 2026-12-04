# Architecture

```mermaid
flowchart LR
  ZIP[ZIP or local files] --> A[Source adapters]
  NASA[Optional NASA HTTPS] --> A
  A --> R[Capture original record and metadata]
  R --> N[Parse and normalize]
  N --> V[Validate fields and geometry]
  V -->|valid or partial| D[Check natural keys]
  V -->|invalid| Q[Record rejection]
  D --> DB[(PostgreSQL and PostGIS)]
  Q --> DB
  DB --> S[Run summary and JSON report]
  DB --> API[FastAPI response schemas]
  API --> UI[Future Next.js client]
```

The entry points are `backend/app/cli.py` and `backend/app/main.py`. Both use the same ingestion service. Under `backend/app`, core holds settings, db holds sessions and mappings, ingestion holds adapters, validation, normalization and persistence, and api holds catalog queries and operations. Public DTOs live in schemas.py. Migrations and tests sit beside app.

A source yields a Record with a kind, original payload and optional mapped fields. Add a source by implementing the Adapter protocol and registering a local layout or CLI command. Add a new kind only when an existing normalized schema is insufficient. Keep source-specific coordinate conventions at the mapping boundary. A future stream needs finite checkpoints, retry offsets and a run per window. No stream consumer runs today.

This is a synchronous, single-service development stack. Local documents and report details fit in memory at mentor scale. Batch size bounds database writes. For larger feeds, stream parsing and reports, move execution to a worker, and measure query plans before adding caches. Never make the browser depend on ORM objects.
