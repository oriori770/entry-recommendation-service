import asyncio
import json
import logging
import urllib.request
from typing import List, Optional
from pydantic import BaseModel, Field
from google import genai
from app.config import settings
from app.models.event import Event
from .scoring_config import CandidateMatch
from .ai_scorer_port import AIScorerPort, ParticipantRecommendation
from .ai_prompts import build_scorer_system_prompt, build_scorer_user_prompt
from .ai_scorer_mock import MockAIScorer

logger = logging.getLogger(__name__)


class _GeminiRecommendationItem(BaseModel):
    participant_id: str
    score: int = Field(ge=0, le=100)
    reasoning: str


class _GeminiRecommendationsOutput(BaseModel):
    recommendations: List[_GeminiRecommendationItem]


class LLMAIScorer(AIScorerPort):
    """
    LLM Scorer supporting local Ollama models or Gemini Interactions API.
    Falls back gracefully to MockAIScorer upon network or parsing issues.
    """

    def __init__(
        self,
        provider: Optional[str] = None,
        model_name: Optional[str] = None
    ):
        self.provider = (provider or settings.LLM_PROVIDER).lower().strip()
        self.model_name = model_name or settings.LLM_MODEL
        self.fallback = MockAIScorer()

    async def generate_recommendations(
        self,
        event: Event,
        candidates: List[CandidateMatch]
    ) -> List[ParticipantRecommendation]:
        if not candidates:
            return []

        # If configured as mock, use deterministic mock immediately
        if self.provider == "mock":
            recs = await self.fallback.generate_recommendations(event, candidates)
            return self._with_source(recs, "mock")

        system_prompt = build_scorer_system_prompt()
        user_prompt = build_scorer_user_prompt(event, candidates)

        try:
            # 1. Ollama / Local Model
            if self.provider in ("ollama", "local"):
                base_url = settings.OLLAMA_BASE_URL.rstrip("/")
                endpoint = f"{base_url}/api/generate"
                model_name = self.model_name or "llama3:latest"
                payload = {
                    "model": model_name,
                    "system": system_prompt,
                    "prompt": user_prompt,
                    "format": "json",
                    "stream": False
                }
                req = urllib.request.Request(
                    endpoint,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    raw_res = json.loads(resp.read().decode("utf-8"))
                    text = raw_res.get("response", "{}")
                    data = json.loads(text)
                    fallback_map = await self._build_fallback_map_if_needed(data, event, candidates)
                    recs = self._map_llm_response(data, candidates, fallback_map=fallback_map)
                    logger.info("Scored %d candidates with Ollama (%s)", len(recs), model_name)
                    return self._with_source(recs, "ollama")

            # 2. Gemini (Interactions API via google-genai)
            elif self.provider == "gemini":
                if not settings.GEMINI_API_KEY:
                    logger.warning("GEMINI_API_KEY is not configured; falling back to MockAIScorer")
                    recs = await self.fallback.generate_recommendations(event, candidates)
                    return self._with_source(recs, "mock_fallback")

                model_name = self.model_name or "gemini-4-hydrogen"
                async with genai.Client(api_key=settings.GEMINI_API_KEY).aio as aclient:
                    interaction = await asyncio.wait_for(
                        aclient.interactions.create(
                            model=model_name,
                            system_instruction=system_prompt,
                            input=user_prompt,
                            store=False,
                            timeout=12.0,
                            response_format={
                                "type": "text",
                                "mime_type": "application/json",
                                "schema": _GeminiRecommendationsOutput.model_json_schema(),
                            },
                        ),
                        timeout=15.0,
                    )
                parsed = _GeminiRecommendationsOutput.model_validate_json(
                    interaction.output_text or '{"recommendations": []}'
                )
                llm_payload = {"recommendations": [item.model_dump() for item in parsed.recommendations]}
                fallback_map = await self._build_fallback_map_if_needed(llm_payload, event, candidates)
                recs = self._map_llm_response(llm_payload, candidates, fallback_map=fallback_map)
                logger.info("Scored %d candidates with Gemini (%s)", len(recs), model_name)
                return self._with_source(recs, "gemini")

        except Exception as exc:
            logger.warning(
                "LLM scorer (provider=%s) failed, falling back to MockAIScorer: %s",
                self.provider,
                exc,
                exc_info=True,
            )

        # Fallback on any failure
        recs = await self.fallback.generate_recommendations(event, candidates)
        return self._with_source(recs, "mock_fallback")

    @staticmethod
    def _with_source(
        recs: List[ParticipantRecommendation],
        source: str,
    ) -> List[ParticipantRecommendation]:
        for rec in recs:
            rec.breakdown = {**rec.breakdown, "scoring_source": source}
        return recs

    async def _build_fallback_map_if_needed(
        self,
        llm_data: dict,
        event: Event,
        candidates: List[CandidateMatch],
    ) -> dict[str, ParticipantRecommendation]:
        returned_ids = {
            r.get("participant_id")
            for r in llm_data.get("recommendations", [])
            if r.get("participant_id")
        }
        if all(c.participant_id in returned_ids for c in candidates):
            return {}
        fallback_recs = await self.fallback.generate_recommendations(event, candidates)
        return {r.participant_id: r for r in fallback_recs}

    def _map_llm_response(
        self,
        llm_data: dict,
        candidates: List[CandidateMatch],
        fallback_map: Optional[dict[str, ParticipantRecommendation]] = None,
    ) -> List[ParticipantRecommendation]:
        recs_map = {
            r.get("participant_id"): r
            for r in llm_data.get("recommendations", [])
        }

        results: List[ParticipantRecommendation] = []
        for c in candidates:
            llm_rec = recs_map.get(c.participant_id)
            if llm_rec:
                score = int(min(100, max(0, llm_rec.get("score", 70))))
                reasoning = llm_rec.get("reasoning", "")
            elif fallback_map and c.participant_id in fallback_map:
                fb = fallback_map[c.participant_id]
                score = fb.score
                reasoning = fb.reasoning
            else:
                score = 70
                reasoning = "מומלץ על סמך התאמה כללית"

            results.append(
                ParticipantRecommendation(
                    participant_id=c.participant_id,
                    participant_name=c.participant_name,
                    phone=c.phone,
                    city=c.city,
                    group_type=c.group_type,
                    score=score,
                    reasoning=reasoning,
                    breakdown=c.breakdown
                )
            )

        return sorted(results, key=lambda r: r.score, reverse=True)
