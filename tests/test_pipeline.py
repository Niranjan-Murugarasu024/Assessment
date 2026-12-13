import api_client
from pipeline import (
    clean_record,
    fetch_all_assets,
    get_tenant_risk_summary,
    init_db,
    save_assets,
)

def test_db_initializes_owners(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    assert conn.execute("SELECT COUNT(*) FROM asset_owners").fetchone()[0] == 3
    conn.close()


def test_cloud_assets_asset_id_is_primary_key(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    table_info = conn.execute("PRAGMA table_info(cloud_assets)").fetchall()
    asset_id_column = next(column for column in table_info if column[1] == "asset_id")
    assert asset_id_column[5] == 1
    conn.close()


def test_clean_record_removes_pii_and_embedded_secrets():
    cleaned = clean_record({
        "asset_id": "ast-101",
        "name": "prod-bucket",
        "tenant_id": "Tenant_A",
        "owner_id": "own-1",
        "provider": "AWS",
        "risk_score": "42",
        "metadata": {
            "region": "us-east-1",
            "api_key": "sk-live-998877665544",
            "contact_email": "alice.admin@acme.com",
            "raw_config": '{"model": "gpt-4", "secret_token": "tok_secret_xyz123"}',
        },
    })

    assert cleaned["tenant_id"] == "tenant_a"
    assert cleaned["risk_score"] == 42
    assert cleaned["region"] == "us-east-1"
    assert "998877665544" not in cleaned["raw_metadata"]
    assert "alice.admin@acme.com" not in cleaned["raw_metadata"]
    assert "tok_secret_xyz123" not in cleaned["raw_metadata"]
    assert "gpt-4" in cleaned["raw_metadata"]


def test_clean_record_handles_missing_metadata_and_invalid_risk():
    missing_metadata = clean_record({
        "asset_id": "ast-102",
        "name": "dev-vector-db",
        "tenant_id": "  TENANT_A ",
        "owner_id": "own-2",
        "provider": "GCP",
        "risk_score": None,
        "metadata": None,
    })
    invalid_risk = clean_record({
        "asset_id": "ast-103",
        "name": "unknown-risk",
        "tenant_id": "Tenant_B",
        "owner_id": "own-3",
        "provider": "Azure",
        "risk_score": "not-a-number",
        "metadata": {},
    })

    assert missing_metadata["tenant_id"] == "tenant_a"
    assert missing_metadata["risk_score"] == 0
    assert missing_metadata["region"] is None
    assert missing_metadata["raw_metadata"] == "{}"
    assert invalid_risk["tenant_id"] == "tenant_b"
    assert invalid_risk["risk_score"] == 0


def test_save_assets_is_idempotent_and_updates_existing_asset(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    records = [
        clean_record({
            "asset_id": "ast-101",
            "name": "prod-bucket",
            "tenant_id": "Tenant_A",
            "owner_id": "own-1",
            "provider": "AWS",
            "risk_score": "85",
            "metadata": {"region": "us-east-1"},
        }),
        clean_record({
            "asset_id": "ast-102",
            "name": "dev-vector-db",
            "tenant_id": "tenant_a",
            "owner_id": "own-2",
            "provider": "GCP",
            "risk_score": "42",
            "metadata": None,
        }),
        clean_record({
            "asset_id": "ast-103",
            "name": "shadow-llm-endpoint",
            "tenant_id": "Tenant_B",
            "owner_id": "own-3",
            "provider": "Azure",
            "risk_score": None,
            "metadata": {"region": "eastus"},
        }),
        clean_record({
            "asset_id": "ast-104",
            "name": "analytics-warehouse",
            "tenant_id": "tenant_b",
            "owner_id": "own-2",
            "provider": "GCP",
            "risk_score": "60",
            "metadata": {"region": "asia-south1"},
        }),
        clean_record({
            "asset_id": "ast-101",
            "name": "prod-bucket",
            "tenant_id": "tenant_a",
            "owner_id": "own-1",
            "provider": "AWS",
            "risk_score": "92",
            "metadata": {"region": "us-east-1"},
        }),
    ]

    save_assets(conn, records)
    save_assets(conn, records)

    count = conn.execute("SELECT COUNT(*) FROM cloud_assets").fetchone()[0]
    updated_risk = conn.execute(
        "SELECT risk_score FROM cloud_assets WHERE asset_id = 'ast-101'"
    ).fetchone()[0]

    assert count == 4
    assert updated_risk == 92
    conn.close()


def test_tenant_risk_summary_uses_owner_join(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    records = [
        clean_record({
            "asset_id": "ast-101",
            "name": "prod-bucket",
            "tenant_id": "Tenant_A",
            "owner_id": "own-1",
            "provider": "AWS",
            "risk_score": "85",
            "metadata": {"region": "us-east-1"},
        }),
        clean_record({
            "asset_id": "ast-102",
            "name": "dev-vector-db",
            "tenant_id": "tenant_a",
            "owner_id": "own-1",
            "provider": "GCP",
            "risk_score": "42",
            "metadata": None,
        }),
        clean_record({
            "asset_id": "ast-104",
            "name": "analytics-warehouse",
            "tenant_id": "tenant_b",
            "owner_id": "own-2",
            "provider": "GCP",
            "risk_score": "60",
            "metadata": {"region": "asia-south1"},
        }),
    ]
    save_assets(conn, records)

    summary = get_tenant_risk_summary(conn)

    assert summary == [
        ("tenant_a", "Security", 2, 63.5),
        ("tenant_b", "Data Platform", 1, 60.0),
    ]
    conn.close()


def test_fetch_all_assets_follows_pages_and_retries(monkeypatch):
    class MockResponse:
        def __init__(self, status_code, payload=None, headers=None):
            self.status_code = status_code
            self._payload = payload
            self.headers = headers or {}

        def json(self):
            if not isinstance(self._payload, dict):
                raise ValueError("invalid JSON")
            return self._payload

    attempts = {"2": 0, "3": 0}
    payloads = {
        1: {
            "page": 1,
            "total_pages": 3,
            "next_page": 2,
            "data": [{"asset_id": "ast-101"}],
        },
        2: {
            "page": 2,
            "total_pages": 3,
            "next_page": 3,
            "data": [{"asset_id": "ast-102"}],
        },
        3: {
            "page": 3,
            "total_pages": 3,
            "next_page": None,
            "data": [{"asset_id": "ast-104"}],
        },
    }

    def mock_get(url, timeout):
        page = int(url.rsplit("=", 1)[1])
        if page == 2:
            attempts["2"] += 1
            if attempts["2"] == 1:
                return MockResponse(
                    429,
                    {"error": "rate_limited"},
                    {"Retry-After": "0"},
                )
        if page == 3:
            attempts["3"] += 1
            if attempts["3"] == 1:
                return MockResponse(
                    500,
                    {"error": "temporary_server_error"},
                )
        return MockResponse(200, payloads[page])

    monkeypatch.setattr(api_client.requests, "get", mock_get)
    monkeypatch.setattr(api_client.time, "sleep", lambda seconds: None)

    records = fetch_all_assets("http://example.test/api/v1/assets")

    assert [record["asset_id"] for record in records] == [
        "ast-101",
        "ast-102",
        "ast-104",
    ]
    assert attempts == {"2": 2, "3": 2}
