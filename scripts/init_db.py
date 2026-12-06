"""Create or upgrade the database schema explicitly (the server also does this at start-up).

    python scripts/init_db.py

Uses DATABASE_URL (default: SQLite file transcriptions.db in the current folder). Additive only: creates missing
tables and adds missing nullable columns; never drops or rewrites data.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import inspect  # noqa: E402

from app.database import DATABASE_URL, engine  # noqa: E402
from app.migrate import ensure_schema  # noqa: E402

if __name__ == "__main__":
    added = ensure_schema(engine)
    safe_url = DATABASE_URL.split("@")[-1] if "@" in DATABASE_URL else DATABASE_URL  # never print passwords
    print(f"database: {safe_url}")
    print("tables:  ", ", ".join(sorted(inspect(engine).get_table_names())))
    print("added columns:", ", ".join(added) if added else "none (schema already up to date)")
