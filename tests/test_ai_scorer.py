import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from app.models.event import Event
from app.recommendations.scoring_config import CandidateMatch
from app.recommendations.ai_prompts import build_scorer_user_prompt
from app.recommendations.ai_scorer_mock import MockAIScorer
from app.recommendations.ai_scorer_llm import LLMAIScorer

@pytest.fixture
def sample_event():
    return Event(
        name="טורניר כדורגל ערב",
        date=datetime(2026, 11, 26, 19, 0, 0),
        category="football",
        time_bucket="evening_17_21"
    )

@pytest.fixture
def sample_candidates():
    return [
        CandidateMatch(
            participant_id="part_1",
            participant_name="יוסי כהן",
            total_score=680.0,
            breakdown={
                "category_attendances": 10,
                "time_bucket_attendances": 8,
                "day_of_week_attendances": 7,
                "current_streak": 4
            }
        ),
        CandidateMatch(
            participant_id="part_2",
            participant_name="אברהם לוי",
            total_score=120.0,
            breakdown={
                "category_attendances": 1,
                "time_bucket_attendances": 2,
                "day_of_week_attendances": 1,
                "current_streak": 0
            }
        )
    ]

@pytest.mark.asyncio
async def test_mock_scorer_generates_grounded_hebrew_reasoning(sample_event, sample_candidates):
    scorer = MockAIScorer()
    recs = await scorer.generate_recommendations(sample_event, sample_candidates)

    assert len(recs) == 2

    top = recs[0]
    assert top.participant_id == "part_1"
    assert top.score >= 90  # Normalized relative score
    assert "השתתף ב-10 אירועים" in top.reasoning
    assert "רצף נוכחות של 4" in top.reasoning

    second = recs[1]
    assert second.participant_id == "part_2"
    assert second.score < top.score
    assert "השתתף ב-1 אירועים" in second.reasoning

@pytest.mark.asyncio
async def test_llm_scorer_fallback_to_mock_on_mock_provider(sample_event, sample_candidates):
    scorer = LLMAIScorer(provider="mock")
    recs = await scorer.generate_recommendations(sample_event, sample_candidates)

    assert len(recs) == 2
    assert 0 <= recs[0].score <= 100
    assert len(recs[0].reasoning) > 0

@pytest.mark.asyncio
async def test_scorer_handles_empty_candidates(sample_event):
    scorer = MockAIScorer()
    recs = await scorer.generate_recommendations(sample_event, [])
    assert recs == []


def test_scorer_prompt_omits_participant_names(sample_event, sample_candidates):
    prompt = build_scorer_user_prompt(sample_event, sample_candidates)
    assert "part_1" in prompt
    assert "יוסי כהן" not in prompt
    assert "אברהם לוי" not in prompt


@pytest.mark.asyncio
async def test_llm_scorer_gemini_uses_interactions_api(monkeypatch, sample_event, sample_candidates):
    from app.config import settings
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-gemini-key")

    mock_interaction = MagicMock()
    mock_interaction.output_text = (
        '{"recommendations": ['
        '{"participant_id": "part_1", "score": 96, "reasoning": "השתתפה ב-10 אירועים בקטגוריה זו"}, '
        '{"participant_id": "part_2", "score": 55, "reasoning": "השתתפה פעם אחת בקטגוריה זו"}'
        ']}'
    )

    mock_aclient = MagicMock()
    mock_aclient.interactions.create = AsyncMock(return_value=mock_interaction)
    mock_aio_cm = MagicMock()
    mock_aio_cm.__aenter__ = AsyncMock(return_value=mock_aclient)
    mock_aio_cm.__aexit__ = AsyncMock(return_value=None)

    mock_client = MagicMock()
    mock_client.aio = mock_aio_cm

    with patch("app.recommendations.ai_scorer_llm.genai.Client", return_value=mock_client):
        scorer = LLMAIScorer(provider="gemini", model_name="gemini-4-hydrogen")
        recs = await scorer.generate_recommendations(sample_event, sample_candidates)

    assert len(recs) == 2
    assert recs[0].participant_id == "part_1"
    assert recs[0].participant_name == "יוסי כהן"
    assert recs[0].score == 96
    assert recs[0].breakdown["scoring_source"] == "gemini"
    assert "10" in recs[0].reasoning
    call_kwargs = mock_aclient.interactions.create.call_args.kwargs
    assert call_kwargs["model"] == "gemini-4-hydrogen"
    assert call_kwargs["store"] is False
    assert call_kwargs["response_format"]["mime_type"] == "application/json"


@pytest.mark.asyncio
async def test_llm_scorer_local_requests_expanded_num_predict(sample_event, sample_candidates):
    mock_payload = {
        "recommendations": [
            {"participant_id": "part_1", "score": 92, "reasoning": "השתתפה ב-10 אירועים"},
            {"participant_id": "part_2", "score": 60, "reasoning": "השתתפה פעם אחת"},
        ]
    }
    with patch(
        "app.recommendations.ai_scorer_llm.call_ollama_generate",
        new=AsyncMock(return_value=mock_payload),
    ) as mock_call:
        scorer = LLMAIScorer(provider="local", model_name="Qwen/Qwen2.5-1.5B-Instruct")
        recs = await scorer.generate_recommendations(sample_event, sample_candidates)

    assert len(recs) == 2
    assert recs[0].breakdown["scoring_source"] == "ollama"
    assert mock_call.call_args.kwargs["num_predict"] >= 512
    assert mock_call.call_args.kwargs["model_name"] == "Qwen/Qwen2.5-1.5B-Instruct"
