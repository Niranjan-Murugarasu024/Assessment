import sqlite3

from config import DB_PATH


def init_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS asset_owners "
        "(owner_id TEXT PRIMARY KEY, owner_name TEXT NOT NULL, "
        "department TEXT NOT NULL)"
    )
    cur.executemany(
        "INSERT OR IGNORE INTO asset_owners VALUES (?, ?, ?)",
        [
            ("own-1", "Alice Sharma", "Security"),
            ("own-2", "Bob Verma", "Data Platform"),
            ("own-3", "Charlie Rao", "AI Engineering"),
        ],
    )

    table_info = cur.execute("PRAGMA table_info(cloud_assets)").fetchall()
    asset_id_primary_key = any(
        column[1] == "asset_id" and column[5] == 1
        for column in table_info
    )

    if table_info and not asset_id_primary_key:
        cur.execute("ALTER TABLE cloud_assets RENAME TO cloud_assets_legacy")
        cur.execute("""
            CREATE TABLE cloud_assets (
                asset_id TEXT PRIMARY KEY,
                name TEXT,
                tenant_id TEXT,
                owner_id TEXT,
                provider TEXT,
                risk_score INTEGER,
                region TEXT,
                raw_metadata TEXT
            )
        """)
        cur.execute("""
            INSERT OR REPLACE INTO cloud_assets (
                asset_id, name, tenant_id, owner_id, provider,
                risk_score, region, raw_metadata
            )
            SELECT
                asset_id, name, tenant_id, owner_id, provider,
                risk_score, region, raw_metadata
            FROM cloud_assets_legacy AS legacy
            WHERE asset_id IS NOT NULL
              AND rowid = (
                  SELECT MAX(latest.rowid)
                  FROM cloud_assets_legacy AS latest
                  WHERE latest.asset_id = legacy.asset_id
              )
        """)
        cur.execute("DROP TABLE cloud_assets_legacy")
    else:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS cloud_assets (
                asset_id TEXT PRIMARY KEY,
                name TEXT,
                tenant_id TEXT,
                owner_id TEXT,
                provider TEXT,
                risk_score INTEGER,
                region TEXT,
                raw_metadata TEXT
            )
        """)

    conn.commit()
    return conn


def save_assets(conn: sqlite3.Connection, records: list[dict]) -> None:
    upsert_sql = """
        INSERT INTO cloud_assets (
            asset_id, name, tenant_id, owner_id, provider,
            risk_score, region, raw_metadata
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(asset_id) DO UPDATE SET
            name = excluded.name,
            tenant_id = excluded.tenant_id,
            owner_id = excluded.owner_id,
            provider = excluded.provider,
            risk_score = excluded.risk_score,
            region = excluded.region,
            raw_metadata = excluded.raw_metadata
    """

    conn.executemany(
        upsert_sql,
        [
            (
                record["asset_id"],
                record["name"],
                record["tenant_id"],
                record["owner_id"],
                record["provider"],
                record["risk_score"],
                record["region"],
                record["raw_metadata"],
            )
            for record in records
        ],
    )
    conn.commit()


def get_tenant_risk_summary(conn: sqlite3.Connection) -> list[tuple]:
    cur = conn.cursor()
    cur.execute("""
        SELECT
            a.tenant_id,
            o.department,
            COUNT(a.asset_id),
            ROUND(AVG(a.risk_score), 2)
        FROM cloud_assets a
        JOIN asset_owners o ON a.owner_id = o.owner_id
        GROUP BY a.tenant_id, o.department
        ORDER BY a.tenant_id, o.department
    """)
    return cur.fetchall()
