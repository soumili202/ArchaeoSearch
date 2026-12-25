# ArchaeoSearch v1 design

| | |
|---|---|
| Scope | Phase 1, first milestone: the Met end-to-end slice |
| State | Design agreed in outline. Implementation is in progress |
| Last updated | 2026-12-25 |
| Short version | [`CLAUDE.md`](../CLAUDE.md) holds the agreed decisions in brief |

## How to read this document

Every design statement has one of three levels of certainty:

- **Confirmed.** Agreed by the project owner. Unmarked statements are confirmed.
- **[Proposed].** A recommendation that fills in detail. It can change without
  reopening an agreed decision. Accept or replace it when its task begins.
- **[Open].** Not decided. Section 18 collects these.

If this document and `CLAUDE.md` disagree on a confirmed decision, `CLAUDE.md`
wins and this document needs fixing.

This document describes behaviour, contracts and rules. It leaves out finished
code on purpose, because the code itself is the best record of that.

## Contents

1. [Purpose and scope](#1-purpose-and-scope)
2. [Requirements](#2-requirements)
3. [What the source data looks like](#3-what-the-source-data-looks-like)
4. [Architecture](#4-architecture)
5. [Repository and module design](#5-repository-and-module-design)
6. [The ingestion pipeline](#6-the-ingestion-pipeline)
7. [Mapping and normalization](#7-mapping-and-normalization)
8. [Search text and validation](#8-search-text-and-validation)
9. [Database design](#9-database-design)
10. [Consistency and concurrency](#10-consistency-and-concurrency)
11. [Search API](#11-search-api)
12. [Failure handling](#12-failure-handling)
13. [Licensing, provenance and security](#13-licensing-provenance-and-security)
14. [Local environment and operation](#14-local-environment-and-operation)
15. [Testing strategy](#15-testing-strategy)
16. [Decision log](#16-decision-log)
17. [How the design can evolve](#17-how-the-design-can-evolve)
18. [Open questions and risks](#18-open-questions-and-risks)
19. [Implementation plan](#19-implementation-plan)

---

## 1. Purpose and scope

### 1.1 The problem

Archaeological information is spread across museum catalogues, excavation
reports and scholarly publications. Each one describes objects differently.
Finding related objects across them means browsing each source by hand and
translating between their vocabularies.

ArchaeoSearch brings these records into one searchable form while keeping a
clear path back to the original source.

### 1.2 Two purposes, one priority

ArchaeoSearch is both a research product and the owner's engineering laboratory
for backend development, distributed systems, data engineering and GenAI. When
the two conflict, **product needs win**. A technology is added when a real
problem justifies it, not because it is interesting.

### 1.3 First user

The first user is the owner, a student and researcher interested in the Indus
Valley civilization.

### 1.4 What v1 is

The smallest complete path through the system: fetch four real Indus seals from
the Metropolitan Museum of Art (the Met), turn them into a common format, store
the valid ones in PostgreSQL, and find them through an HTTP search endpoint.

It is small, but it crosses every important boundary: an external API, a
source-specific format, shared processing, a validation gate, a database shared
by two processes, and a public API.

### 1.5 What v1 is not

| Not in v1 | Why |
|---|---|
| Cleveland ingestion | Next, using the same shared pipeline |
| Filters by civilization, period, material or type | Phase 1, but after this milestone. Needs agreed vocabularies |
| Findspot or excavation-site search | The Met seeds have no findspot data |
| Inscriptions, signs and alternative readings | Phase 2. No suitably licensed data yet |
| Statistics and pattern analysis | Phase 3. A small hand-picked sample cannot support conclusions |
| Fuzzy, semantic or image search | Later steps in the search roadmap |
| AI enrichment | Later. Must stay distinguishable from source facts |
| Merging the same object across museums | A future entity-resolution problem |
| Scheduled ingestion | Manual first, then about every five days |
| Kafka, Redis, pgvector | No problem in v1 needs them |
| User accounts | v1 is a local, read-only search API |

---

## 2. Requirements

### 2.1 Functional

| ID | Requirement |
|---|---|
| F1 | Fetch Met records by object ID, by department or for the whole museum |
| F2 | Convert each record to a source-neutral artifact |
| F3 | Generate deterministic search text from meaningful metadata |
| F4 | Validate each artifact and give reasons for any failure |
| F5 | Store valid artifacts in `artifacts` and invalid ones in `pending_artifacts` |
| F6 | Search valid artifacts by keyword over HTTP |
| F7 | Return each result with its source, original link and licence information |

### 2.2 Quality

| ID | Requirement | Meaning in v1 |
|---|---|---|
| Q1 | Idempotent | Running the same ingestion again creates no duplicates |
| Q2 | Isolated | Search keeps working while ingestion runs |
| Q3 | Traceable | Every record leads back to its source |
| Q4 | Honest | Missing data stays unknown and uncertainty is not hidden |
| Q5 | Reprocessable | Our own logic can improve and be applied to unchanged source records |
| Q6 | Modular | A new museum changes only source-specific code |
| Q7 | Testable | Core logic runs without a network or database |

There are no performance targets yet. With four records, any number would be
invented. Targets should come from measured behaviour once there is real data.

### 2.3 Acceptance criteria

The milestone is complete when:

- **A1.** The four seed records are fetched, normalized, validated and stored in
  PostgreSQL.
- **A2.** A deliberately invalid fixture goes to pending with its reasons.
- **A3.** Repeated ingestion creates no duplicates.
- **A4.** `GET /api/v1/artifacts?q=unicorn` returns exactly 324062 and 324064.
- **A5.** Search works while ingestion is running.

Automated tests use saved API responses and never call live museum APIs.

---

## 3. What the source data looks like

This section records what real API responses contained in December 2026. Many
design rules exist because of these findings.

### 3.1 The Met seed records

| Field | 324062 | 324063 | 324064 | 324065 |
|---|---|---|---|---|
| `title` | Stamp seal and modern impression: unicorn and incense burner (?) | Stamp seal: buffalo with incense burner (?) | Stamp seal fragment: unicorn and incense-burner (?), inscription | Bar-shaped rectangular plaque seal |
| `objectName` | Stamp seal | Stamp seal | Stamp seal | Stamp seal |
| `culture` | Indus | Indus | Indus | Indus |
| `period` | Mature Harappan | Mature Harappan | Mature Harappan | Mature Harappan |
| `objectBeginDate` | -2600 | -2600 | -2600 | -3000 |
| `objectEndDate` | -1900 | -1900 | -1900 | -2000 |
| `medium` | Burnt steatite | Steatite, burnt, glazed | Steatite, burnt | Steatite, light brown |
| `tags` | Unicorns | Buffalos | Unicorns, Incense Burners | `null` |
| `isPublicDomain` | true | true | true | true |
| `metadataDate` | 2025-01-29 | 2024-10-12 | 2024-06-27 | 2024-06-27 |

Sources:
[324062](https://collectionapi.metmuseum.org/public/collection/v1/objects/324062),
[324063](https://collectionapi.metmuseum.org/public/collection/v1/objects/324063),
[324064](https://collectionapi.metmuseum.org/public/collection/v1/objects/324064),
[324065](https://collectionapi.metmuseum.org/public/collection/v1/objects/324065).

### 3.2 Findings and their consequences

| Finding | Consequence |
|---|---|
| Missing values appear as `""`, `null` and `[]` | Normalization turns all of them into one internal meaning: unknown |
| `classification` is empty on all four | Artefact type comes from `objectName` |
| None of the four has a description field | Description must be optional |
| Material is free text with varying word order | Store the original and derive searchable materials separately |
| All excavation and detailed location fields are empty | No findspot filter in v1 |
| `dimensions` can contain line breaks | Clean whitespace but keep the wording |
| Dimension labels are unreliable. On 324063 the second dimension, 0.97 cm, is labelled as width but looks like thickness | Store the original text only. Do not offer size filters |
| Titles express doubt, such as "incense burner (?)", but the tag on 324064 says "Incense Burners" | Tags can look more certain than the catalogue. Keep the title and raw payload |
| No field states the metadata licence | The source mapper supplies it from documented Met policy |
| `isPublicDomain` is set per object | Image rights are decided per object |

### 3.3 Met API behaviour

- An unknown object ID returns HTTP 404 with a message body.
- The old `/v1/search` endpoint was retired on 2026-10-01 and replaced by a
  paginated `/v1.1/search`. The object endpoint used here is still `/v1/objects/{id}`.
- Met search is not reliable for discovering this material. A search for
  "Harappan" returned four objects, only one of which was a seed. Ingestion
  therefore uses the complete object list, `/v1/objects`, which can be filtered by
  department and by change date.
- [The documentation](https://metmuseum.github.io/) asks clients to stay at or
  below 80 requests per second and requires no API key. In practice, on
  2026-12-25 its firewall answered 403 after about 80 requests in a minute.
- The Met releases its collection dataset under CC0. Its documentation notes that
  the dataset also describes works that are still under copyright.

### 3.4 Cleveland, for comparison

Cleveland is not in v1, but its records were checked so that the common model is
not shaped only by the Met.

| Concept | Met | Cleveland (1973.161) |
|---|---|---|
| Type | `objectName`: "Stamp seal" | `type`: "Seals" |
| Civilization | "Indus" | "Pakistan, Indus Valley civilization", in a list |
| Period | "Mature Harappan" | No equivalent found |
| Dates | -2600 to -1900 | -2010 to -1990 |
| Material | `medium` | `technique` |
| Description | None | Has a description |
| Motifs | `tags` | No equivalent found |
| Metadata licence | Site policy | `share_license_status`: "CC0" |
| Updated time | `metadataDate`, ends in `Z` | `updated_at`, has no timezone |

Two consequences for the common model:

- A period filter alone would miss Cleveland records, so numeric dates matter.
- Another Cleveland seal, 1964.104, lists its material as "possibly kaolin".
  Normalization must not turn this into a plain "kaolin".

---

## 4. Architecture

### 4.1 System context

```mermaid
flowchart LR
    owner([Researcher])
    met[Met Collection API]
    cma[Cleveland Open Access API]
    subgraph ArchaeoSearch
        ing[Ingestion process]
        db[(PostgreSQL)]
        api[Search API process]
    end
    met --> ing
    cma -. next .-> ing
    ing -->|writes| db
    db -->|reads| api
    owner -->|HTTP| api
    owner -->|runs manually| ing
```

### 4.2 Main idea

ArchaeoSearch is **one modular codebase that runs as two kinds of process**:

| | Ingestion | Search API |
|---|---|---|
| Lifetime | Starts, does its work, exits | Runs continuously |
| Started by | A command, later a scheduler | A web server |
| Talks to museums | Yes | Never |
| Database access | Writes both tables | Reads `artifacts` only |
| If it fails | Search still serves existing data | Ingestion can still run |

They share PostgreSQL and never call each other.

### 4.3 Why this shape

- **Not one process.** If ingestion ran inside the web application, a slow museum
  API or a crash during ingestion could affect search. Scaling the web server
  would also risk running several copies of ingestion.
- **Not microservices.** Two separately deployed services would add network
  contracts, versioning and deployment work with no benefit for one developer
  and four records.
- **Shared database.** Both processes need the same data, and PostgreSQL already
  provides safe concurrent access. The cost is that the table design becomes a
  contract between them, so schema changes must consider both.

### 4.4 The most important boundary

The boundary between **receiving** a record and **processing** it matters most:

```mermaid
flowchart LR
    subgraph src [Source-specific]
        F[Fetch] --> M[Map]
    end
    subgraph shared [Shared by every museum]
        N[Normalize] --> T[Search text] --> V[Validate] --> S[Store]
    end
    M --> N
    F -. "RawRecord could later travel through a queue here" .-> M
```

Fetching is slow, unreliable and limited by another organization. Processing is
fast, deterministic and entirely ours. The output of fetching is plain,
serializable data, so the two halves could later run in different processes
without changing the processing logic.

---

## 5. Repository and module design

### 5.1 Target structure

Only some of these files exist today. Each is created by the task that needs it.

```text
ArchaeoSearch/
├── app/
│   ├── main.py                 # Creates the FastAPI application
│   ├── config.py               # Reads settings such as the database URL
│   ├── schemas.py              # Public API response shapes
│   ├── routers/
│   │   └── artifacts.py        # HTTP parameters, status codes, responses
│   ├── domain/
│   │   └── artifact.py         # The source-neutral artifact
│   ├── ingestion/
│   │   ├── __main__.py         # Command line entry point
│   │   ├── contracts.py        # RawRecord and ValidationResult
│   │   ├── pipeline.py         # Runs the stages in order
│   │   ├── normalization.py    # Shared cleanup rules
│   │   ├── search_text.py      # Builds search text
│   │   ├── validation.py       # Decides ready or pending
│   │   └── sources/
│   │       └── met/
│   │           ├── client.py   # Network access only
│   │           └── mapper.py   # Met fields to artifact fields
│   └── storage/
│       ├── database.py         # Connections and transactions
│       ├── tables.py           # Table definitions
│       ├── ingestion_store.py  # Writes for ingestion
│       └── artifact_search.py  # Reads for search
├── docs/
│   └── v1-design.md
├── migrations/                 # Alembic migrations
├── tests/
│   ├── fixtures/met/           # Saved Met responses
│   ├── unit/
│   └── integration/
├── compose.yaml                # Local PostgreSQL
├── pyproject.toml
└── uv.lock
```

### 5.2 Responsibilities

| Module | Knows about | Must not know about |
|---|---|---|
| `domain` | What an artifact is | HTTP, SQL, museums |
| `ingestion/sources/met` | Met URLs and field names | The database, other museums |
| `ingestion` shared stages | Artifacts and processing rules | Museum field names, HTTP routes |
| `ingestion/pipeline` | The order of stages | How any stage works internally |
| `storage` | Tables, SQL, transactions | HTTP, museum formats |
| `routers` | Parameters and status codes | SQL, ingestion |
| `schemas` | The public JSON shape | Table layout |

### 5.3 Dependency rules

```mermaid
flowchart TD
    main --> routers
    routers --> schemas
    routers --> storage
    cli["ingestion/__main__"] --> pipeline["ingestion/pipeline"]
    pipeline --> sources["ingestion/sources"]
    pipeline --> storage
    pipeline --> domain
    sources --> domain
    storage --> domain
```

1. `domain` imports nothing from other app modules.
2. `ingestion` and `routers` never import each other.
3. Museum field names stay inside that museum's source folder.
4. Routers handle HTTP only. SQL stays in `storage`.
5. **[Proposed]** `storage` does not import `ingestion`. The pipeline unpacks a
   `ValidationResult` and passes storage an `Artifact` and plain values. Without
   this rule the two packages would import each other.

**A quick test of the boundaries:** adding Cleveland should mean adding
`sources/cleveland/` and registering it. If shared stages need to change to know
about Cleveland, a boundary has leaked.

### 5.4 Three shapes for one artifact

The same artefact has three representations, and keeping them separate is
deliberate:

| Shape | Location | Changes when |
|---|---|---|
| Domain artifact | `domain/artifact.py` | Our understanding of artefacts changes |
| Table row | `storage/tables.py` | Storage or query needs change |
| API response | `schemas.py` | We choose to change the public contract |

The cost is some repeated field names. The benefit is that adding an internal
column never accidentally changes the public API.

---

## 6. The ingestion pipeline

### 6.1 Flow for one record

```mermaid
sequenceDiagram
    participant C as Command
    participant K as Met client
    participant P as Processing stages
    participant D as PostgreSQL
    C->>K: object ID
    K-->>C: RawRecord, or a fetch failure
    Note over C: A fetch failure is logged. Continue with the next ID
    C->>P: RawRecord
    P->>P: map, normalize, build search text, validate
    P-->>C: ValidationResult
    Note over C,D: The transaction starts only now
    alt ready
        C->>D: write artifact and resolve its pending row
    else pending
        C->>D: write or update the pending row
    end
    D-->>C: outcome
```

Each record is processed independently **[Proposed]**: one bad record never
stops the others, and each record gets its own short transaction. The catalogue file
load is the exception: it commits ready records in batches (section 12.3).

### 6.2 Contract rules

- Every contract can be converted to JSON and back without losing information.
- Contracts hold data only: no connections, open files or HTTP responses.
- Times always include a timezone.
- **[Proposed]** Contracts are immutable. A stage returns a new value instead of
  changing its input, which makes stages easier to test and reason about.

### 6.3 Contract: `RawRecord`

Meaning: "This is exactly what the museum sent, and when."

Produced by the client and consumed by the mapper.

| Field | Type | Required | Notes |
|---|---|---|---|
| `source` | `met` or `cleveland` | Yes | A closed list |
| `source_object_id` | Text, not empty | Yes | Text because other sources may not use numbers |
| `source_updated_at` | Time with timezone | No | From Met `metadataDate` |
| `fetched_at` | Time with timezone | Yes | When we received it |
| `raw_payload` | JSON object | Yes | Unchanged from the source |

The payload is kept unchanged so that a record can be processed again later
without another request to the museum.

The client reads `source_updated_at` from the payload because it is part of the
envelope. Reading that one field is the only payload knowledge it needs.

### 6.4 Contract: `Artifact`

Meaning: "This is our source-neutral description of the object."

Produced by the mapper, extended by the search-text stage and stored if valid.

| Field | Type | Can be unknown | Meaning |
|---|---|---|---|
| `source` | Source | No | Where the record came from |
| `source_object_id` | Text | No | The source's identifier |
| `source_url` | Text | Yes, but then invalid | Page for the original record |
| `title` | Text | Yes | |
| `description` | Text | Yes | |
| `artifact_type` | Text | Yes | |
| `civilization` | Text | Yes | |
| `period` | Text | Yes | |
| `date_start`, `date_end` | Whole years | Yes | BCE years are negative |
| `material_raw` | Text | Yes | The source's own wording |
| `materials` | List of text | Can be empty | Derived, for searching and filtering |
| `motifs` | List of text | Can be empty | Source-provided subject terms |
| `dimensions_raw` | Text | Yes | The source's own wording |
| `image_url` | Text | Yes | |
| `metadata_license` | Text | Yes, but then invalid | Terms for the metadata |
| `image_rights` | Text | Yes | Terms for the image, separately |
| `search_text` | Text | Empty until its stage runs | See section 8 |

A field that makes a record invalid can still be empty here. That is intentional:
the artifact must be able to describe a bad record so validation can explain what
is wrong with it.

### 6.5 Contract: `ValidationResult`

Meaning: "This is our decision, and why."

| Field | Type | Notes |
|---|---|---|
| `status` | `ready` or `pending` | |
| `artifact` | Artifact | Can be absent if mapping itself failed |
| `missing_fields` | List of field names | For example `source_url` |
| `failure_reasons` | List of reasons | For example `no_meaningful_search_text` |

Failure reasons are stable codes instead of sentences. Codes can be
counted, filtered and tested, while wording is free to change.

`missing_fields` says which required fields are absent. `failure_reasons` says
why the record was refused, including problems that are not missing fields, such
as a licence we cannot use.

### 6.6 `processing_version`

`source_updated_at` changes when the **museum** changes its record.
`processing_version` changes when **we** change how records are processed.

Without the second one, a fix to our material rules would never reach records the
museum has not edited, because they would look unchanged.

It is a whole number defined in one place, `app/ingestion/pipeline.py`. Increase it
whenever a change to mapping, normalization, search text or validation could
alter the stored result. Forgetting to increase it is the main risk, so it
belongs in the review checklist for those modules.

---

## 7. Mapping and normalization

### 7.1 Two different jobs

- **Mapping** answers "which Met field holds this?" It is different for every
  museum.
- **Normalization** answers "how do we clean and standardize this kind of value?"
  It is shared by all museums.

The Met mapper chooses the fields and calls the shared normalization functions.

### 7.2 Met mapping

| Artifact field | Met field | Rule |
|---|---|---|
| `source` | None | Always `met` |
| `source_object_id` | `objectID` | Convert to text |
| `source_url` | `objectURL` | |
| `title` | `title` | |
| `description` | None | Unknown |
| `artifact_type` | `objectName` | `classification` is empty on every seed |
| `civilization` | `culture` | |
| `period` | `period` | |
| `date_start` | `objectBeginDate` | |
| `date_end` | `objectEndDate` | |
| `material_raw` | `medium` | |
| `materials` | `medium` | Derived by shared normalization |
| `motifs` | `tags[].term` | `null` becomes an empty list |
| `dimensions_raw` | `dimensions` | |
| `image_url` | `primaryImage` | Subject to image rights, section 13 |
| `metadata_license` | None | CC0, from documented Met policy |
| `image_rights` | `isPublicDomain` | Decided per object |

If the payload's `objectID` does not match the ID that was
requested, the record fails validation instead of being stored under either ID.

### 7.3 Normalization rules

| Kind | Rule |
|---|---|
| Missing values | `null`, empty text and whitespace-only text all become unknown |
| Missing lists | `null` and `[]` both become an empty list |
| Whitespace | Trim the ends and collapse line breaks and repeated spaces |
| Dates | Keep whole years. A start later than its end is a validation failure |
| List items | Drop blanks and duplicates, and keep source order |

Rules that protect meaning:

1. **Never fill a gap with a guess.** An empty culture stays unknown even if the
   title makes the answer look obvious.
2. **Never remove uncertainty.** "(?)" stays in the title.
3. **Keep the original beside anything derived.** `material_raw` always
   accompanies `materials`, and `raw_payload` always keeps everything.

### 7.4 Materials

"Steatite, burnt, glazed" mixes a material, a treatment and a finish. Splitting on
commas would wrongly produce a material called "burnt".

Use a small, explicit list of recognized materials and match whole
words against the original text:

| Original | Derived materials |
|---|---|
| Burnt steatite | steatite |
| Steatite, burnt, glazed | steatite |
| Steatite, light brown | steatite |
| possibly kaolin | None. The source is not certain |
| A material not in the list | None. The original text is still stored and searchable |

An empty result is safe because nothing is lost. A wrong result would mislead a
researcher. The list grows as real records require it.

**How the list grows.** Each ingestion run ends with a report of material texts
that contain words nobody has reviewed, such as "silver" in "Steatite with silver
inlay", with record counts. Reviewed words that are not materials, such as "burnt",
go in a second list so that they are not reported again. A person
decides which words join the list, then `processing_version` is increased so stored
records can be processed again. Words are never added automatically, because that
would turn "burnt" into a material. AI may suggest words later, but a person still
approves them.

### 7.5 Controlled values [Open]

"Stamp seal" (Met) and "Seals" (Cleveland) should eventually match the same type
filter, and "Indus" should match "Pakistan, Indus Valley civilization". This
needs agreed vocabularies.

It does not block v1, which has one source and no filters. **[Proposed]** v1 stores
the cleaned source value. Agree the vocabularies when Cleveland is added, because
two real sources will show what they need to cover.

---

## 8. Search text and validation

### 8.1 Search text

Search text is a single text value, built from an artifact's meaningful metadata,
that keyword search looks through. It is generated by fixed rules, so the same
artifact always produces the same text.

| Included | Left out | Why left out |
|---|---|---|
| Title | Museum department | Describes the museum, not the object |
| Description | Credit line | Describes how it was acquired |
| Artefact type | Repository name | The same for every record from a source |
| Motifs | Licence and rights | Not a property of the object |
| Civilization | URLs and identifiers | Not descriptive |
| Period | Dimensions | Not useful as keywords |
| Original and derived materials | | |

Fields are joined in a fixed order, separated by line breaks, with unknown values
and exact repeats skipped. Letter case is preserved here and ignored when searching.

Example for 324064:

```text
Stamp seal fragment: unicorn and incense-burner (?), inscription
Stamp seal
Unicorns
Incense Burners
Indus
Mature Harappan
Steatite, burnt
steatite
```

### 8.2 What counts as meaningful

Search text is meaningful only if at least one **object-level** field is present:
**title, description, artefact type or motif**.

Other metadata makes the text richer but is not enough alone. "Indus" describes
thousands of objects and says nothing about this one.

| Known metadata | Result | Reason |
|---|---|---|
| Title "Seal with Unicorn and Inscription" | Ready | Describes the object |
| Title "Stamp seal" | Ready | Broad, but still describes the object |
| Motif "Unicorns" | Ready | Describes the object |
| Civilization "Indus" | Pending | Context only |
| Civilization, period and material together | Pending | Still no object-level field |
| Department "Ancient West Asian Art" | Pending | Not object metadata at all |
| Only source and object ID | Pending | Nothing to search |

This table assumes every other validation rule passes.

### 8.3 Validation rules

A record is ready only if **all** of these are true:

| # | Rule | Reason code |
|---|---|---|
| 1 | The source is known | `invalid_source` |
| 2 | The source object ID is present and matches the request | `invalid_source_object_id` |
| 3 | The source URL is present and is a valid web address | `invalid_source_url` |
| 4 | The metadata licence allows our use | `incompatible_metadata_license` |
| 5 | The search text is meaningful | `no_meaningful_search_text` |
| 6 | Dates are in order when both are known | `invalid_date_range` |

If mapping cannot run because the payload has an unexpected structure, the reason
is `mapping_failed`.

Validation reports **every** problem it finds, not only the first, so a record can
be understood and fixed in one pass.

Rules 1 and 2 are also enforced by `RawRecord`. They are repeated here because
validation is the gate into the public table and should not depend on earlier
stages having behaved correctly.

Title and description are individually optional. Missing optional fields never
cause failure.

### 8.4 Expected result for the seeds

All four seeds should be ready. 324065 has no tags, but its title and type make it
meaningful. Because none of them fails, testing the pending path needs a
deliberately invalid fixture.

---

## 9. Database design

### 9.1 Overview

```mermaid
erDiagram
    artifacts {
        uuid id PK
        text source UK
        text source_object_id UK
        text search_text
        jsonb raw_payload
        timestamptz source_updated_at
        int processing_version
        timestamptz withdrawn_at
    }
    pending_artifacts {
        uuid id PK
        text source UK
        text source_object_id UK
        text status
        jsonb raw_payload
        text_array missing_fields
        text_array failure_reasons
        int processing_version
    }
```

There is no foreign key between the tables. They are related by
(`source`, `source_object_id`). A pending record may have no artifact yet, or it
may be a failed update to an artifact that is still being served.

### 9.2 Table: `artifacts`

Contains only records that passed validation.

The columns come from the agreed design,
with `processing_version`, `withdrawn_at`, `created_at` and `updated_at` added.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | No | Our public identifier. Never changes |
| `source` | text | No | |
| `source_object_id` | text | No | |
| `source_url` | text | No | |
| `title` | text | Yes | |
| `description` | text | Yes | |
| `artifact_type` | text | Yes | |
| `civilization` | text | Yes | |
| `period` | text | Yes | |
| `date_start` | integer | Yes | BCE is negative |
| `date_end` | integer | Yes | |
| `material_raw` | text | Yes | |
| `materials` | text[] | No | Default is empty |
| `motifs` | text[] | No | Default is empty |
| `dimensions_raw` | text | Yes | |
| `image_url` | text | Yes | |
| `metadata_license` | text | No | |
| `image_rights` | text | Yes | |
| `search_text` | text | No | Never blank |
| `raw_payload` | jsonb | No | |
| `source_updated_at` | timestamptz | Yes | |
| `processing_version` | integer | No | |
| `last_fetched_at` | timestamptz | No | |
| `withdrawn_at` | timestamptz | Yes | Empty means publicly visible |
| `created_at` | timestamptz | No | |
| `updated_at` | timestamptz | No | |

Constraints:

- Primary key on `id`.
- Unique on (`source`, `source_object_id`). **This is what makes ingestion
  idempotent**, even if two ingestion processes run at once.
- Checks that `search_text` is not blank and that `date_start` is not
  later than `date_end`. The application validates first, and the database is a
  second line of defence.

### 9.3 Table: `pending_artifacts`

Contains records we received but could not accept.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | No | |
| `source` | text | No | |
| `source_object_id` | text | No | Always known, because records are fetched by ID |
| `raw_payload` | jsonb | No | Allows reprocessing without fetching |
| `missing_fields` | text[] | No | |
| `failure_reasons` | text[] | No | |
| `status` | text | No | `pending` or `resolved` |
| `source_updated_at` | timestamptz | Yes | |
| `processing_version` | integer | No | The version that rejected it |
| `fetched_at` | timestamptz | No | |
| `last_attempted_at` | timestamptz | No | |

Unique on (`source`, `source_object_id`), so each source object has one current
pending row. Without this, one bad record would add a new row on every scheduled
run.

```mermaid
stateDiagram-v2
    [*] --> pending: fails validation
    pending --> pending: fails again, row is updated
    pending --> resolved: passes, in the same transaction as the artifact write
    resolved --> pending: a later version fails
```

**[Proposed]** Resolved rows are kept instead of deleted, because they are a cheap
record of what went wrong and when it was fixed.

### 9.4 Why two tables

The alternative is one table with a status column.

| | Two tables | One table with a status |
|---|---|---|
| Accidentally showing invalid data | Hard: search never reads the pending table | Easy: one forgotten filter is enough |
| Required columns | Strict for artifacts, loose for pending | Loose for everything |
| Failed update to a published record | Both versions can exist | Needs extra versioning |
| Moving to ready | Two writes in one transaction | One update |

The third row decides it. We must keep serving the last valid version while
holding a newer failed one, and two tables express that directly.

### 9.5 Identity

- **Internal `id`** is a UUID used in our API and links. Generate it
  with PostgreSQL 18's built-in `uuidv7()`, whose values sort roughly by creation
  time.
- **Source identity** is (`source`, `source_object_id`), used to recognize a record
  we already have.

An update keeps the existing `id`, so public links continue to work.

The same physical object held or described by two museums has two rows. v1 does not
try to detect this.

### 9.6 Why keep `raw_payload`

It lets us reprocess without calling the museum, add a field later from data we
already have, and check any normalized value against its original. The costs are
extra storage and the responsibility to respect the source's licence. JSONB does
not preserve key order or spacing, so it keeps the content of the response, not a
byte-for-byte copy.

### 9.7 Indexes

v1 has the primary keys and the two unique constraints, and **no search index**.
PostgreSQL can scan a handful of rows faster than an index would help. Adding one
now would teach nothing, because there would be no slow query to compare it with.

Add a search index after measuring a real query on a larger dataset with
`EXPLAIN ANALYZE`. See section 17.

### 9.8 Migrations

All schema changes go through Alembic migrations, including the first one. Tables
are never changed by hand, so any database can be rebuilt from the repository.

---

## 10. Consistency and concurrency

### 10.1 Transaction boundaries

Fetching, mapping, normalization and validation all happen **before** a transaction
opens. The transaction contains only the database writes.

A transaction that stayed open during a museum request would hold a connection, and
possibly locks, for as long as that museum took to answer.

### 10.2 Reading during writes

PostgreSQL uses multiversion concurrency control (MVCC). While ingestion updates a
row, searches continue to see the previous committed version. When the transaction
commits, new searches see the new version. A reader never sees half an update, and
ordinary reads do not wait for writes.

### 10.3 Deciding whether to write

When a valid record arrives, compare it with the stored one:

| Source version | Processing version | Action |
|---|---|---|
| No stored row | Any | Insert |
| Incoming is older | Any | Skip. It is stale |
| Same | Incoming is newer | Replace. Our logic improved |
| Same | Same | No content change. Update `last_fetched_at` |
| Same | Incoming is older | Skip. Old code must not undo newer work |
| Incoming is newer | Same or newer | Replace |
| Incoming is newer | Older | Replace. Current facts matter most, and the row can be reprocessed later |

### 10.4 The comparison must be atomic

This sequence is unsafe:

1. Process A reads the stored version and decides that it may write.
2. Process B writes a newer version.
3. Process A writes its older version over it.

The check and the write must therefore be **one database statement**. PostgreSQL's
`INSERT ... ON CONFLICT ... DO UPDATE` accepts a condition. It locks the existing
row and checks the condition against its latest version, so the stale write is
rejected. If no row is changed, storage reports the record as skipped.

Some decisions involve both tables, such as whether a newer version
has failed. A single statement cannot protect those, so each write first takes a
short PostgreSQL advisory lock for each source object it writes. A batch takes its
locks in a fixed order, so two batches cannot deadlock. Writers of the same
object take turns. Writers of other objects, and all searches, are unaffected.

### 10.5 Promotion from pending

When a record passes, writing the artifact and marking its pending row as resolved
happen in **one transaction**. Either both happen or neither does. Otherwise a
crash between them could leave a published record that still looks pending.

### 10.6 Failed updates

If a new version of a published record fails validation:

1. The new version goes to `pending_artifacts`.
2. The published row is not touched.
3. Search continues to return the last valid version.

The exception is a record we may no longer publish, described next.

A failed version older than the published one is ignored, since it
could never be promoted. If two processes race and such a pending row is still
written, it is harmless: search never reads it.

### 10.7 Withdrawal

If a record may no longer be published, for example because its metadata licence
changed, set `withdrawn_at` instead of deleting the row. Search excludes withdrawn
rows.

Keeping the row preserves its public `id`. If the record becomes
publishable again, a valid update clears `withdrawn_at` and existing links work
again. Reprocessing an older version does not clear it while a newer version is
still pending.

A museum returning 404 for a known object is **not** treated as withdrawal in v1.
It could be temporary, and the correct response is **[Open]**.

### 10.8 Missing source timestamps [Open]

All four Met seeds and the three Cleveland seals checked have an update time, so
this does not block v1.

The likely answer is to store a hash of the payload: the same hash means nothing
changed, and a different one means it did. A hash shows *that* something changed,
but not *which version is newer*, so `fetched_at` would have to break ties.

**[Proposed]** Until this is decided, v1 does not replace a stored row when only one
of the two versions has a timestamp. It logs the case instead.

---

## 11. Search API

### 11.1 Endpoint

```text
GET /api/v1/artifacts?q=unicorn
```

The `v1` in the path is the API version, so an incompatible change can be released
beside it later.

`GET /api/v1/artifacts/{id}` returns one artifact, with its description, dimensions
and source update time as well. Unknown and withdrawn artifacts both return 404.

`GET /api/v1/collection` returns the number of searchable artifacts, how many have an
image, and when a museum was last checked.

The website at `/` is static files in `app/web` that call these endpoints. It adds
museum text to the page only as text, and its Content-Security-Policy allows
scripts from the site itself only.

### 11.2 Parameters [Proposed]

| Name | Required | Rule |
|---|---|---|
| `q` | Yes | 1 to 200 characters after trimming |
| `limit` | No | Default 20, maximum 100 |
| `offset` | No | Default 0 |

Limits exist from the start because adding a maximum later would break clients that
depend on unlimited results.

### 11.3 Matching rules [Proposed]

- Ignore letter case.
- Split `q` on spaces. **Every** word must appear in the search text.
- A word can match part of a longer word, so "unicorn" matches "Unicorns".
- `%` and `_` are treated as ordinary characters, not wildcards.
- Withdrawn artifacts are excluded.
- Results are ordered by title and then `id`. This is not relevance ranking, but it
  is predictable, which pagination needs.

Known weaknesses, accepted for now: partial matching finds "seal" inside "sealed",
there is no relevance ranking, and spelling mistakes find nothing. Each one is a
reason for a later step in the search roadmap.

### 11.4 Why `unicorn` returns two records

| Record | "unicorn" appears in | Match |
|---|---|---|
| 324062 | Title and motif | Yes |
| 324063 | Nowhere. It shows a buffalo | No |
| 324064 | Title and motif | Yes |
| 324065 | Nowhere. Its catalogue record names no imagery | No |

A non-match means "the catalogue does not say so", not "there is no unicorn".

### 11.5 Response [Proposed]

The agreed content is identifiers, title, material, period, source, original link
and image information where appropriate.

```json
{
  "items": [
    {
      "id": "00000000-0000-0000-0000-000000000000",
      "title": "Stamp seal fragment: unicorn and incense-burner (?), inscription",
      "artifact_type": "Stamp seal",
      "civilization": "Indus",
      "period": "Mature Harappan",
      "date_start": -2600,
      "date_end": -1900,
      "material": "Steatite, burnt",
      "motifs": ["Unicorns", "Incense Burners"],
      "source": {
        "name": "met",
        "object_id": "324064",
        "url": "https://www.metmuseum.org/art/collection/search/324064",
        "metadata_license": "CC0"
      },
      "image": {
        "url": "https://images.metmuseum.org/CRDImages/an/original/ss49_40_3.jpg",
        "rights": "public_domain"
      }
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

The example is shortened to one result, and its `id` is a placeholder.

- `material` shows the source's wording, because it is the faithful value.
- Unknown values are returned as `null`, not left out, so clients can tell "unknown"
  from "this API has no such field".
- `image` is `null` when there is no image we may show.
- `search_text`, `raw_payload` and processing details are internal and never returned.

### 11.6 Status codes [Proposed]

| Situation | Status | Body |
|---|---|---|
| Matches found | 200 | Items |
| No matches | 200 | Empty `items`, `total` of 0 |
| `q` is missing, blank or too long | 422 | Validation details |
| `limit` or `offset` is out of range | 422 | Validation details |
| Database unavailable | 503 | A generic message with no internal details |

No matches is a successful search with an empty answer, not an error.

---

## 12. Failure handling

### 12.1 Three kinds of failure

| Kind | Example | What happens |
|---|---|---|
| **Fetch failure**: we did not receive a record | Timeout, 404, server error | Log it, retry if it may be temporary. Never pending |
| **Record failure**: we received it but cannot accept it | No meaningful text, unusable licence | Store in pending with reasons |
| **System failure**: our side is broken | Database unavailable, a bug | Stop with a clear error. Safe to run again |

Pending means "we have this record and it needs attention". Mixing in timeouts would
fill it with entries that contain no record.

### 12.2 Fetch behaviour [Proposed]

| Response | Retry | Reason |
|---|---|---|
| Timeout or connection error | Yes, a few times with increasing delays | Often temporary |
| 429 Too Many Requests | Yes, respecting the server's requested delay | We are going too fast |
| 5xx server error | Yes, a few times | Often temporary |
| 404 Not Found | No | Trying again will not help |
| Other 4xx | No | Our request is wrong |
| 200 with a body that is not a JSON object | No | Log as a fetch failure |

v1 bulk loads use several downloaders that share one rate, 1.2 requests per second
by default. A 403 or 429 pauses all of them for a minute and halves the rate.
Failed IDs are retried when the same command runs again. A load stops after 20
failures in a row.

Every request has a 20 second timeout. There are up to three retries, after 1, 2
and 4 seconds. If the server asks for a delay of up to 60 seconds we wait that
long, and beyond that the record is left for a later run.

### 12.3 First load and updates

- **First load:** the Met's weekly catalogue file. It holds the same facts as the
  API except image links. Rows are stored unchanged in `raw_payload`, and the mapper
  recognizes them by their "Object ID" column. File times have no fractions of a
  second, so an API version of the same change counts as newer and replaces it.
  Ready records are saved 200 per transaction, because one commit and several round
  trips per record dominated the load time. The version rules still apply to each
  record. If PostgreSQL cannot hold a value in a batch, its records are saved one at a
  time, so only the bad one fails.
- **Updates:** ask the API for objects changed since `source_updates.changed_through`,
  less one day of overlap. The changed IDs are queued in the same transaction that
  moves the date forward, so a crash cannot lose a change. A failing ID is tried in
  up to five updates.
- **Schedule:** a daily start that does nothing until five days have passed since the
  last complete update. A missed day is therefore made up for on the next one.

### 12.4 Partial runs

If ingestion stops halfway, completed records remain committed and the rest are not
written. Running the same command again is the recovery procedure. It is safe
because ingestion is idempotent.

---

## 13. Licensing, provenance and security

### 13.1 Three separate licences

| What | Terms |
|---|---|
| Our code | Will be public. The licence is **[Open]** |
| Source metadata | Set by each source. The Met's dataset is CC0 |
| Images | Can differ for every object |

Metadata and images are tracked separately because a museum can allow free use of
its catalogue text while an image of the same object remains restricted.

### 13.2 Image rule

`image_url` is stored only when the source marks the object's image as open. For the
Met, that means `isPublicDomain` is true. Otherwise the artifact is still
searchable, without an image.

v1 stores links and never copies image files.

### 13.3 Provenance

Every artifact keeps its source, source object ID, original URL, licence, source
update time, fetch time and complete raw payload. This is **record-level**
provenance and is enough while each record comes from one source.

If a later record combines sources, such as museum dimensions with an excavation
report's findspot, field-level provenance becomes necessary. That is planned for
Phase 2.

### 13.4 Facts and interpretations

v1 stores only what the museum states. It adds no interpretation. Future AI output
must be stored and shown separately from source facts.

Museum tags are themselves catalogue judgements. "Unicorn" is the conventional name
for a motif whose meaning is debated, not a settled identification.

### 13.5 Security

- PostgreSQL listens only on the local machine.
- The password in `compose.yaml` is for local development only. Any shared or
  deployed database needs a real secret kept outside the repository.
- `.env` is ignored by Git.
- User input reaches SQL only as bound parameters, never by joining text.
- Museum responses are untrusted input. They are validated and never executed.
- **[Proposed]** Before any deployment, the API should use a database account that can
  only read `artifacts`. This would enforce the search and ingestion boundary in the
  database itself.

---

## 14. Local environment and operation

### 14.1 Tools

| Tool | Use | Status |
|---|---|---|
| Python 3.14 | Language | In use |
| `uv` | Python version, dependencies, lockfile | In use |
| Pydantic | Contracts and validation of shapes | Installed |
| pytest | Tests | Installed |
| PostgreSQL 18 | Database, through `compose.yaml` | Running |
| FastAPI | Search API | Added in task 8 |
| SQLAlchemy and Alembic | Database access and migrations | Added in task 5 |
| httpx | Museum requests | Added in task 7 |

Dependencies are added by the task that first needs them.

The Compose file uses only standard features and does not depend on a particular
container runtime.

### 14.2 Configuration [Proposed]

| Setting | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection |

Settings come from environment variables. A missing required setting stops the
program at startup with a clear message. Locally, copy `.env.example` to `.env`,
which Git ignores, and pass it with `uv run --env-file .env`. Tests ignore
`DATABASE_URL` and use `archaeosearch_test`, which they rebuild on every run.

### 14.3 Commands

These exist today:

```bash
uv sync
```

```bash
docker compose up -d --wait
```

```bash
uv run pytest
```

```bash
uv run --env-file .env alembic upgrade head
```

This is the planned ingestion command **[Proposed]**:

```text
uv run python -m app.ingestion met 324062 324063 324064 324065
```

One command takes the source as an argument. Met and Cleveland still run as
separate, independent processes, without two copies of the startup code.

**[Proposed]** The command exits with a non-zero status if any record could not be
fetched or stored, so that a future scheduler can notice.

### 14.4 Logging [Proposed]

Log one line per record with its source, object ID and outcome, then a summary:

```text
met 324062 inserted
met 324063 unchanged
met 999999999 fetch_failed reason=not_found
summary inserted=1 updated=0 unchanged=1 skipped=0 pending=0 fetch_failed=1 store_failed=0
review material "Steatite, silver" records=2 words=silver
```

These counts are what later metrics would measure.

---

## 15. Testing strategy

### 15.1 Levels

| Level | Covers | Needs |
|---|---|---|
| Unit | Contracts, mapping, normalization, search text, validation | Nothing external |
| Integration | Constraints, upserts, transactions, search queries | A real PostgreSQL |
| End to end | Fixtures through the pipeline to an HTTP response | A real PostgreSQL |

Most tests should be unit tests, because most of the logic is pure functions.

**Database tests use real PostgreSQL, not SQLite.** The behaviour that matters here,
including conditional upserts, arrays, JSONB and MVCC, differs between databases.

**[Proposed]** Tests use a separate database from development so that they can clear
tables safely.

### 15.2 Fixtures

- Four saved Met responses, stored exactly as received.
- One deliberately invalid record, built in `tests/met_records.py`. It is a real
  response with a made-up ID and a blank title, object name and tags, leaving
  culture, period and material. This proves that
  context alone is not enough.

### 15.3 Acceptance criteria and their tests

| Criterion | Test |
|---|---|
| A1 Seeds are stored | Run the pipeline on four fixtures and expect four `artifacts` rows |
| A2 Invalid goes to pending | Run it on the invalid fixture. Expect one pending row with `no_meaningful_search_text` and no artifact |
| A3 No duplicates | Run it twice. Expect the same row count and the same `id` values |
| A4 `unicorn` search | Call the endpoint. Expect exactly 324062 and 324064 |
| A5 Search during ingestion | Open a transaction that updates a row, do not commit, then search. Expect an immediate answer with the old version |

A1 also needs one manual run against the live API, because fixtures cannot prove
that the client works with the real service.

### 15.4 Other behaviour worth testing

- `RawRecord` survives conversion to JSON and back.
- Times without a timezone are rejected.
- `""`, `null` and whitespace all normalize to unknown.
- The three wordings of the seeds' steatite produce the same material.
- "possibly kaolin" does not produce "kaolin".
- An older source version does not replace a newer one.
- A higher `processing_version` updates a record whose source is unchanged.
- A failed update leaves the published record in place.
- Promotion resolves the pending row, and an error during it changes neither table.
- Withdrawn artifacts do not appear in search.
- Searching for `%` does not return everything.

---

## 16. Decision log

| # | Decision | Alternatives | Why | Cost accepted |
|---|---|---|---|---|
| D1 | PostgreSQL from the start | SQLite, JSON file | Two processes share data, and conditional upserts, JSONB and later search features are all needed | Needs a container locally |
| D2 | Modular monolith with two processes | One process, microservices | Isolates search from ingestion without distributed-system overhead | The schema is a shared contract |
| D3 | Separate ready and pending tables | One table with a status | Invalid data cannot leak into search, and a failed update can sit beside its valid version | Promotion writes to two tables |
| D4 | Store the raw payload | Store only normalized fields | Reprocessing and verification without fetching again | More storage |
| D5 | Track source and processing versions separately | Source timestamp only | Our fixes must reach unchanged source records | The version must be increased by hand |
| D6 | Require an object-level field | Accept any non-empty text | "Indus" alone is not a useful search result | Some real objects wait in pending |
| D7 | Fetch failures are not pending | One table for every failure | Pending should contain only records needing attention | Fetch failures are visible only in logs |
| D8 | Withdraw instead of delete | Delete the row | Public links and identity survive | Search must exclude withdrawn rows |
| D9 | Find records through the Met's full object list. This replaces an explicit ID list | Met search, IDs found by hand | The list is complete and includes the seeds. A search for "Harappan" missed three of the four | Many more records than Indus seals |
| D14 | Keep the bulk to-do list in a PostgreSQL table | Kafka, memory only | It survives crashes and retries single IDs without another system to run. The museum's rate limit is the bottleneck, not our queue | One extra write per record |
| D10 | Keep museums' records separate | Merge similar records | Wrong merges damage data and are hard to undo | The same object can appear twice |
| D11 | Simple fields now, sourced claims later | Every fact is a claim | Keeps v1 queries simple | Field-level provenance comes later |
| D12 | No search index in v1 | Full-text or trigram index | There is no slow query to improve | Must be revisited as data grows |
| D13 | `uv` with a lockfile | `pip` and `requirements.txt` | One reproducible tool for Python and dependencies | One more tool to learn |

**On D1:** the first plan was SQLite. It changed when ingestion and search became
independent processes writing and reading the same data.

---

## 17. How the design can evolve

Each step starts with a problem that can be observed. If the problem has not
appeared, the step is not needed yet.

| Problem that appears | Likely response | What already prepares for it |
|---|---|---|
| A second museum's data is needed | Cleveland source folder | Shared stages know nothing about the Met |
| Users need to narrow results | Filters and agreed vocabularies | Structured columns and lists |
| Search is measurably slow, or needs ranking | PostgreSQL full-text search | All searchable text is in `search_text` |
| Misspelled queries find nothing | `pg_trgm` | Same column, new index |
| Useful results share no keywords with the query | Embeddings with `pgvector` | Same table, new column |
| Manual ingestion is forgotten or repetitive | A scheduler, about every five days | Ingestion is already a separate command |
| Refetching everything is wasteful | Incremental updates | Source timestamps are stored |
| Slow fetching holds up processing, or replay is needed | A queue such as Kafka between fetch and mapping | `RawRecord` is serializable |
| The same queries repeatedly load the database | Caching, after measuring | Search has one read path |
| Failures are hard to understand from logs | Metrics and tracing | Outcomes are already counted |
| Many pending records lack usable text | AI enrichment, clearly labelled | Raw payloads are kept in pending |
| Scholars disagree about a reading | Sourced claims, Phase 2 | Source facts are never overwritten by interpretation |

A database table can also act as a simple queue. It should be considered before
Kafka when that time comes, because it needs no new infrastructure.

### 17.1 Phase 2 decisions already made

These do not affect v1 code but are recorded so that v1 does not work against them:

- Alternative scholarly readings are kept, each with its source.
- Match states are corroborated, single-source, disputed and unknown.
- The owner's own transcriptions are marked as unreviewed and shown separately from
  published readings.

---

## 18. Open questions and risks

### 18.1 Open questions

| Question | Needed by |
|---|---|
| Synchronous or asynchronous database access. **[Proposed]** Synchronous for now because it is simpler, and change only if measurements justify it. Storage in task 6 is synchronous | Task 10 |
| Vocabularies for type, civilization, period and material | Cleveland |
| Fallback for sources without update times | A source that needs it |
| What to do when a known object starts returning 404 | Scheduled ingestion |
| Linting, CI and branching | Before regular pull requests |
| Code licence | Before inviting reuse of the code |
| Deployment | After the milestone |
| Reuse rights for the RMRL and ICIT corpora and the excavation reports | Phase 2 |

### 18.2 Risks

| Risk | Effect | Response |
|---|---|---|
| Suitably licensed inscription data never becomes available | Phase 2 is limited to the owner's own small set of readings | Phase 1 does not depend on it. Ask for permission early |
| Open museum collections contain few Indus seals | The catalogue stays small | The model is not limited to seals or to the Indus civilization |
| `processing_version` is not increased after a logic change | Old results remain without any error | Review checklist, and tests that compare full fixture output |
| A museum changes its API | Fetching or mapping fails | Failures are contained in one source folder. The Met has already retired an endpoint |
| Normalization hides uncertainty | Misleading research results | Keep original values and prefer unknown to a guess |
| The design grows faster than the code | Effort goes into documents | Build the milestone before extending this document |

---

## 19. Implementation plan

| # | Task | Done when | Status |
|---|---|---|---|
| 1 | PostgreSQL running locally | Data survives container replacement | Done |
| 2 | Python environment and contracts | `RawRecord` and `Artifact` pass their tests | Done |
| 3 | Met mapper and normalization | All four fixtures produce correct artifacts | Done |
| 4 | Search text and validation | Seeds are ready, and the invalid fixture is pending with its reason | Done |
| 5 | Tables and first migration | An empty database can be built from the repository | Done |
| 6 | Storage | The write rules in section 10 pass against PostgreSQL | Done |
| 7 | Met client and command | The four seeds load from the live API, and unrecognized materials are reported | Done |
| 8 | Bulk loading | The catalogue file loads, and a stopped API load continues without repeating finished records | In review |
| 9 | Updates | Only changed records are fetched, about every five days | In review |
| 10 | Search endpoint | All acceptance criteria pass | In review |
| 11 | Online database | The GitHub workflow updates it | |
| 12 | Website | Search and artefact pages work on desktop and phone | In review |

Tasks 3 and 4 need no network or database, so the core logic is built and tested
before any infrastructure is involved.

## Keeping this document useful

- Update it in the same commit as a change that contradicts it.
- When a proposal is accepted, remove its **[Proposed]** label.
- When an open question is answered, move the answer into its section and add a row
  to the decision log.
- When a decision is reversed, keep the old reasoning in the log and say what changed.
