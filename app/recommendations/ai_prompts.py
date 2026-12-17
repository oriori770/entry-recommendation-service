import json
from typing import List
from app.models.event import Event
from .scoring_config import CandidateMatch

def build_scorer_system_prompt() -> str:
    return """You are an expert community engagement and attendance analytics assistant.
Your task is to rank recommended candidates for an event and provide a concise, factual explanation in Hebrew (one short sentence, at most ~15 words) for EVERY candidate in the input list.

STRICT GROUNDING & COMPLETENESS RULES (No Hallucinations, No Omissions):
1. You MUST include an entry in "recommendations" for EVERY SINGLE participant_id provided in the Candidates list. Do NOT omit, skip, or truncate any candidate.
2. The reasoning MUST be strictly grounded in the provided factual metrics (category attendance counts, diurnal time slot patterns, streak, punctuality).
3. Do NOT invent hobbies, interests, or attendance history that are not present in the data.
4. The compatibility score must be an integer between 0 and 100.
5. The reasoning text must be written in natural Hebrew in feminine form (referring to each candidate as "המשתתפת", e.g., "השתתפה", "הגיעה בזמן").

Output strictly valid JSON with the following structure:
{
  "recommendations": [
    {
      "participant_id": "<id>",
      "score": 95,
      "reasoning": "<Hebrew factual reasoning in feminine form based strictly on metrics>"
    }
  ]
}
"""

def build_scorer_user_prompt(event: Event, candidates: List[CandidateMatch]) -> str:
    candidates_data = [
        {
            "participant_id": c.participant_id,
            "raw_score": c.total_score,
            "metrics": c.breakdown
        }
        for c in candidates
    ]

    event_data = {
        "name": event.name,
        "category": event.category or "general",
        "date": event.date.strftime("%Y-%m-%d %H:%M"),
        "time_bucket": event.time_bucket
    }

    # Compact JSON (no indentation) keeps the prompt short: local models pay for every
    # prompt token, and indentation alone roughly doubled the candidate block size.
    compact = {"ensure_ascii": False, "separators": (",", ":")}
    return f"Target Event:\n{json.dumps(event_data, **compact)}\n\nCandidates:\n{json.dumps(candidates_data, **compact)}"
