"""Small, dependency-light safety helpers for SQL execution."""

from __future__ import annotations

import sqlparse


class UnsafeQueryError(ValueError):
    """Raised when a query violates the read-only query contract."""


def validate_read_only_query(query: str) -> str:
    """Accept exactly one SELECT statement; the database transaction is read-only too."""
    if not isinstance(query, str) or not query.strip():
        raise UnsafeQueryError("A non-empty SQL query is required.")

    statements = [statement for statement in sqlparse.parse(query) if str(statement).strip()]
    if len(statements) != 1:
        raise UnsafeQueryError("Only one SQL statement may be executed at a time.")

    statement = statements[0]
    if statement.get_type().upper() != "SELECT":
        raise UnsafeQueryError("Only read-only SELECT queries are permitted.")

    return query.strip()


def build_workspace_lookup(user_id: str) -> tuple[str, tuple[str]]:
    """Build a parameterized workspace lookup."""
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("A non-empty user ID is required.")

    query = """
        SELECT a.appname
        FROM userconfigration uc
        JOIN applications a ON uc.appid = a.appid
        WHERE uc.userid = %s
    """
    return query, (user_id.strip(),)


def build_app_id_lookup(workspace_names: list[str]) -> tuple[str, tuple[list[str]]]:
    """Build a parameterized PostgreSQL array lookup for workspace names."""
    names = [name.strip() for name in workspace_names if isinstance(name, str) and name.strip()]
    if not names:
        raise ValueError("At least one workspace name is required.")

    query = "SELECT appid FROM applications WHERE appname = ANY(%s)"
    return query, (names,)
