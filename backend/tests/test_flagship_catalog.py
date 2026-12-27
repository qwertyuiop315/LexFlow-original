from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services.flagship_catalog import get_ai_case_map


def test_case_map_catalog_has_complete_graph_contract() -> None:
    catalog = get_ai_case_map()

    assert catalog["summary"]["case_count"] == len(catalog["cases"])
    assert catalog["summary"]["topic_count"] == len(catalog["topics"])
    assert catalog["summary"]["jurisdiction_count"] == len(
        {(item["region"], item["admin_code"]) for item in catalog["cases"]}
    )
    assert catalog["summary"]["case_count"] >= 50
    case_ids = {item["id"] for item in catalog["cases"]}
    assert len(case_ids) == len(catalog["cases"])
    assert all(
        edge["source"] in case_ids and edge["target"] in case_ids for edge in catalog["relations"]
    )
    assert all(update["case_id"] in case_ids for update in catalog["updates"])
    assert all(item["source_url"].startswith("https://") for item in catalog["cases"])
    assert all(len(item["coordinates"]) == 2 for item in catalog["cases"])
    assert all(
        item["admin_code"] and item["admin_name"] and item["city"] for item in catalog["cases"]
    )


def test_case_map_endpoint_returns_research_catalog() -> None:
    with TestClient(app) as client:
        response = client.get("/flagship/ai-case-map")

    assert response.status_code == 200
    payload = response.json()
    assert payload["summary"]["title"] == "全球 AI 法律案例地图"
    assert {item["region"] for item in payload["cases"]} == {"CN", "US", "UK", "DE", "EU"}


def test_case_map_update_endpoint_supports_region_and_cursor() -> None:
    with TestClient(app) as client:
        response = client.get("/flagship/ai-case-map/updates", params={"region": "US"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["region"] == "US"
    assert payload["cursor"]
    assert payload["poll_after_seconds"] == 15
    assert payload["sources"][0]["status"] == "online"
    assert all(item["case_id"].startswith("us-") for item in payload["items"])

    with TestClient(app) as client:
        incremental = client.get(
            "/flagship/ai-case-map/updates",
            params={"region": "US", "after": payload["cursor"]},
        )

    assert incremental.status_code == 200
    assert incremental.json()["items"] == []


def test_case_map_update_endpoint_rejects_unknown_region() -> None:
    with TestClient(app) as client:
        response = client.get("/flagship/ai-case-map/updates", params={"region": "APAC"})

    assert response.status_code == 422
