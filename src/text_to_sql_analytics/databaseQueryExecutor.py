"""PostgreSQL query execution and bounded SQL self-healing."""

import argparse
import os

import psycopg2
import psycopg2.extras
from azure.identity import ManagedIdentityCredential

from databaseQueryGenerator import (
    generate_sql_from_messages,
    get_one_shot_example,
)
from sql_safety import (
    UnsafeQueryError,
    build_app_id_lookup,
    build_workspace_lookup,
    validate_read_only_query,
)
from utils import load_configurations, setup_logger

logger = setup_logger("databaseQueryExecutor", "query_executor.logs")
MAX_RESULT_ROWS = 5000
MAX_HEAL_ATTEMPTS = 3


def get_db_connection():
    """Create a PostgreSQL connection from environment-based configuration."""
    db_host = os.getenv("POSTGRES_HOST", "localhost")
    db_port = os.getenv("POSTGRES_PORT", "5432")
    db_name = os.getenv("POSTGRES_DBNAME")
    db_user = os.getenv("POSTGRES_USERNAME")
    deployment_env = os.getenv("DEPLOYMENT_ENV", "").strip().lower()

    missing = [
        name for name, value in (
            ("POSTGRES_DBNAME", db_name),
            ("POSTGRES_USERNAME", db_user),
            ("DEPLOYMENT_ENV", deployment_env),
        ) if not value
    ]
    if missing:
        raise ValueError("Missing required database configuration: " + ", ".join(missing))

    if deployment_env == "local":
        db_password = os.getenv("POSTGRES_PASSWORD")
        if not db_password:
            raise ValueError("POSTGRES_PASSWORD is required for local database connections.")
        return psycopg2.connect(
            host=db_host,
            port=db_port,
            dbname=db_name,
            user=db_user,
            password=db_password,
            connect_timeout=10,
        )

    scope = os.getenv("AZURE_POSTGRESQL_SCOPE")
    if not scope:
        raise ValueError("AZURE_POSTGRESQL_SCOPE is required for managed-identity connections.")

    credential = ManagedIdentityCredential(client_id=os.getenv("UAMI_CLIENT_ID"))
    token = credential.get_token(scope).token
    return psycopg2.connect(
        dbname=db_name,
        user=db_user,
        password=token,
        host=db_host,
        port=db_port,
        sslmode="require",
        connect_timeout=10,
    )


def fetch_user_workspaces(userid: str) -> list:
    """Fetch workspaces for a user without interpolating user input into SQL."""
    query, params = build_workspace_lookup(userid)
    try:
        rows = execute_query(query, params)
        return [row["appname"] for row in rows]
    except Exception:
        logger.exception("Failed to fetch workspaces for the requested user.")
        return []


def fetch_appids_for_workspaces(workspace_names: list) -> list:
    """Resolve workspace names to app IDs using a bound PostgreSQL array parameter."""
    if not workspace_names:
        return []
    query, params = build_app_id_lookup(workspace_names)
    try:
        rows = execute_query(query, params)
        return [str(row["appid"]) for row in rows]
    except Exception:
        logger.exception("Failed to resolve the selected workspaces.")
        return []


def execute_query(query: str, params=None) -> list[dict]:
    """Execute one SELECT in a read-only transaction and cap returned rows."""
    safe_query = validate_read_only_query(query)
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        # Enforce read-only at the PostgreSQL transaction level as a second layer.
        conn.set_session(readonly=True, autocommit=False)
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cursor.execute("SET LOCAL statement_timeout = '30s'")
        cursor.execute("SET LOCAL lock_timeout = '5s'")
        cursor.execute(safe_query, params)
        rows = cursor.fetchmany(MAX_RESULT_ROWS + 1)
        truncated = len(rows) > MAX_RESULT_ROWS
        rows = rows[:MAX_RESULT_ROWS]
        conn.commit()

        if truncated:
            logger.warning("Query result exceeded %s rows and was truncated.", MAX_RESULT_ROWS)
        logger.info("Read-only query completed; returned %s rows.", len(rows))
        return [dict(row) for row in rows]
    except Exception:
        if conn is not None:
            conn.rollback()
        logger.exception("Read-only database query failed.")
        raise
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


def execute_and_heal(
    domain: str,
    current_sql: str,
    messages: list,
    original_intent: str = "",
) -> dict:
    """Try a query up to three times, asking the LLM to repair failed SQL."""
    for attempt in range(1, MAX_HEAL_ATTEMPTS + 1):
        try:
            logger.info("[%s] Executing SQL (attempt %s/%s).", domain.upper(), attempt, MAX_HEAL_ATTEMPTS)
            data = execute_query(current_sql)
            return {
                "domain": domain,
                "status": "success",
                "sql": current_sql,
                "data": data,
                "attempts": attempt,
            }
        except UnsafeQueryError as exc:
            # A safety violation is not a database syntax error to be healed around.
            logger.warning("Blocked unsafe SQL for domain %s: %s", domain, exc)
            return {
                "domain": domain,
                "status": "failed",
                "sql": current_sql,
                "error": str(exc),
                "attempts": attempt,
            }
        except Exception as exc:
            error_msg = str(exc)[:2000]
            logger.warning("[%s] SQL execution failed on attempt %s.", domain.upper(), attempt)
            if attempt == MAX_HEAL_ATTEMPTS:
                return {
                    "domain": domain,
                    "status": "failed",
                    "sql": current_sql,
                    "error": error_msg,
                    "attempts": attempt,
                }

            try:
                example = get_one_shot_example(domain, original_intent) if original_intent else ""
                healing_prompt = (
                    "The read-only SQL query failed. Correct the query and return only one "
                    "executable SELECT statement. Do not change the requested intent.\n"
                    f"Database error: {error_msg}\n"
                )
                if example:
                    healing_prompt += f"Relevant example:\n{example}\n"
                messages.append({"role": "assistant", "content": current_sql})
                messages.append({"role": "user", "content": healing_prompt})
                current_sql = generate_sql_from_messages(domain, messages)
            except Exception as repair_error:
                return {
                    "domain": domain,
                    "status": "failed",
                    "sql": current_sql,
                    "error": f"SQL repair failed: {str(repair_error)[:1000]}",
                    "attempts": attempt,
                }

    return {
        "domain": domain,
        "status": "failed",
        "sql": current_sql,
        "error": "SQL execution stopped without a result.",
        "attempts": MAX_HEAL_ATTEMPTS,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the database query executor.")
    parser.add_argument("--tool-config", required=True, help="Path to tool configuration")
    parser.add_argument("--keys-config", required=True, help="Path to key configuration")
    args = parser.parse_args()
    load_configurations(args.tool_config, args.keys_config)
    print("Executor configuration loaded. Use the application workflow to execute queries.")
