# Trade & Payment Exception Workflow

See the [combined portfolio workflow diagram](../../PROJECT_WORKFLOWS.md#project-2--trade--payment-exception-assistant).

![Trade & Payment Exception Assistant Workflow Diagram](workflow-diagram.svg)

```mermaid
flowchart TD
  A[SWIFT MT / ISO 20022 messages] --> B[XXE-safe parse + subset XSD validation]
  B --> C[Canonical records + input hashes]
  C --> D[Decimal-based deterministic reconciliation]
  D -->|No exceptions| E[Resolved; zero LLM calls]
  D -->|Exceptions| F[Typed exception classification]
  F --> G[Read-only evidence pack + BM25 runbooks]
  G --> H[Bounded investigation and repair proposal]
  H --> I[Repair value-binding + schema validation + simulated rerun]
  I --> J[Awaiting human]
  J --> K[Maker-checker If-Match approval]
  K --> L[Idempotent mock executor]
  K --> M[(SQLite checkpoint + append-only audit)]
  L --> M
```

No payment rail is called. An approved workflow applies only a validated, hash-bound proposal to the local mock executor.
