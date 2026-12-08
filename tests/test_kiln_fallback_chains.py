"""Offline unit coverage for Kiln's quality and free-provider fallback rules."""
import uuid

import pytest

from backend.services import reel_transcript
from backend.services.live_rag.ingestion import rss_fetcher
from backend.services.transcription import TranscriptQualityError, validate_transcript


GOOD_TRANSCRIPT = "This transcript contains twenty words so it passes the minimum length check for the quality gate in Kiln Studio with confidence."


def test_transcript_quality_gate_rejects_short_and_low_confidence_text():
    with pytest.raises(TranscriptQualityError, match="at least 20"):
        validate_transcript("Only a few words here")
    with pytest.raises(TranscriptQualityError, match="avg_logprob"):
        validate_transcript(GOOD_TRANSCRIPT, mean_avg_logprob=-1.01)


def test_transcript_quality_gate_accepts_reliable_text():
    assert validate_transcript(GOOD_TRANSCRIPT, mean_avg_logprob=-0.4) >= 20


def test_trend_sources_fail_independently(monkeypatch):
    monkeypatch.setattr(rss_fetcher.settings, "YOUTUBE_API_KEY", "")
    monkeypatch.setattr(rss_fetcher.settings, "REDDIT_CLIENT_ID", "")
    monkeypatch.setattr(rss_fetcher.settings, "REDDIT_CLIENT_SECRET", "")
    monkeypatch.setattr(rss_fetcher.settings, "NEWS_API_KEY", "")
    fetcher = rss_fetcher.LiveRSSFetcher()

    def trends_failure(*_args, **_kwargs):
        raise RuntimeError("simulated Trends source outage")

    monkeypatch.setattr(fetcher, "_google_trends", trends_failure)
    monkeypatch.setattr(fetcher, "_rss", lambda *_args, **_kwargs: [{
        "title": "Google News item", "url": "https://news.example/item", "source_name": "News"
    }])
    monkeypatch.setattr(fetcher, "_hacker_news", lambda *_args, **_kwargs: [{
        "title": "Hacker News item", "url": "https://hn.example/item", "source_name": "Hacker News"
    }])
    monkeypatch.setattr(fetcher, "_gdelt", lambda *_args, **_kwargs: [])

    items, statuses = fetcher.fetch_all(f"isolation-{uuid.uuid4()}", max_items=5, region="IN")
    status_by_source = {row["source"]: row for row in statuses}
    assert status_by_source["Google Trends"]["status"] == "error"
    assert status_by_source["Google News RSS"]["status"] == "ok"
    assert status_by_source["Hacker News"]["status"] == "ok"
    assert status_by_source["YouTube Trending"]["status"] == "not_configured"
    assert len(items) == 2


def test_trend_sources_cache_duplicate_refresh(monkeypatch):
    monkeypatch.setattr(rss_fetcher.settings, "YOUTUBE_API_KEY", "")
    monkeypatch.setattr(rss_fetcher.settings, "REDDIT_CLIENT_ID", "")
    monkeypatch.setattr(rss_fetcher.settings, "REDDIT_CLIENT_SECRET", "")
    monkeypatch.setattr(rss_fetcher.settings, "NEWS_API_KEY", "")
    fetcher = rss_fetcher.LiveRSSFetcher()
    calls = {"trends": 0, "news": 0, "hn": 0, "gdelt": 0}

    def items(source, name):
        calls[name] += 1
        return [{"title": source, "url": f"https://{name}.example/{uuid.uuid4()}", "source_name": source}]

    monkeypatch.setattr(fetcher, "_google_trends", lambda *_: items("Trends", "trends"))
    monkeypatch.setattr(fetcher, "_rss", lambda *_: items("News", "news"))
    monkeypatch.setattr(fetcher, "_hacker_news", lambda *_: items("HN", "hn"))
    monkeypatch.setattr(fetcher, "_gdelt", lambda *_: items("GDELT", "gdelt"))
    query = f"cache-{uuid.uuid4()}"

    first_items, first_status = fetcher.fetch_all(query, max_items=5, region="US")
    second_items, second_status = rss_fetcher.LiveRSSFetcher().fetch_all(query, max_items=5, region="US")
    assert len(first_items) == len(second_items) == 4
    assert first_status == second_status
    assert calls == {"trends": 1, "news": 1, "hn": 1, "gdelt": 1}


def test_youtube_captions_precede_audio_fallbacks(monkeypatch):
    steps = []
    monkeypatch.setattr("backend.services.youtube_transcript.fetch_youtube_transcript", lambda _url: GOOD_TRANSCRIPT)
    monkeypatch.setattr(reel_transcript, "_download_youtube_audio_with_ytdlp",
                        lambda *_args: steps.append("yt-dlp-audio"))
    monkeypatch.setattr(reel_transcript, "_download_youtube_audio_with_pytubefix",
                        lambda *_args: steps.append("pytubefix-audio"))

    transcript = reel_transcript.fetch_video_transcript("https://www.youtube.com/watch?v=abc123")
    assert transcript == GOOD_TRANSCRIPT
    assert steps == []


def test_youtube_audio_order_is_ytdlp_then_pytubefix_then_manual(monkeypatch):
    steps = []

    def captions(_url):
        steps.append("captions")
        raise RuntimeError("no public captions")

    def ytdlp_audio(_url, _folder):
        steps.append("yt-dlp-audio")
        raise RuntimeError("audio unavailable")

    def pytubefix_audio(_url, _folder):
        steps.append("pytubefix-audio")
        raise RuntimeError("fallback unavailable")

    monkeypatch.setattr("backend.services.youtube_transcript.fetch_youtube_transcript", captions)
    monkeypatch.setattr(reel_transcript, "_download_youtube_audio_with_ytdlp", ytdlp_audio)
    monkeypatch.setattr(reel_transcript, "_download_youtube_audio_with_pytubefix", pytubefix_audio)
    with pytest.raises(RuntimeError, match="/transcript"):
        reel_transcript.fetch_video_transcript("https://youtu.be/abc123")
    assert steps == ["captions", "yt-dlp-audio", "pytubefix-audio"]
