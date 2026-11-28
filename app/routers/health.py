from fastapi import APIRouter
from app.config import settings
from app.database import get_database

router = APIRouter(tags=["Health"])

@router.get("/health")
async def health_check():
    db_status = "connected"
    try:
        db = get_database()
        await db.command("ping")
    except Exception as e:
        db_status = f"disconnected: {str(e)}"

    provider = settings.LLM_PROVIDER.lower().strip()
    effective_model = settings.LLM_MODEL
    if not effective_model:
        if provider == "gemini":
            effective_model = "gemini-4-hydrogen"
        elif provider in ("ollama", "local"):
            effective_model = "llama3:latest"

    return {
        "status": "ok",
        "service": "entry-recommendation-service",
        "database": db_status,
        "llm_provider": settings.LLM_PROVIDER,
        "llm_model": effective_model,
    }
