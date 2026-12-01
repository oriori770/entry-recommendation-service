from typing import Optional, List
from app.config import settings
from app.local_llm_client import call_ollama_generate
from .classifier_port import EventClassifierPort
from .taxonomy import CategoryDefinition, EventClassificationResult
from .prompts import build_classification_system_prompt

class OllamaEventClassifier(EventClassifierPort):
    """
    Local LLM adapter running on-premise / localhost via Ollama (e.g. Llama 3, Mistral, Qwen).
    No external API keys, zero network data leak, completely free and private.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        model_name: str = "llama3:latest",
        timeout_seconds: int = 30
    ):
        self.base_url = (base_url or settings.OLLAMA_BASE_URL).rstrip("/")
        self.model_name = model_name or settings.LLM_MODEL or "llama3:latest"
        self.timeout_seconds = timeout_seconds

    async def classify_event(
        self,
        name: str,
        description: Optional[str] = None,
        available_categories: Optional[List[CategoryDefinition]] = None
    ) -> EventClassificationResult:
        categories = available_categories or []
        system_prompt = build_classification_system_prompt(categories)
        user_prompt = f"Event Name: {name}\nEvent Description: {description or 'None'}"

        try:
            data = await call_ollama_generate(
                base_url=self.base_url,
                model_name=self.model_name,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                num_predict=256,
                timeout_seconds=self.timeout_seconds,
            )

            matched_key = data.get("category_key", "other")
            matched_cat = next((c for c in categories if c.key == matched_key), None)

            return EventClassificationResult(
                category_key=matched_key,
                display_name=matched_cat.display_name if matched_cat else None,
                confidence=float(data.get("confidence", 0.9)),
                reasoning=data.get("reasoning", "Classified by local model")
            )
        except Exception as e:
            return EventClassificationResult(
                category_key="other",
                display_name="אחר",
                confidence=0.0,
                reasoning=f"Ollama local model error: {str(e)}"
            )
