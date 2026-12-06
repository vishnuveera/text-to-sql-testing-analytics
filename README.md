# Text-to-SQL Testing Analytics Agent

An LLM-assisted analytics workflow that turns natural-language testing questions into SQL, executes the query against PostgreSQL, and prepares result summaries.

## Workflow

1. Validate the user's analytics intent and selected workspace/testing domains.
2. Retrieve relevant schema and relationship context from the project's Chroma-backed schema corpus.
3. Generate a domain-scoped SQL query with Azure OpenAI.
4. Validate that the output is exactly one SELECT statement.
5. Execute it in a PostgreSQL read-only transaction with statement/lock timeouts.
6. If execution fails, request a bounded SQL correction (up to three attempts).
7. Pass retrieved data to the downstream result-analysis workflow.

See [architecture](docs/architecture.md) for component responsibilities and security boundaries.

## Technology

- Python 3.11+
- LangChain and Azure OpenAI
- Chroma schema retrieval
- PostgreSQL / psycopg2
- Azure Managed Identity for configured cloud deployments

## Repository layout

- `src/text_to_sql_analytics/` — application and database modules
- `config/*.example.cfg` — safe configuration templates
- `docs/` — architecture and operational notes
- `examples/` — sample analytics questions
- `tests/` — offline regression tests

## Setup

Create an isolated virtual environment, then install dependencies:

```bash
python -m venv .venv
# Windows:
.venv\\Scripts\\activate
# macOS/Linux:
# source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Copy the example configuration files and fill in values through your approved secret-management process. Never commit real credentials:

```bash
cp config/keys.example.cfg config/keys.cfg
cp config/tool.example.cfg config/tool.cfg
```

On Windows PowerShell, use `Copy-Item` instead of `cp` if needed. Keep the populated files local; they are ignored by Git.

Run the interactive pipeline from the repository root:

```bash
python src/text_to_sql_analytics/orchestrator.py --tool-config config/tool.cfg --keys-config config/keys.cfg
```

The application requires a reachable PostgreSQL database, configured Azure OpenAI and embedding deployments, and the schema/sample corpus expected by the workflow. The example configuration files are templates, not working credentials.

## Run tests

The regression suite is designed to run without live Azure or PostgreSQL services:

```bash
python -m compileall -q src
python -m pytest -q
```

GitHub Actions runs these checks on Python 3.11.

## SQL safety controls

- Workspace lookups bind user-supplied values as parameters.
- Generated SQL must parse as one SELECT statement; multi-statement and DDL/DML input is rejected.
- PostgreSQL connections execute inside a read-only transaction.
- Statement and lock timeouts limit runaway queries.
- Results are capped at 5,000 rows.
- SQL repair is bounded to three attempts and does not retry an explicitly blocked unsafe query.

These are defense-in-depth controls, not a substitute for a least-privilege database role, network restrictions, and review of the target database's permissions.

## Verification boundaries

Automated tests cover offline query validation and parameter construction. CI does not authenticate to Azure, call a live LLM, connect to PostgreSQL, validate managed identity, or prove end-to-end answer accuracy. Any accuracy figure should be accompanied by a reproducible evaluation dataset, metric definition, and execution-based test report before being presented as independently verified.
