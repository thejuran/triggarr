"""Stage a schema-v9 database that migration v10 refuses to upgrade.

Runs inside the image under test through ``python -c`` (the driver passes this
file's text as a single argument; it is never imported by the driver). It uses
the image's own migrations to build a genuine v9 database, then leaves the
shape of an interrupted upgrade behind: a stray ``lifetime_stats_v10`` table
while the live ``lifetime_stats`` table has an extra column. Migration v10's
own leftover-table guard refuses that state, rolls back and exits, so no
failure switch exists in the product.

WAL mode is set here so the app's own WAL pragma does not rewrite the file
header; the database then stays byte-identical to its pre-upgrade backup.

Repeat the demonstration per ``docs/ci-negative-demonstrations.md`` if
migration v10 or the migration runner changes.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

DB_PATH = Path("/config/triggarr.db")
TARGET_SCHEMA_VERSION = 9


def trim_migrations(migrations: dict, target: int = TARGET_SCHEMA_VERSION) -> None:
    """Drop every migration above ``target`` in place so a later migration cannot run while staging."""
    for version in [v for v in migrations if v > target]:
        del migrations[version]


async def main() -> None:
    import aiosqlite

    from triggarr import db

    trim_migrations(db.MIGRATIONS)
    conn = await aiosqlite.connect(DB_PATH)
    try:
        await conn.execute("PRAGMA journal_mode=WAL")
        await db.init_db(conn, DB_PATH)
        version = await db.get_schema_version(conn)
        if version != TARGET_SCHEMA_VERSION:
            raise SystemExit(f"staged schema version {version}, expected {TARGET_SCHEMA_VERSION}")
        await conn.execute(
            "INSERT INTO search_history (timestamp, app, queue_type, item_name, outcome, instance_id) "
            "VALUES ('2026-01-01T00:00:00Z', 'Radarr', 'missing', 'Sentinel', 'grabbed', 'ci-stub')"
        )
        await conn.execute("CREATE TABLE lifetime_stats_v10 (x INTEGER)")
        await conn.execute("ALTER TABLE lifetime_stats ADD COLUMN extra TEXT")
        await conn.commit()
    finally:
        await conn.close()
    Path("/config/triggarr.v0-backup").unlink(missing_ok=True)


if __name__ == "__main__":
    asyncio.run(main())
