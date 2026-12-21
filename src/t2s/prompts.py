from __future__ import annotations

from .shopdb import DEFINITIONS, SCHEMA

SYSTEM = ("You translate questions into a single SQLite query. Reply with the query only, inside one "
          "```sql code block, no explanation.")


def user_prompt(question: str, condition: str) -> str:
    parts = [f"Database schema (SQLite):\n{SCHEMA.strip()}"]
    if condition == "schema+definitions":
        parts.append(DEFINITIONS.strip())
    parts.append(f"Question: {question}")
    return "\n\n".join(parts)
