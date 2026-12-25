# ArchaeoSearch

## Vision
An archaeological discovery and research platform for searching, filtering and
comparing artefacts across sources. It should grow into a computational
archaeology research workbench.

It is also the owner's engineering laboratory for backend, distributed systems,
data engineering and GenAI. When the goals conflict, product needs win. The
first user is the owner, a student and researcher.

## Phases
1. Discovery: ingest, normalize, search and filter real museum records.
2. Inscriptions: transcriptions, sign lists, sequence search, alternative
   readings, field-level evidence.
3. Computational archaeology: comparison, statistics, motif associations.
4. AI-assisted research: semantic and multimodal search, grounded assistance.

## Confirmed decisions
### Product and data
- Initial focus is Indus seals. The model must not be limited to one
  civilization or artefact type.
- Sources: the Met first, Cleveland second.
- Every record keeps its source, source identifier, original link and licence.
- Missing information stays unknown. Never fabricate it.
- Records from different museums stay separate, even when similar.
- Disputed readings and interpretations become sourced claims (Phase 2).
- Phase 2 match states: corroborated, single-source, disputed, unknown.
- The owner's own transcriptions are marked as unreviewed.
- AI-generated content must be distinguishable from source facts.
- The code will be public. Code and data licences are tracked separately.
- No statistical conclusions from small, hand-picked samples.

### Architecture
- Python, FastAPI, and PostgreSQL running locally in Docker.
- Python 3.14, with `uv` managing Python and dependencies. Pydantic for
  contracts, SQLAlchemy with Alembic for the database, pytest for tests.
- One modular codebase. Ingestion and search run as separate processes and
  share PostgreSQL.
- Pipeline: fetch, source mapping, normalization, search text, validation,
  storage. Only fetch and mapping are source-specific.
- The first load reads the Met's weekly catalogue file. Updates about every five
  days ask the API for changed records only. The Mac's scheduler runs them, and
  a separate GitHub workflow can once there is an online database.

### Pipeline contracts
- The client returns a raw envelope: source, source_object_id,
  source_updated_at (optional), fetched_at and raw_payload.
- The mapper returns the common normalized artifact, using shared normalization.
- The search-text generator adds `search_text`.
- The validator returns the artifact, status, missing fields and failure reasons.
- All contracts are serializable. They hold no connections or open resources.
- Meaningful search text needs at least one of: title, description, artifact
  type or motif. Other metadata enriches it but is not enough alone.
- `source_updated_at` tracks source changes. `processing_version` tracks ours.
  Reprocess when either is newer, and never accept an older source version.
- Pending keeps one current row per source object, resolved on promotion.
- Fetch failures are logged and retried. They are not pending records.
- Records that may no longer be published are marked withdrawn, not deleted.

### Storage and validation
- `artifacts` holds validated records. `pending_artifacts` holds received
  records that failed validation, and can be reprocessed.
- (source, source_object_id) is unique in `artifacts`.
- Ready records need a valid source, object ID, URL, compatible metadata licence
  and meaningful search text. Title and description are individually optional.
- Search text is deterministic and uses all meaningful source metadata.
- Pending records never appear in search.

### Consistency
- Ingestion is idempotent.
- Fetch, normalize and validate outside database transactions.
- Replace a ready record atomically, and only with a valid version.
- If an update fails, keep serving the last valid version while permitted.
- Never overwrite a record with an older source version.
- Promotion from pending to ready is transactional.

## Detailed design
See [`docs/v1-design.md`](docs/v1-design.md) for contracts, schema, write rules,
API and the decision log. Items marked [Proposed] or [Open] there are not agreed
yet. If the two files disagree on a confirmed decision, this file wins.

## Module rules
- `domain` imports nothing from other app modules.
- `ingestion` and `routers` never import each other.
- Museum field names stay inside that museum's source folder.
- The website is static files that call the public API, with no build step.
- Routers handle HTTP only. SQL stays in `storage`.

## Status
PostgreSQL runs locally through `compose.yaml`. The contracts, normalization,
Met mapper, search text, validation, database tables, storage, Met client,
ingestion command, bulk and catalogue loading, updates, the search API and
a website in `app/web` exist.

## Current milestone: Met end-to-end slice
Seed Met IDs: 324062, 324063, 324064, 324065.

Done when:
- The seeds are fetched, normalized, validated and stored in PostgreSQL.
- A deliberately invalid fixture goes to pending with its reasons.
- Repeated ingestion creates no duplicates.
- `GET /api/v1/artifacts?q=unicorn` returns exactly 324062 and 324064, in tests
  that hold only the seeds.
- Search works while ingestion is running.

Tasks, in order:
1. PostgreSQL running locally. (Done)
2. Python environment and pipeline contracts. (Done)
3. Met mapper and normalization, from saved fixtures. (Done)
4. Search text and validation. (Done)
5. Database tables and first migration. (Done)
6. Idempotent storage and pending handling. (Done)
7. Met client and ingestion command, including a report of unrecognized
   materials. (Done)
8. Bulk loading of whole departments, with a jobs table, and the
   catalogue file. (In review)
9. Updates about every five days, for changed records only. (In review)
10. Search endpoint and end-to-end test. (In review)
11. Online database for the GitHub workflow. (Needs the owner's choice of host)
12. Website: home, search, artefact and about pages. (In review)

## Conventions
- Tests use saved API responses and never call live museum APIs.
- Find records through the Met's object list, by department. Its search is
  incomplete for this material.
- Stay near 1.2 Met requests per second. Its firewall refuses more than about 80
  per minute, whatever its documentation says.
- Use "artifact" in code and URLs, and "artefact" in prose.
- Store BCE years as negative integers.

## Collaboration
- Claude writes the code and tests, one reviewable task at a time. The owner
  reviews and accepts each one before the next begins.
- Ask before installing dependencies, committing or pushing.
- Ask design questions before showing a preferred solution.
- Explain the important choices in each change so the owner can judge them.
- Explain trade-offs and challenge assumptions.
- Label confirmed decisions, assumptions, recommendations and open questions.
- Work component by component, in tasks that fit 3-7 hours a week.
- Do not add Kafka, Redis, pgvector or similar until a real problem justifies
  it. State the problem first.

## Search roadmap
Keyword, then PostgreSQL full-text, fuzzy (pg_trgm), semantic (pgvector), and
finally hybrid and multimodal.

## Unresolved
- Fallback for sources without modification timestamps.
- Controlled values for material, type, period and civilization.
- Linting, CI, branching, deployment and code licence.
- Reuse rights for the RMRL and ICIT corpora and the excavation reports.

Update this file when a significant decision changes.
