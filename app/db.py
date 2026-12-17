"""PostgreSQL settings, a minimal migration runner, and the development seed command.

Usage: .venv/bin/python -m app.db migrate|seed|status
"""

import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / "db" / "migrations"
SEED = ROOT / "db" / "seed_dev.sql"
LOCAL_SOCKET = ROOT / ".pgdata"


def default_url(role: str) -> str:
    return f"postgresql://{role}@/saas_chatbot?host={LOCAL_SOCKET}&port=5433"


def app_database_url() -> str:
    """Read-only role used by the chat server."""
    return os.getenv("DATABASE_URL", "").strip() or default_url("saas_app_reader")


def admin_database_url() -> str:
    """Owner role used only by migrate/seed commands, never by the chat server."""
    return os.getenv("DATABASE_ADMIN_URL", "").strip() or default_url("saas_owner")


def migrate(url: str) -> list[str]:
    applied = []
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                           "(version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        done = {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.stem in done:
                continue
            with connection.transaction():
                connection.execute(path.read_text())
                connection.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.stem,))
            applied.append(path.stem)
    return applied


def seed(url: str) -> dict[str, int]:
    tables = ("customers", "products", "orders", "order_items", "shipments", "returns")
    with psycopg.connect(url) as connection:
        connection.execute(SEED.read_text())
        # Table names come from the fixed tuple above, never from input.
        return {table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in tables}


def main(argv: list[str]) -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
    command = argv[1] if len(argv) > 1 else ""
    if command == "migrate":
        applied = migrate(admin_database_url())
        print("Applied:", ", ".join(applied) if applied else "nothing (up to date)")
    elif command == "seed":
        print("Rows:", seed(admin_database_url()))
    elif command == "status":
        with psycopg.connect(admin_database_url()) as connection:
            print("Migrations:", [row[0] for row in connection.execute("SELECT version FROM schema_migrations ORDER BY 1")])
    else:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
