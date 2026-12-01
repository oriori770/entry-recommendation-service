import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from app.models.event import Event
from app.classification.taxonomy import CategoryDefinition
from app.classification.mock_classifier import MockEventClassifier
from app.classification.gemini_classifier import GeminiEventClassifier
from app.classification.ollama_classifier import OllamaEventClassifier
from app.classification.factory import get_event_classifier
from app.classification.service import EventClassificationService, DEFAULT_CATEGORIES

@pytest.fixture
def classifier():
    return MockEventClassifier()

def test_classifier_factory_selection():
    # Test local / ollama provider
    ollama_c = get_event_classifier("ollama", model_name="mistral:latest")
    assert isinstance(ollama_c, OllamaEventClassifier)
    assert ollama_c.model_name == "mistral:latest"

    local_c = get_event_classifier("local")
    assert isinstance(local_c, OllamaEventClassifier)

    # Test mock provider
    mock_c = get_event_classifier("mock")
    assert isinstance(mock_c, MockEventClassifier)

    # Test gemini provider
    gemini_c = get_event_classifier("gemini", model_name="gemini-4-hydrogen")
    assert isinstance(gemini_c, GeminiEventClassifier)
    assert gemini_c.model_name == "gemini-4-hydrogen"

    # Test fallback
    default_c = get_event_classifier("unknown_provider")
    assert isinstance(default_c, MockEventClassifier)


@pytest.mark.asyncio
async def test_gemini_classifier_uses_interactions_api():
    mock_interaction = MagicMock()
    mock_interaction.output_text = '{"category_key": "farbrengen", "confidence": 0.94, "reasoning": "התוועדות חסידית"}'

    mock_aclient = MagicMock()
    mock_aclient.interactions.create = AsyncMock(return_value=mock_interaction)
    mock_aio_cm = MagicMock()
    mock_aio_cm.__aenter__ = AsyncMock(return_value=mock_aclient)
    mock_aio_cm.__aexit__ = AsyncMock(return_value=None)

    mock_client = MagicMock()
    mock_client.aio = mock_aio_cm

    with patch("app.classification.gemini_classifier.genai.Client", return_value=mock_client):
        classifier = GeminiEventClassifier(api_key="test-key", model_name="gemini-4-hydrogen")
        res = await classifier.classify_event(
            name="התוועדות יט כסלו",
            description="התוועדות מרכזית",
            available_categories=DEFAULT_CATEGORIES,
        )

    assert res.category_key == "farbrengen"
    assert res.display_name == "התוועדות חסידית"
    assert res.confidence == 0.94
    call_kwargs = mock_aclient.interactions.create.call_args.kwargs
    assert call_kwargs["model"] == "gemini-4-hydrogen"
    assert call_kwargs["store"] is False
    assert call_kwargs["response_format"]["mime_type"] == "application/json"
    assert "farbrengen" in call_kwargs["response_format"]["schema"]["properties"]["category_key"]["enum"]

@pytest.mark.asyncio
async def test_classify_sports_event_dynamic(classifier):
    res = await classifier.classify_event(
        name="טורניר קט רגל ישיבתי",
        description="משחק גמר באולם",
        available_categories=DEFAULT_CATEGORIES
    )
    assert res.category_key == "football"
    assert res.display_name == "טורניר כדורגל"
    assert res.confidence >= 0.9

@pytest.mark.asyncio
async def test_classify_custom_saas_tenant_categories(classifier):
    custom_categories = [
        CategoryDefinition(
            key="vr_zone",
            display_name="מתחם מציאות מדומה",
            description="משחקי VR, משקפי מציאות מדומה, סימולטורים"
        ),
        CategoryDefinition(
            key="chess_club",
            display_name="מועדון שחמט",
            description="משחקי שחמט, תחרויות שח, אסטרטגיה"
        )
    ]

    res = await classifier.classify_event(
        name="תחרות שחמט נושאת פרסים",
        description="משחקי חשיבה בלובי",
        available_categories=custom_categories
    )
    assert res.category_key == "chess_club"
    assert res.display_name == "מועדון שחמט"

@pytest.mark.asyncio
async def test_classify_unknown_event_falls_back_to_other(classifier):
    res = await classifier.classify_event(
        name="אירוע ללא שם מוכר",
        description="פרטים נוספים ימסרו בהמשך",
        available_categories=DEFAULT_CATEGORIES
    )
    assert res.category_key == "other"

@pytest.mark.asyncio
async def test_classification_service_caching():
    mock_port = AsyncMock()
    service = EventClassificationService(classifier=mock_port)

    event = Event(
        name="טורניר כדורגל",
        date=datetime.now(),
        category="football"
    )
    result = await service.get_or_classify_event(event)
    assert result.category_key == "football"
    mock_port.classify_event.assert_not_called()

@pytest.mark.asyncio
async def test_classification_service_invokes_and_caches_on_event(classifier):
    service = EventClassificationService(classifier=classifier)
    event = Event(
        name="התוועדות יט כסלו",
        date=datetime.now()
    )
    assert event.category is None

    result = await service.get_or_classify_event(event)
    assert result.category_key == "farbrengen"
    assert result.display_name == "התוועדות חסידית"
    assert event.category == "farbrengen"


def test_parse_llm_json_strips_markdown_fences():
    from app.local_llm_client import parse_llm_json

    raw = 'Here is the result:\n```json\n{"category_key": "niggunim", "confidence": 0.91}\n```'
    parsed = parse_llm_json(raw)
    assert parsed["category_key"] == "niggunim"
    assert parsed["confidence"] == 0.91


@pytest.mark.asyncio
async def test_ollama_classifier_uses_local_llm_client():
    with patch(
        "app.classification.ollama_classifier.call_ollama_generate",
        new=AsyncMock(return_value={"category_key": "farbrengen", "confidence": 0.9, "reasoning": "התוועדות"}),
    ) as mock_call:
        classifier = OllamaEventClassifier(base_url="http://localhost:11434", model_name="Qwen/Qwen2.5-1.5B-Instruct")
        res = await classifier.classify_event(
            name="התוועדות יט כסלו",
            description="התוועדות חסידית",
            available_categories=DEFAULT_CATEGORIES,
        )

    assert res.category_key == "farbrengen"
    assert res.display_name == "התוועדות חסידית"
    assert mock_call.call_args.kwargs["num_predict"] == 256
