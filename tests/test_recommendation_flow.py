import pytest
from datetime import datetime
from bson import ObjectId
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from app.main import app
from app.models.event import Event
from app.models.participant import Participant
from app.recommendations.scoring_config import CandidateMatch
from app.recommendations.ai_scorer_port import ParticipantRecommendation
import hmac
import hashlib
import json
import base64

def generate_test_jwt(
    secret: str = "default_secret_for_dev",
    role: str = "admin",
    exp: int | None = None
) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"userId": "admin_123", "role": role}
    if exp is not None:
        payload["exp"] = exp

    h_b64 = base64.urlsafe_b64encode(json.dumps(header).encode()).decode().rstrip("=")
    p_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    signing_input = f"{h_b64}.{p_b64}".encode()
    sig = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    s_b64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")

    return f"{h_b64}.{p_b64}.{s_b64}"

client = TestClient(app)

def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["service"] == "entry-recommendation-service"

def test_tenant_categories_endpoint_unauthenticated_allowed():
    res = client.get("/api/tenants/temimim/categories")
    assert res.status_code == 200
    categories = res.json()
    assert len(categories) > 0
    assert any(c["key"] == "football" for c in categories)

def test_protected_recommendations_rejects_missing_token():
    res = client.post("/api/recommendations/events/507f1f77bcf86cd799439011")
    assert res.status_code == 401
    assert "Missing or invalid Authorization header" in res.json()["detail"]

def test_protected_recommendations_rejects_invalid_token():
    res = client.post(
        "/api/recommendations/events/507f1f77bcf86cd799439011",
        headers={"Authorization": "Bearer invalid.token.signature"}
    )
    assert res.status_code == 401

@pytest.mark.asyncio
async def test_full_recommendation_flow_e2e():
    token = generate_test_jwt()
    event_id = str(ObjectId())

    dummy_recs = [
        ParticipantRecommendation(
            participant_id="p1",
            participant_name="יוסי כהן",
            score=95,
            reasoning="השתתף ב-10 אירועי כדורגל ונמצא ברצף",
            breakdown={"category_attendances": 10}
        )
    ]

    with patch("app.routers.recommendations.RecommendationService.recommend_for_event", new_callable=AsyncMock) as mock_rec:
        mock_rec.return_value = dummy_recs

        res = client.post(
            f"/api/recommendations/events/{event_id}",
            headers={"Authorization": f"Bearer {token}"}
        )

        assert res.status_code == 200
        data = res.json()
        assert len(data) == 1
        assert data[0]["participant_name"] == "יוסי כהן"
        assert data[0]["score"] == 95
        assert "השתתף ב-10 אירועי כדורגל" in data[0]["reasoning"]


def test_expired_jwt_rejected():
    import time
    expired_token = generate_test_jwt(exp=int(time.time()) - 60)
    res = client.post(
        f"/api/recommendations/events/{ObjectId()}",
        headers={"Authorization": f"Bearer {expired_token}"}
    )
    assert res.status_code == 401
    assert "expired" in res.json()["detail"].lower()


def test_invalid_event_id_returns_400():
    token = generate_test_jwt()
    res = client.post(
        "/api/recommendations/events/not-a-valid-objectid",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 400


def test_backfill_requires_admin_or_service_secret(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "INTERNAL_SERVICE_SECRET", "top-secret-service")

    scanner_token = generate_test_jwt(role="scanner")
    res_scanner = client.post(
        "/api/profiles/backfill",
        headers={"Authorization": f"Bearer {scanner_token}"}
    )
    assert res_scanner.status_code == 403

    res_bad_secret = client.post(
        "/api/profiles/backfill",
        headers={"X-Service-Secret": "wrong-secret"}
    )
    assert res_bad_secret.status_code == 401

    with patch("app.routers.tenants.BackfillService.backfill_all_participants", new_callable=AsyncMock) as mock_bf:
        mock_bf.return_value = 3
        res_good_secret = client.post(
            "/api/profiles/backfill",
            headers={"X-Service-Secret": "top-secret-service"}
        )
        assert res_good_secret.status_code == 200
        assert res_good_secret.json()["participants_updated"] == 3
