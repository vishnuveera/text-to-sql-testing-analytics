"""Conservative validation for LLM-generated, read-only PostgreSQL queries."""

import re


_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|MERGE|UPSERT|CALL|DO|COPY|CREATE|ALTER|DROP|"
    r"TRUNCATE|GRANT|REVOKE|COMMENT|REFRESH|VACUUM|ANALYZE|ATTACH|DETACH|"
    r"PRAGMA|SET|RESET|DISCARD|LISTEN|NOTIFY|UNLISTEN|LOCK)\b",
    re.IGNORECASE,
)
_FORBIDDEN_FUNCTIONS = re.compile(
    r"\b(?:pg_sleep|pg_read_file|pg_read_binary_file|pg_ls_dir|"
    r"lo_import|lo_export|dblink|set_config)\s*\(",
    re.IGNORECASE,
)


def _remove_literals_and_comments(sql: str) -> str:
    """Mask quoted strings, identifiers, dollar-quoted blocks and SQL comments."""
    output = []
    i = 0
    length = len(sql)

    while i < length:
        char = sql[i]
        nxt = sql[i + 1] if i + 1 < length else ""

        if char == "-" and nxt == "-":
            i += 2
            while i < length and sql[i] not in "\r\n":
                i += 1
            output.append(" ")
            continue

        if char == "/" and nxt == "*":
            i += 2
            depth = 1
            while i < length and depth:
                pair = sql[i:i + 2]
                if pair == "/*":
                    depth += 1
                    i += 2
                elif pair == "*/":
                    depth -= 1
                    i += 2
                else:
                    i += 1
            if depth:
                raise ValueError("Unterminated SQL block comment.")
            output.append(" ")
            continue

        if char in ("'", '"'):
            quote = char
            i += 1
            while i < length:
                if sql[i] == quote:
                    if i + 1 < length and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                if sql[i] == "\\" and quote == "'" and i + 1 < length:
                    i += 2
                else:
                    i += 1
            else:
                raise ValueError("Unterminated SQL quoted value.")
            output.append(" ")
            continue

        if char == "$":
            match = re.match(r"\$[A-Za-z_][A-Za-z0-9_]*\$|\$\$", sql[i:])
            if match:
                delimiter = match.group(0)
                end = sql.find(delimiter, i + len(delimiter))
                if end < 0:
                    raise ValueError("Unterminated SQL dollar-quoted value.")
                i = end + len(delimiter)
                output.append(" ")
                continue

        output.append(char)
        i += 1

    return "".join(output)


def validate_read_only_query(sql: str) -> str:
    """Return normalized SQL or raise ValueError when it is not a safe read query.

    This is a defense-in-depth guard, not a substitute for a read-only database
    role, transaction-level read-only mode, network restrictions, and timeouts.
    """
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("SQL query must be a non-empty string.")

    masked = _remove_literals_and_comments(sql).strip()
    if not masked:
        raise ValueError("SQL query must contain a statement.")

    # Permit one optional trailing semicolon; reject multiple statements.
    masked = masked.rstrip()
    if masked.endswith(";"):
        masked = masked[:-1].rstrip()
    if ";" in masked:
        raise ValueError("Only one SQL statement is permitted.")

    if not re.match(r"^(SELECT|WITH)\b", masked, re.IGNORECASE):
        raise ValueError("Only SELECT or read-only WITH queries are permitted.")

    if _FORBIDDEN_KEYWORDS.search(masked):
        raise ValueError("Query contains a prohibited SQL operation.")

    if re.search(r"\bSELECT\b[\s\S]*?\bINTO\b", masked, re.IGNORECASE):
        raise ValueError("SELECT INTO is not permitted.")

    if re.search(r"\bFOR\s+(?:NO\s+KEY\s+)?UPDATE\b", masked, re.IGNORECASE):
        raise ValueError("Locking SELECT queries are not permitted.")

    if _FORBIDDEN_FUNCTIONS.search(masked):
        raise ValueError("Query contains a prohibited PostgreSQL function.")

    return sql.strip()
