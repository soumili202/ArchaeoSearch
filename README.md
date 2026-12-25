# ArchaeoSearch

A platform for searching, filtering and comparing archaeological artefacts from
museum collections. It starts with Indus Valley seals from the Metropolitan
Museum of Art.

**Status: early development.** You can load the Met's catalogue into a local
PostgreSQL database, keep it up to date, and search it on a website or through an HTTP API.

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

**7. Load the Met's catalogue**

```bash
uv run --env-file .env python -m app.ingestion met --catalogue
```

This downloads the file that the Met [publishes every
week](https://github.com/metmuseum/openaccess), about 340 MB, and saves about
500,000 records. It is safe to run again. For a quick try with four Indus seals
instead:

```bash
uv run --env-file .env python -m app.ingestion met 324062 324063 324064 324065
```

**8. Start the website and its API**

```bash
uv run --env-file .env uvicorn app.main:app
```

Then open <http://127.0.0.1:8000>. To try the API itself in the browser, open
<http://127.0.0.1:8000/docs>. Stop it with Ctrl+C.

## Use it from Postman

Start the API, then in Postman choose **Import** and enter
`http://127.0.0.1:8000/openapi.json`. Postman creates a request for every endpoint.
The description is generated from the code, so import it again after the API
changes.

## Keep it up to date

This fetches everything that changed since the last time:

```bash
uv run --env-file .env python -m app.ingestion met --changed
```

On a Mac, this makes it automatic, about every 5 days:

```bash
scripts/schedule-updates.sh install
```

Use `status` instead of `install` to see the latest log, and `uninstall` to stop.
The database must be running when an update starts.

With an online database, GitHub can do it instead. Add the database address as a
repository secret named `DATABASE_URL`, then run the **Update museum records**
workflow once with the catalogue option. After that it runs by itself.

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
| Fetch a whole department from the API, which adds image links (3 is Ancient West Asian Art) | `uv run --env-file .env python -m app.ingestion met --department 3` |
| Show the current migration | `uv run --env-file .env alembic current` |

To start again with an empty database, run the command below and then repeat steps
4 and 5. **It permanently deletes all data in the local database.**

```bash
docker compose down -v
```

Loading a department takes a while, because the Met allows only about 80 requests
per minute. You can stop with Ctrl+C and continue later with the same command.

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
| `app/main.py`, `app/routers/` | The search API and page addresses |
| `app/web/` | The website: plain HTML, CSS and JavaScript, with no build step |
| `app/storage/` | Database tables, and all reading and writing |
| `.github/workflows/` | Tests on every push, and the online update schedule |
| `migrations/` | Database changes, in order |
| `tests/` | Unit and integration tests, with saved museum responses |
| `docs/` | The [v1 design](docs/v1-design.md) and the reasons behind it |

## Data and licences

Object data from the Met is released under
[CC0](https://metmuseum.github.io/). Rights for images vary by object and are
recorded separately. A licence for the code in this repository has not been chosen
yet.

The database password in this repository is for local use only.
