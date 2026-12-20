"""Simulated Tavily tests; no network, credentials, or persistent CSV writes."""
from datetime import datetime, timezone

import httpx
import pytest

from api.services.research import (
    ProviderState,
    ResearchQuery,
    ResearchScope,
    TavilyProvider,
    TimeWindow,
    _TAVILY_CACHE,
    _TAVILY_DAILY_USAGE,
)


class FakeAsyncClient:
    def __init__(self, response):
        self.response = response
        self.payloads = []
        self.headers = []

    async def post(self, url, *, json, headers=None):
        self.payloads.append((url, json))
        self.headers.append(headers or {})
        self.response.request = httpx.Request("POST", url, json=json)
        return self.response


@pytest.fixture(autouse=True)
def clean_provider_state():
    _TAVILY_CACHE.clear()
    _TAVILY_DAILY_USAGE.clear()
    yield
    _TAVILY_CACHE.clear()
    _TAVILY_DAILY_USAGE.clear()


@pytest.mark.asyncio
async def test_no_api_key_does_not_make_request():
    client = FakeAsyncClient(None)
    documents, report = await TavilyProvider(api_key="", client=client).search(
        ResearchQuery(text="Venezuela", scope=ResearchScope.NEWS)
    )
    assert documents == []
    assert report.state == ProviderState.NOT_CONFIGURED
    assert client.payloads == []


@pytest.mark.asyncio
async def test_tavily_payload_and_response_are_adapted_without_network():
    response = httpx.Response(200, json={"results": [{
        "title": "Actualización", "url": "https://example.org/story",
        "content": "Resumen", "published_date": "2025-01-02T12:00:00Z",
    }], "usage": {"credits": 1}})
    client = FakeAsyncClient(response)
    query = ResearchQuery(text="Venezuela CPI", scope=ResearchScope.NEWS,
                          regions=["América Latina"], time_window=TimeWindow.LAST_7_DAYS,
                          limit=5, languages=["es"],
                          as_of=datetime.fromisoformat("2025-01-05T12:00:00+00:00"))
    docs, report = await TavilyProvider(api_key="test-only", client=client).search(query)
    assert report.state == ProviderState.OK, report.message
    assert len(docs) == 1 and docs[0].title == "Actualización"
    url, payload = client.payloads[0]
    assert url == "https://api.tavily.com/search"
    assert "api_key" not in payload
    assert client.headers[0]["Authorization"] == "Bearer test-only"
    assert "Venezuela CPI" in payload["query"]
    assert "América Latina" in payload["query"]
    assert payload["time_range"] == "week"
    assert payload["auto_parameters"] is False
    assert payload["include_usage"] is True
    assert payload["language"] == "es"
    assert report.usage == {"credits": 1}
    assert payload["include_answer"] is False
    assert payload["include_raw_content"] is False


@pytest.mark.asyncio
async def test_failed_http_is_reported_not_raised():
    class BrokenClient:
        async def post(self, *_args, **_kwargs):
            raise httpx.ConnectError("offline")

    docs, report = await TavilyProvider(api_key="test-only", client=BrokenClient()).search(
        ResearchQuery(text="CPI order")
    )
    assert docs == []
    assert report.state == ProviderState.ERROR


@pytest.mark.asyncio
async def test_cache_avoids_duplicate_provider_requests():
    response = httpx.Response(200, json={"results": [{
        "title": "CPI", "url": "https://example.org/cpi", "content": "Texto",
    }], "usage": {"credits": 1}})
    client = FakeAsyncClient(response)
    provider = TavilyProvider(api_key="test-only", client=client)
    query = ResearchQuery(text="CPI order", languages=["es"])
    first, _ = await provider.search(query)
    second, report = await provider.search(query)
    assert len(first) == len(second) == 1
    assert len(client.payloads) == 1
    assert "caché" in (report.message or "")


@pytest.mark.asyncio
async def test_local_credit_budget_blocks_requests(monkeypatch):
    monkeypatch.setattr("api.services.research._TAVILY_MAX_CREDITS", 0)
    client = FakeAsyncClient(None)
    docs, report = await TavilyProvider(api_key="test-only", client=client).search(
        ResearchQuery(text="CPI order")
    )
    assert docs == []
    assert report.state == ProviderState.RATE_LIMITED
    assert client.payloads == []


def test_pdf_public_host_rejects_local_literal_without_network():
    from api.services.research import _is_public_host

    assert not _is_public_host("127.0.0.1")
    assert not _is_public_host("10.0.0.1")