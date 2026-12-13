import time

import requests

from config import API_BASE_URL


def fetch_all_assets(
    base_url: str = API_BASE_URL,
    timeout: float = 5.0,
    max_retries: int = 3,
) -> list[dict]:
    all_records: list[dict] = []
    page: int | None = 1
    visited_pages: set[int] = set()

    while page is not None:
        if page in visited_pages:
            raise RuntimeError(f"API pagination returned a repeated page: {page}")
        visited_pages.add(page)

        retry_count = 0
        while True:
            try:
                response = requests.get(
                    f"{base_url}?page={page}",
                    timeout=timeout,
                )
            except requests.Timeout as exc:
                retry_count += 1
                if retry_count >= max_retries:
                    raise RuntimeError(
                        f"Timed out fetching page {page} after {max_retries} attempts"
                    ) from exc
                time.sleep(1)
                continue
            except requests.RequestException as exc:
                retry_count += 1
                if retry_count >= max_retries:
                    raise RuntimeError(
                        f"Failed to fetch page {page} after {max_retries} attempts"
                    ) from exc
                time.sleep(1)
                continue

            if response.status_code == 429:
                retry_count += 1
                if retry_count >= max_retries:
                    raise RuntimeError(
                        f"Rate limit persisted for page {page} after {max_retries} attempts"
                    )

                retry_after = response.headers.get("Retry-After", "1")
                try:
                    delay = float(retry_after)
                except (TypeError, ValueError):
                    delay = 1.0
                time.sleep(max(0.0, delay))
                continue

            if response.status_code >= 500:
                retry_count += 1
                if retry_count >= max_retries:
                    raise RuntimeError(
                        f"Server error persisted for page {page} after {max_retries} attempts"
                    )
                time.sleep(1)
                continue

            if response.status_code != 200:
                raise RuntimeError(
                    f"Unexpected HTTP {response.status_code} while fetching page {page}"
                )

            try:
                payload = response.json()
            except (requests.JSONDecodeError, ValueError) as exc:
                raise RuntimeError(
                    f"Invalid JSON returned for page {page}"
                ) from exc

            if not isinstance(payload, dict):
                raise RuntimeError(
                    f"Invalid API response for page {page}: expected a JSON object"
                )

            data = payload.get("data")
            if not isinstance(data, list):
                raise RuntimeError(
                    f"Invalid API response for page {page}: 'data' must be a list"
                )

            all_records.extend(
                record for record in data if isinstance(record, dict)
            )
            break

        next_page = payload.get("next_page")
        if next_page is not None:
            try:
                page = int(next_page)
            except (TypeError, ValueError) as exc:
                raise RuntimeError(
                    f"Invalid next_page value from page {page}: {next_page!r}"
                ) from exc
        else:
            total_pages = payload.get("total_pages")
            try:
                total_pages_int = int(total_pages) if total_pages is not None else None
            except (TypeError, ValueError):
                total_pages_int = None

            if total_pages_int is not None and page < total_pages_int:
                page = page + 1
            else:
                page = None

    return all_records
