from __future__ import annotations

from .shopdb import DEFINITIONS, SCHEMA, VIEWS

SYSTEM = ("You translate questions into a single SQLite query. Reply with the query only, inside one "
          "```sql code block, no explanation.")


def user_prompt(question: str, condition: str) -> str:
    parts = [f"Database schema (SQLite):\n{SCHEMA.strip()}"]
    if condition != "schema":
        parts.append(DEFINITIONS.strip())
    if condition == "schema+definitions+views":
        parts.append("Views that already apply these definitions. Use them when the question asks for official "
                     f"figures, and the raw tables otherwise:\n{VIEWS.strip()}")
    parts.append(f"Question: {question}")
    return "\n\n".join(parts)


def repair_prompt(question: str, condition: str, sql: str, error: str) -> str:
    """Second attempt: the same prompt plus the failed query and the database error.

    Only the error text is added. The model is never told whether a result was right.
    """
    return (f"{user_prompt(question, condition)}\n\nYour previous query did not run:\n```sql\n{sql}\n```\n"
            f"SQLite error: {error}\n\nReply with a corrected query only.")
