from api_client import fetch_all_assets
from config import API_BASE_URL, DB_PATH
from data_cleaner import clean_record
from database import get_tenant_risk_summary, init_db, save_assets


def run_pipeline(db_path: str = DB_PATH, base_url: str = API_BASE_URL) -> None:
    conn = init_db(db_path)
    records = [clean_record(record) for record in fetch_all_assets(base_url)]
    save_assets(conn, records)
    conn.close()


if __name__ == "__main__":
    run_pipeline()
    print("Pipeline finished.")
