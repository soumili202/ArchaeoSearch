# ArchaeoSearch

## Vision
An archaeological discovery platform that makes fragmented evidence easier to
search, compare and trace to its source. It should grow into a computational
archaeology research workbench.

It is also the owner's engineering laboratory. When the goals conflict, product
needs win. The first user is the owner, a student and researcher.

## Phases
1. Discovery: ingest, normalize, search and filter real museum records.
2. Inscriptions: transcriptions, sign lists, sequence search, alternative
   readings, field-level evidence.
3. Computational archaeology: comparison, statistics, motif associations.
4. AI-assisted research: semantic and multimodal search, grounded assistance.

## Confirmed decisions
- Python and FastAPI, as a simple modular application.
- Sources: the Met API first, Cleveland second.
- Initial focus is Indus seals. The model must not be limited to seals, the
  Indus civilization or inscribed objects.
- Every record keeps its source, source identifier, original link and licence.
- Missing metadata stays explicitly unknown. Never guess it.
- Ordinary metadata uses simple fields. Disputed readings and interpretations
  become separate sourced claims (Phase 2).
- Phase 2 match states: corroborated, single-source, disputed, unknown.
- The owner's own transcriptions are marked as unreviewed.
- The code will be public. Code and data licences are tracked separately.
- No statistical conclusions from small, hand-picked samples.

## Status
Scaffold only. No application logic, dependencies or database yet.

## Current milestone: first end-to-end slice
Fetch a few Met records, validate and normalize them, store them, and serve
`GET /api/v1/artifacts?q=unicorn`.

Seed Met IDs: 324062, 324063, 324064, 324065.
Done when `q=unicorn` returns exactly 324062 and 324064, and running
ingestion twice creates no duplicates.

Next: design the data model and API contract.

## Conventions
- Keep museum-specific formats out of the internal model and API.
- Tests use saved API responses and never call live museum APIs.
- Ingest by explicit ID list. Met search is incomplete for this material.
- Use "artifact" in code and URLs, and "artefact" in prose.

## Collaboration
- The owner writes the important logic. Claude mentors and reviews.
- Ask before editing implementation files, installing dependencies,
  committing or pushing.
- Ask the owner to propose a design before showing a preferred solution.
- When the owner is stuck, start with hints. Give full solutions only on request.
- Explain trade-offs and challenge assumptions.
- Label confirmed decisions, assumptions, recommendations and open questions.
- Work in small tasks that fit 3-7 hours a week.
- Do not add Redis, Kafka, vector databases, microservices or similar
  infrastructure without a demonstrated need.

## Unresolved
- Initial storage: SQLite or something simpler.
- Whether to keep raw source responses alongside normalized records.
- Controlled values for material, type, period and civilization.
- Which fields keyword search covers, and how it matches.
- Python version, linting, CI, branching and deployment.
- Code licence.
- Reuse rights for the RMRL and ICIT corpora and the excavation reports.

Update this file when a significant decision changes.
