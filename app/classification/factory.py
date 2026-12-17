from typing import Optional
from app.config import settings
from .classifier_port import EventClassifierPort
from .mock_classifier import MockEventClassifier
from .gemini_classifier import GeminiEventClassifier
from .ollama_classifier import OllamaEventClassifier

def get_event_classifier(
    provider: Optional[str] = None,
    model_name: Optional[str] = None,
    base_url: Optional[str] = None
) -> EventClassifierPort:
    """
    Factory creating an EventClassifierPort based on environment or tenant preferences.
    Supported Providers:
      - 'ollama' / 'local': Local offline model running via Ollama (e.g. Llama 3, Mistral, Qwen)
      - 'mock': Rule-based fast deterministic classifier (zero API cost, tests)
      - 'gemini': Google Gemini models (e.g. gemini-4-hydrogen)
    """
    selected_provider = (provider or settings.LLM_PROVIDER).lower().strip()

    if selected_provider in ("ollama", "local"):
        model = model_name or settings.LLM_MODEL or "llama3:latest"
        url = base_url or settings.OLLAMA_BASE_URL
        return OllamaEventClassifier(
            base_url=url,
            model_name=model,
            timeout_seconds=settings.LOCAL_LLM_CLASSIFIER_TIMEOUT_SECONDS,
        )

    elif selected_provider == "gemini":
        model = model_name or settings.LLM_MODEL or "gemini-4-hydrogen"
        return GeminiEventClassifier(model_name=model)

    elif selected_provider == "mock":
        return MockEventClassifier()

    else:
        return MockEventClassifier()
