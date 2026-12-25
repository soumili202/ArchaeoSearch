# ArchaeoSearch

A platform for searching, filtering and comparing archaeological artefacts from
museum collections. It starts with Indus Valley seals from the Metropolitan
Museum of Art.

**Status: early development.** You can download records from the Met, validate them
and save them to a local PostgreSQL database. The search API is not built yet.

## What you need

- [Git](https://git-scm.com/)
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs
  the right Python version (3.14) and all packages for you
- A container runtime with Docker Compose, such as
  [OrbStack](https://orbstack.dev/) or
  [Docker Desktop](https://www.docker.com/products/docker-desktop/)

You do not need to install PostgreSQL. It runs in a container.

## Setup

Run these from a terminal, with your container runtime already started.

**1. Get the code**

```bash
git clone https://github.com/soumili202/ArchaeoSearch.git
cd ArchaeoSearch
```

**2. Install Python and the packages**

```bash
uv sync
```

**3. Create your settings file**

```bash
cp .env.example .env
```

It holds the address of the local database and works without changes. Git ignores
`.env`, so your settings are never committed.

**4. Start PostgreSQL**

```bash
docker compose up -d --wait
```

The first run downloads PostgreSQL 18. The command returns when the database is
ready.

**5. Create the tables**

```bash
uv run --env-file .env alembic upgrade head
```

This runs every migration that your database does not have yet. It is safe to run
again.

**6. Check that it worked**

```bash
docker compose exec db psql -U archaeosearch -d archaeosearch -c '\dt'
```

You should see three tables: `artifacts`, `pending_artifacts` and
`alembic_version`, which records the migrations that have run. The first two are
empty until you load some records.

**7. Load some seals**

```bash
uv run --env-file .env python -m app.ingestion met 324062 324063 324064 324065
```

This downloads four Indus seals from the Met and saves them. The numbers are Met
object IDs, which you can find at the end of an object's page address. Running the
command again is safe and creates no duplicates.

## Tests

```bash
uv run pytest
```

The database must be running. Tests use a separate database,
`archaeosearch_test`, which they erase and rebuild on every run. Your own data is
not touched.

To run only the tests that need no database:

```bash
uv run pytest tests/unit
```

## Everyday commands

| Task | Command |
|---|---|
| Start the database | `docker compose up -d --wait` |
| Stop it and keep the data | `docker compose down` |
| Open a SQL prompt | `docker compose exec db psql -U archaeosearch -d archaeosearch` |
| Apply new migrations after pulling | `uv run --env-file .env alembic upgrade head` |
| Show the current migration | `uv run --env-file .env alembic current` |

To start again with an empty database, run the command below and then repeat steps
4 and 5. **It permanently deletes all data in the local database.**

```bash
docker compose down -v
```

## Changing the tables

Never change tables by hand. Edit `app/storage/tables.py`, then generate a
migration:

```bash
uv run --env-file .env alembic revision --autogenerate -m "describe the change"
```

Read the new file in `migrations/versions/` before applying it, because Alembic
does not detect every kind of change. Then apply it and run the tests.

## Common problems

| Problem | Fix |
|---|---|
| `DATABASE_URL is not set` | Do step 3, and include `--env-file .env` in the command |
| `Connection refused`, or `PostgreSQL is not reachable` | Do step 4 |
| `Cannot connect to the Docker daemon` | Start OrbStack or Docker Desktop |
| Port 5432 is already in use | Another PostgreSQL is running. Stop it, then repeat step 4 |

## Project layout

| Path | Contents |
|---|---|
| `app/domain/` | What an artifact is, independent of any museum |
| `app/ingestion/` | Downloading, cleaning, validation and the code for each museum |
| `app/storage/` | Database tables, and the rules for writing to them |
| `migrations/` | Database changes, in order |
| `tests/` | Unit and integration tests, with saved museum responses |
| `docs/` | The [v1 design](docs/v1-design.md) and the reasons behind it |

## Data and licences

Object data from the Met is released under
[CC0](https://metmuseum.github.io/). Rights for images vary by object and are
recorded separately. A licence for the code in this repository has not been chosen
yet.

The database password in this repository is for local use only.
