# Architecture Decision Records (ADRs)


Summary of major decisions:
- **ADR-001:** Build Project 2 (`trade-payment-exception-agent`) first over Project 1 (stronger Agentic AI fit, zero OCR/Docker blocker, multi-module design).
- **ADR-002:** Ship honest structural subset XSDs matching real ISO 20022 namespaces with drop-in seam for official schemas.
- **ADR-003:** Strict multi-module package (`77` small Python modules connected via Pydantic v2 contracts, `Decimal` math everywhere).
- **ADR-004:** Zero-dependency `local-checkpointed` workflow runner + lazy-imported `LiteLLMClient` adapter so all deterministic/safety gates run locally without faking `langgraph`/`litellm` usage.
