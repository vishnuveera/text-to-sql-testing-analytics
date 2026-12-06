# Architecture and Security Boundaries

## Processing flow

```mermaid
flowchart TD
    A[User analytics question] --> B[Intent and domain validation]
    B --> C[Workspace selection]
    C --> D[Schema retrieval]
    D --> E[LLM SQL generation]
    E --> F{One SELECT statement?}
    F -- No --> X[Reject query]
    F -- Yes --> G[PostgreSQL read-only transaction]
    G --> H{Execution successful?}
    H -- No --> I[Bounded SQL correction]
    I --> E
    H -- Yes --> J[Result analysis]
    J --> K[User-facing response]
```

## Components

- `intentClassifcationAndFilter.py`, `intentRefinement.py`: identify supported testing domains and refine the request.
- `databaseQueryGenerator.py`: retrieve schema context and generate domain-specific SQL.
- `sql_safety.py`: validate single-statement SELECT SQL and construct parameterized workspace lookup statements.
- `databaseQueryExecutor.py`: connect to PostgreSQL, enforce read-only execution, bound query duration/result size, and run a limited repair loop.
- `processUserQuery.py`: analyze retrieved data for the final response.
- `orchestrator.py`: coordinate the interactive workflow.

## Security model

The SQL safety boundary is layered:

1. User-controlled workspace/user values are bound as SQL parameters rather than interpolated into query strings.
2. Generated statements must parse as exactly one SELECT statement. DML and DDL are rejected before connecting.
3. PostgreSQL is configured for a read-only transaction, which also protects against data-modifying statements hidden in a CTE or other syntactic edge case.
4. Statement and lock timeouts constrain long-running queries.
5. Returned records are capped at 5,000 rows.
6. The SQL correction loop is limited to three attempts. An explicitly rejected unsafe statement is not sent through the repair loop.

Use a database role with SELECT-only grants and only the minimum schema access needed. Application-level checks cannot compensate for an over-privileged database identity or unsafe database functions.

## Configuration and secrets

Configuration values are loaded from local `.cfg` files or the deployment environment. Only example templates belong in Git. Store actual API keys, database passwords, and managed-identity settings in an approved secret store. If a real credential was ever committed, rotate it; deleting it from a later commit does not remove it from Git history.

## Test and deployment boundaries

Offline tests validate query parsing and parameter construction. CI compilation and unit tests do not exercise Azure authentication, live embeddings, Chroma persistence, PostgreSQL permissions, or the complete interactive workflow. Those integrations require a separately configured test environment and should be validated before deployment.
