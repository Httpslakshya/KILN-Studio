"""Offline tests for Weekly Series Carousel auto-generation and endpoints."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import cv2
import pytest
from fastapi.testclient import TestClient

from backend.config.settings import settings
from backend.main import app
from backend.services import creator_library, creator_store, series_carousel


@pytest.fixture()
def isolated_series_env(tmp_path, monkeypatch):
    db_path = tmp_path / "kiln_series_test.db"
    media_root = tmp_path / "kiln_media"
    collection_root = media_root / "collection"
    collection_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "CREATOR_DB_PATH", str(db_path))
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(creator_library, "MEDIA_ROOT", media_root)
    monkeypatch.setattr(creator_library, "COLLECTION_ROOT", collection_root)

    # Keep unit tests deterministic and offline without external RSS/LLM/browser latency
    monkeypatch.setattr(series_carousel, "_fetch_topic_headlines", lambda topic, limit=6: [
        {"title": f"{topic} open model release drops latency 40%", "source": "TechDaily", "summary": "New local inference gains.", "url": "https://example.com/1"},
        {"title": f"Enterprise teams adopt {topic} agent workflows", "source": "AIWire", "summary": "Production rollout doubles.", "url": "https://example.com/2"},
    ])
    import backend.services.rag as rag_service
    monkeypatch.setattr(rag_service, "call_llm", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("offline test mode")))
    monkeypatch.setattr(series_carousel, "_render_slides_with_browser", lambda *args, **kwargs: None)

    creator_store.init()
    return tmp_path, media_root, collection_root


def _client():
    return TestClient(app), {"x-session-id": "guest@kiln.local"}


def test_carousel_themes_endpoint_lists_all_27(isolated_series_env):
    client, headers = _client()
    res = client.get("/api/creator/carousel/themes", headers=headers)
    assert res.status_code == 200
    themes = res.json()["data"]["themes"]
    ids = {t["id"] for t in themes}
    assert len(themes) == 27
    assert {"amber_crt", "caution_tape", "front_page", "kiln_neobrutalist", "forest_lime"} <= ids


def test_weekly_series_save_and_generate_carousel_into_collection(isolated_series_env):
    _tmp, media_root, _collection = isolated_series_env
    client, headers = _client()

    save_res = client.post(
        "/api/creator/series",
        headers=headers,
        json={
            "name": "Weekly AI Digest",
            "kind": "carousel",
            "cta_variant": "save",
            "hashtags": ["ai", "technews", "builders"],
            "structure": {
                "topic": "AI & Tech news",
                "carousel_theme": "amber_crt",
                "aspect_ratio": "portrait",
                "handle": "@kilnstudio",
                "auto_weekly": True,
            },
            "default_preset": {
                "carousel_theme": "amber_crt",
                "aspect_ratio": "portrait",
                "handle": "@kilnstudio",
            },
        },
    )
    assert save_res.status_code == 200
    series = save_res.json()["data"]["series"]
    sid = series["id"]

    gen_res = client.post(f"/api/creator/series/{sid}/generate-carousel", headers=headers)
    assert gen_res.status_code == 200
    data = gen_res.json()["data"]
    asset = data["asset"]
    assert asset["kind"] == "carousel"
    assert asset["metadata"]["theme"] == "amber_crt"
    assert asset["metadata"]["series_id"] == sid
    assert asset["metadata"]["topic"] == "AI & Tech news"
    assert 2 <= len(asset["files"]) <= 10
    assert len(asset["metadata"]["slides"]) == len(asset["files"])

    first_slide = media_root / asset["files"][0]
    assert first_slide.exists()
    assert first_slide.suffix.lower() == ".jpg"
    img = cv2.imread(str(first_slide))
    assert img is not None
    assert img.shape[:2] == (1350, 1080)

    # Series structure now records last_generated_at & last_asset_id
    updated_series = data["series"]
    assert updated_series["structure"]["last_generated_at"]
    assert updated_series["structure"]["last_asset_id"] == asset["id"]


def test_run_due_weekly_series_respects_7_day_cadence(isolated_series_env):
    _tmp, _media_root, _collection = isolated_series_env

    # 1. Recently generated -> should be skipped
    s_recent = creator_store.save_series_template(
        "Fresh Series",
        kind="carousel",
        structure={
            "topic": "Robotics weekly",
            "carousel_theme": "swiss_teal",
            "auto_weekly": True,
            "last_generated_at": (datetime.now(timezone.utc) - timedelta(days=2)).replace(microsecond=0).isoformat(),
        },
    )
    # 2. Auto disabled -> should be skipped
    s_manual = creator_store.save_series_template(
        "Manual Series",
        kind="carousel",
        structure={
            "topic": "Cloud architecture",
            "carousel_theme": "blueprint",
            "auto_weekly": False,
        },
    )
    # 3. Due (generated 8 days ago) -> should generate
    s_due = creator_store.save_series_template(
        "AI & Tech news",
        kind="carousel",
        structure={
            "topic": "AI & Tech news",
            "carousel_theme": "caution_tape",
            "auto_weekly": True,
            "last_generated_at": (datetime.now(timezone.utc) - timedelta(days=8)).replace(microsecond=0).isoformat(),
        },
    )

    generated = series_carousel.run_due_weekly_series(max_per_run=5, allow_browser=False)
    assert generated == 1

    assets = creator_library.list_assets(kind="carousel")
    assert len(assets) == 1
    assert assets[0]["metadata"]["series_id"] == s_due["id"]
    assert assets[0]["metadata"]["theme"] == "caution_tape"

    # Second immediate pass skips because s_due just ran
    assert series_carousel.run_due_weekly_series(max_per_run=5, allow_browser=False) == 0
    assert s_recent["id"] != s_due["id"] and s_manual["id"] != s_due["id"]
