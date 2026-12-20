"""Pruebas unitarias del contrato central, sin proveedores ni escrituras de datos."""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from api.services.research import (
    ProviderReport,
    ProviderState,
    ResearchDocument,
    ResearchEngine,
    ResearchQuery,
    ResearchScope,
    SourceKind,
    TimeWindow,
)


class FakeProvider:
    name = "fixture-provider"

    async def search(self, query: ResearchQuery):
        now = datetime.now(timezone.utc)
        items = [
            ResearchDocument(
                title="Official decision",
                url="https://example.org/doc?id=1#page=2",
                source_name="Example Court",
                source_kind=SourceKind.INSTITUTIONAL,
                event_at=now,
                published_at=now,
                updated_at=now,
                retrieved_at=now,
                is_primary_source=True,
                is_official_document=True,
            ),
            ResearchDocument(
                title="Duplicate URL",
                url="https://EXAMPLE.org/doc?id=1",
                source_name="Example Court mirror",
                source_kind=SourceKind.PRIMARY_DOCUMENT,
            ),
        ]
        return items, ProviderReport(
            provider=self.name,
            state=ProviderState.OK,
            retrieved_count=len(items),
            consulted_at=now,
        )


def test_query_models_global_region_and_custom_time_range():
    start = datetime(2026, 12, 19, tzinfo=timezone.utc)
    end = datetime(2026, 12, 20, tzinfo=timezone.utc)
    query = ResearchQuery(
        text="últimas decisiones de la Unión Europea",
        scope=ResearchScope.GEOPOLITICS,
        regions=["Europe"],
        countries=["European Union"],
        time_window=TimeWindow.CUSTOM,
        custom_start=start,
        custom_end=end,
        timezone_name="Europe/Brussels",
    )
    assert query.regions == ["Europe"]
    assert query.timezone_name == "Europe/Brussels"
    with pytest.raises(ValidationError):
        ResearchQuery(text="query", time_window=TimeWindow.CUSTOM)
    with pytest.raises(ValidationError):
        ResearchQuery(text="query", as_of=datetime(2026, 12, 20))


@pytest.mark.asyncio
async def test_engine_deduplicates_and_tracks_provider_retrieval():
    now = datetime.now(timezone.utc)
    query = ResearchQuery(text="official decision", limit=10, as_of=now)
    response = await ResearchEngine([FakeProvider()]).investigate(query)

    assert len(response.documents) == 1
    assert response.documents[0].is_official_document
    assert response.providers[0].state == ProviderState.OK
    assert response.providers[0].consulted_at.tzinfo is not None
    assert response.coverage_complete is True


@pytest.mark.asyncio
async def test_engine_without_providers_reports_no_internet_coverage():
    response = await ResearchEngine().investigate(ResearchQuery(text="query"))
    assert response.documents == []
    assert response.coverage_complete is False
    assert any("No hay proveedores habilitados" in item for item in response.limitations)
