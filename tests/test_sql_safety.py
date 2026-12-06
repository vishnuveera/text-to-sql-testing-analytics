import pytest

from sql_safety import (
    UnsafeQueryError,
    build_app_id_lookup,
    build_workspace_lookup,
    validate_read_only_query,
)


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * FROM run",
        "WITH recent AS (SELECT runid FROM run) SELECT * FROM recent",
        "-- report query\nSELECT count(*) FROM run;",
    ],
)
def test_accepts_single_select_statement(query):
    assert validate_read_only_query(query).upper().startswith(query.strip().splitlines()[-1].lstrip("- ").upper()[:6]) or validate_read_only_query(query)


@pytest.mark.parametrize(
    "query",
    [
        "",
        "UPDATE run SET result = 'Pass'",
        "DELETE FROM run",
        "DROP TABLE run",
        "SELECT 1; DELETE FROM run",
        "SELECT 1; SELECT 2",
        "INSERT INTO run VALUES (1)",
    ],
)
def test_rejects_non_select_or_multiple_statements(query):
    with pytest.raises(UnsafeQueryError):
        validate_read_only_query(query)


def test_workspace_lookup_uses_bound_parameter():
    query, params = build_workspace_lookup("user' OR '1'='1")
    assert "uc.userid = %s" in query
    assert params == ("user' OR '1'='1",)
    assert "OR '1'='1'" not in query


def test_workspace_lookup_rejects_empty_user_id():
    with pytest.raises(ValueError):
        build_workspace_lookup("  ")


def test_app_id_lookup_uses_array_parameter():
    query, params = build_app_id_lookup(["Team A", "Team B"])
    assert "appname = ANY(%s)" in query
    assert params == (["Team A", "Team B"],)


def test_app_id_lookup_rejects_empty_names():
    with pytest.raises(ValueError):
        build_app_id_lookup([])
