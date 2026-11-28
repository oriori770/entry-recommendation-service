from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import get_database, close_database
from app.routers import health, recommendations, tenants, profiles, events

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize MongoDB connection
    get_database()
    yield
    # Shutdown: Close MongoDB connection
    await close_database()

app = FastAPI(
    title="Entry Recommendation Service",
    description="Multi-Tenant Behavioral Recommendations & Smart Retrieval for Events",
    version="1.0.0",
    lifespan=lifespan
)

# CORS Middleware
_cors_raw = settings.CORS_ORIGINS.strip()
_allow_origins = ["*"] if _cors_raw == "*" else [o.strip() for o in _cors_raw.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allow_origins,
    allow_credentials=_cors_raw != "*",
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Routers
app.include_router(health.router)
app.include_router(recommendations.router)
app.include_router(tenants.router)
app.include_router(profiles.router)
app.include_router(events.router)
