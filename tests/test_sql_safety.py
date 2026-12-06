import pytest

from sql_safety import validate_read_only_query


@pytest.mark.parametrize("query", [
    "SELECT * FROM runs",
    "WITH recent AS (SELECT id FROM runs) SELECT * FROM recent",
    "SELECT 'UPDATE users SET role = 1' AS harmless_text",
    "SELECT * FROM runs WHERE note = 'semi;colon';",
    "SELECT * FROM runs -- DELETE FROM users\n",
])
def test_accepts_read_only_select_queries(query):
    assert validate_read_only_query(query)


@pytest.mark.parametrize("query", [
    "",
    "UPDATE users SET active = false",
    "DELETE FROM users",
    "WITH changed AS (DELETE FROM users RETURNING *) SELECT * FROM changed",
    "SELECT * INTO backup FROM users",
    "SELECT * FROM users; DROP TABLE users",
    "SELECT * FROM users FOR UPDATE",
    "SELECT pg_sleep(10)",
    "SELECT * FROM users /* comment */; SELECT 2",
    "DROP TABLE users",
])
def test_rejects_mutating_or_unsafe_queries(query):
    with pytest.raises(ValueError):
        validate_read_only_query(query)


def test_rejects_unterminated_comment():
    with pytest.raises(ValueError, match="Unterminated"):
        validate_read_only_query("SELECT 1 /* not closed")


def test_rejects_unterminated_string():
    with pytest.raises(ValueError, match="Unterminated"):
        validate_read_only_query("SELECT 'not closed")
