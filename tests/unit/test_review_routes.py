"""Tests for the POST /reviews processing path.

Covers the case issue #36 names: a profile that exists but has no
ingested content. The reproduction on the issue ran this through the
live API; these cases run the same inputs through the real
``process_review`` code with the surrounding pipeline stages mocked.
"""

from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest

from core.services.review_service import process_review


@pytest.mark.unit
class TestReviewProcessingWithoutIngestedContent:
    """Test suite for review processing when a profile has no sources."""

    @pytest.fixture
    def mock_db_session(self):
        """Create a mock async database session."""
        session = AsyncMock()
        session.add = Mock()
        session.commit = AsyncMock()
        session.refresh = AsyncMock()
        session.execute = AsyncMock()
        return session

    @pytest.fixture
    def mock_review(self):
        """Create a mock Review object in its freshly created state."""
        review = Mock()
        review.id = uuid4()
        review.status = "pending"
        review.sections = None
        review.overall_score = None
        review.error_message = None
        return review

    @pytest.fixture
    def mock_profile(self):
        """Create a mock Profile object with nothing to ingest."""
        profile = Mock()
        profile.id = uuid4()
        profile.user_id = uuid4()
        profile.github_username = None
        profile.portfolio_url = None
        profile.resume_text = None
        return profile

    @staticmethod
    def _wire_lookups(mock_db_session, mock_review, mock_profile):
        """Make the two select() lookups in process_review resolve."""
        review_result = Mock()
        review_result.scalars.return_value.first.return_value = mock_review
        profile_result = Mock()
        profile_result.scalars.return_value.first.return_value = mock_profile
        mock_db_session.execute.side_effect = [review_result, profile_result]

    @pytest.mark.asyncio
    async def test_empty_ingestion_marks_review_failed_with_error_message(
        self, mock_db_session, mock_review, mock_profile
    ):
        """A profile with no ingested content fails the review with an error.

        This is the behavior issue #36 asks for. Before the guard, the
        review reached status="complete" with overall_score=0.81 and
        error_message=None.
        """
        self._wire_lookups(mock_db_session, mock_review, mock_profile)

        with patch(
            "core.services.review_service._run_ingestion_pipeline",
            new=AsyncMock(return_value=[]),
        ):
            await process_review(mock_db_session, mock_review.id, mock_profile.id)

        assert mock_review.status == "failed"
        assert mock_review.error_message is not None
        assert mock_review.error_message != ""

    @pytest.mark.asyncio
    async def test_empty_ingestion_does_not_run_agent_orchestration(
        self, mock_db_session, mock_review, mock_profile
    ):
        """The empty path returns an error instead of doing the work.

        The reproduction showed sources_count=0 logged and then every
        remaining stage running anyway.
        """
        self._wire_lookups(mock_db_session, mock_review, mock_profile)

        orchestration = AsyncMock(return_value={"sections": []})
        with (
            patch(
                "core.services.review_service._run_ingestion_pipeline",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "core.services.review_service._run_agent_orchestration",
                new=orchestration,
            ),
        ):
            await process_review(mock_db_session, mock_review.id, mock_profile.id)

        orchestration.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_non_empty_ingestion_still_completes(
        self, mock_db_session, mock_review, mock_profile
    ):
        """The control from the reproduction: sources present still completes.

        Without this, a guard that failed every review would pass the
        case above.
        """
        self._wire_lookups(mock_db_session, mock_review, mock_profile)
        sections = [
            {
                "section_name": "Technical Skills",
                "content": "Detailed feedback on technical skills",
                "confidence": 0.85,
            }
        ]

        with (
            patch(
                "core.services.review_service._run_ingestion_pipeline",
                new=AsyncMock(return_value=[Mock(), Mock()]),
            ),
            patch(
                "core.services.review_service._run_agent_orchestration",
                new=AsyncMock(return_value={"sections": sections}),
            ),
            patch(
                "core.services.review_service._run_rag_retrieval_generation",
                new=AsyncMock(return_value={"sections": sections, "overall_score": 0.81}),
            ),
            patch(
                "core.services.review_service._run_safety_checks",
                new=AsyncMock(return_value=True),
            ),
        ):
            await process_review(mock_db_session, mock_review.id, mock_profile.id)

        assert mock_review.status == "complete"
        assert mock_review.error_message is None
