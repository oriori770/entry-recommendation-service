import asyncio
import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from google import genai
from app.config import settings
from .classifier_port import EventClassifierPort
from .taxonomy import CategoryDefinition, EventClassificationResult
from .prompts import build_classification_system_prompt

logger = logging.getLogger(__name__)


class _GeminiClassificationSchema(BaseModel):
    category_key: str
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str


class GeminiEventClassifier(EventClassifierPort):
    """
    Google Gemini LLM adapter using the google-genai Interactions API.
    """

    def __init__(self, api_key: Optional[str] = None, model_name: str = "gemini-4-hydrogen"):
        self.api_key = api_key or settings.GEMINI_API_KEY
        self.model_name = model_name

    async def classify_event(
        self,
        name: str,
        description: Optional[str] = None,
        available_categories: Optional[List[CategoryDefinition]] = None
    ) -> EventClassificationResult:
        if not self.api_key:
            return EventClassificationResult(
                category_key="other",
                display_name="אחר",
                confidence=0.0,
                reasoning="GEMINI_API_KEY is not configured"
            )

        categories = available_categories or []
        active_keys = [c.key for c in categories if c.is_active]
        system_prompt = build_classification_system_prompt(categories)

        schema = _GeminiClassificationSchema.model_json_schema()
        if active_keys:
            schema["properties"]["category_key"]["enum"] = active_keys

        try:
            prompt = f"Event Name: {name}\nEvent Description: {description or 'None'}"
            async with genai.Client(api_key=self.api_key).aio as aclient:
                interaction = await asyncio.wait_for(
                    aclient.interactions.create(
                        model=self.model_name,
                        system_instruction=system_prompt,
                        input=prompt,
                        store=False,
                        timeout=10.0,
                        response_format={
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": schema,
                        },
                    ),
                    timeout=12.0,
                )

            data = _GeminiClassificationSchema.model_validate_json(interaction.output_text or "{}")
            matched_key = data.category_key or "other"
            matched_cat = next((c for c in categories if c.key == matched_key), None)

            return EventClassificationResult(
                category_key=matched_key,
                display_name=matched_cat.display_name if matched_cat else None,
                confidence=float(data.confidence),
                reasoning=data.reasoning,
            )
        except Exception as e:
            logger.warning("Gemini event classification failed: %s", e, exc_info=True)
            return EventClassificationResult(
                category_key="other",
                display_name="אחר",
                confidence=0.0,
                reasoning=f"Gemini classification error: {str(e)}"
            )
