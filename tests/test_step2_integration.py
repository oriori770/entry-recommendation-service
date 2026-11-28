from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from unittest.mock import patch
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from app.main import app


class FakeCursor:
    def __init__(self, docs: List[Dict[str, Any]]):
        self._docs = list(docs)

    def sort(self, field: str, direction: int = 1):
        self._docs.sort(key=lambda d: d.get(field), reverse=(direction < 0))
        return self

    def __aiter__(self):
        self._iter = iter(self._docs)
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration


class FakeCollection:
    def __init__(self, docs: Optional[List[Dict[str, Any]]] = None):
        self.docs: List[Dict[str, Any]] = docs or []

    @staticmethod
    def _matches(doc: Dict[str, Any], query: Dict[str, Any]) -> bool:
        for k, v in query.items():
            val = doc.get(k)
            if isinstance(v, dict):
                if "$ne" in v and val == v["$ne"]:
                    return False
                if "$in" in v and val not in v["$in"]:
                    return False
                if "$nin" in v and val in v["$nin"]:
                    return False
            elif val != v:
                return False
        return True

    def find(self, query: Dict[str, Any], projection: Optional[Dict[str, int]] = None):
        matched = [d for d in self.docs if self._matches(d, query)]
        return FakeCursor(matched)

    async def find_one(self, query: Dict[str, Any]):
        for d in self.docs:
            if self._matches(d, query):
                return d
        return None

    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False):
        doc = await self.find_one(query)
        if not doc:
            if not upsert:
                return
            doc = dict(query)
            self.docs.append(doc)
        for path, inc_val in update.get("$inc", {}).items():
            parts = path.split(".")
            cur = doc
            for part in parts[:-1]:
                cur = cur.setdefault(part, {})
            cur[parts[-1]] = cur.get(parts[-1], 0) + inc_val
        for path, set_val in update.get("$set", {}).items():
            parts = path.split(".")
            cur = doc
            for part in parts[:-1]:
                cur = cur.setdefault(part, {})
            cur[parts[-1]] = set_val

    async def insert_one(self, doc: Dict[str, Any]):
        self.docs.append(dict(doc))

    async def find_one_and_update(self, query: Dict[str, Any], update: Dict[str, Any]):
        doc = await self.find_one(query)
        if not doc:
            return None
        await self.update_one({"_id": doc["_id"]}, update)
        return doc


class FakeDB(dict):
    pass


client = TestClient(app)


def test_process_entry_scan_updates_stats_and_is_idempotent(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "INTERNAL_SERVICE_SECRET", "svc-secret")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")

    p_id = ObjectId()
    ev_id = ObjectId()
    entry_id = ObjectId()

    fake_db = FakeDB({
        "participants": FakeCollection([{
            "_id": p_id,
            "name": "דוד",
            "family": "לוי",
            "phone": "0501112222",
            "groupType": "דירה + תכניות",
            "isApproved": True,
        }]),
        "events": FakeCollection([{
            "_id": ev_id,
            "name": "טורניר קט-רגל",
            "date": datetime(2026, 10, 5, 16, 0, 0, tzinfo=timezone.utc),  # 19:00 IDT -> evening
            "isActive": True,
        }]),
        "entries": FakeCollection([{
            "_id": entry_id,
            "participantId": p_id,
            "eventId": ev_id,
            "entryTime": datetime(2026, 10, 5, 16, 5, 0, tzinfo=timezone.utc),
            "method": "barcode",
        }]),
        "tenant_configs": FakeCollection([]),
    })

    with patch("app.routers.profiles.get_database", return_value=fake_db):
        res1 = client.post(
            "/api/profiles/entries",
            headers={"X-Service-Secret": "svc-secret"},
            json={
                "entry_id": str(entry_id),
                "participant_id": str(p_id),
                "event_id": str(ev_id),
                "entry_time": "2026-10-05T16:05:00Z",
            },
        )
        assert res1.status_code == 200
        assert res1.json()["status"] == "updated"
        assert res1.json()["category"] == "football"
        assert res1.json()["time_bucket"] == "evening_17_21"

        p_doc = fake_db["participants"].docs[0]
        assert p_doc["stats"]["total_attendances"] == 1
        assert p_doc["stats"]["categories"]["football"] == 1
        assert p_doc["stats"]["time_buckets"]["evening_17_21"] == 1

        # Second call with same entry_id should be idempotent (no double increment)
        res2 = client.post(
            "/api/profiles/entries",
            headers={"X-Service-Secret": "svc-secret"},
            json={
                "entry_id": str(entry_id),
                "participant_id": str(p_id),
                "event_id": str(ev_id),
            },
        )
        assert res2.status_code == 200
        assert res2.json()["status"] == "already_processed"
        assert p_doc["stats"]["total_attendances"] == 1


def test_recompute_participant_resets_when_no_entries(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "INTERNAL_SERVICE_SECRET", "svc-secret")

    p_id = ObjectId()
    fake_db = FakeDB({
        "participants": FakeCollection([{
            "_id": p_id,
            "name": "משה",
            "family": "כהן",
            "phone": "0503334444",
            "groupType": "נשים",
            "isApproved": True,
            "stats": {"total_attendances": 5, "categories": {"football": 5}},
        }]),
        "events": FakeCollection([]),
        "entries": FakeCollection([]),
        "tenant_configs": FakeCollection([]),
    })

    with patch("app.routers.profiles.get_database", return_value=fake_db):
        res = client.post(
            f"/api/profiles/participants/{p_id}/recompute",
            headers={"X-Service-Secret": "svc-secret"},
        )
        assert res.status_code == 200
        assert res.json()["total_attendances"] == 0
        assert fake_db["participants"].docs[0]["stats"]["total_attendances"] == 0


def test_classify_event_endpoint_persists_category_and_time_bucket(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "INTERNAL_SERVICE_SECRET", "svc-secret")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")

    ev_id = ObjectId()
    fake_db = FakeDB({
        "events": FakeCollection([{
            "_id": ev_id,
            "name": "התוועדות חסידית",
            "date": datetime(2026, 12, 10, 18, 0, 0, tzinfo=timezone.utc),  # 20:00 IST -> evening
            "isActive": True,
        }]),
        "tenant_configs": FakeCollection([]),
    })

    with patch("app.routers.events.get_database", return_value=fake_db):
        res = client.post(
            f"/api/events/{ev_id}/classify",
            headers={"X-Service-Secret": "svc-secret"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["category_key"] == "farbrengen"
        assert body["time_bucket"] == "evening_17_21"
        assert fake_db["events"].docs[0]["category"] == "farbrengen"
        assert fake_db["events"].docs[0]["time_bucket"] == "evening_17_21"


def test_recommendations_exclude_already_checked_in_participants(monkeypatch):
    from app.config import settings
    from tests.test_recommendation_flow import generate_test_jwt
    monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")

    ev_id = ObjectId()
    checked_in_p = ObjectId()
    not_checked_in_p = ObjectId()

    fake_db = FakeDB({
        "events": FakeCollection([{
            "_id": ev_id,
            "name": "טורניר כדורגל",
            "date": datetime(2026, 10, 5, 16, 0, 0, tzinfo=timezone.utc),
            "category": "football",
            "time_bucket": "evening_17_21",
            "isActive": True,
        }]),
        "participants": FakeCollection([
            {
                "_id": checked_in_p,
                "name": "כבר",
                "family": "נכנס",
                "phone": "0500000001",
                "groupType": "temimim",
                "isApproved": True,
                "stats": {"categories": {"football": 20}, "total_attendances": 20},
            },
            {
                "_id": not_checked_in_p,
                "name": "עדיין",
                "family": "לא נכנס",
                "phone": "0500000002",
                "groupType": "temimim",
                "isApproved": True,
                "stats": {"categories": {"football": 5}, "total_attendances": 5},
            },
        ]),
        "entries": FakeCollection([{
            "_id": ObjectId(),
            "participantId": checked_in_p,
            "eventId": ev_id,
            "entryTime": datetime(2026, 10, 5, 16, 1, 0, tzinfo=timezone.utc),
        }]),
        "tenant_configs": FakeCollection([]),
    })

    token = generate_test_jwt()
    with patch("app.routers.recommendations.get_database", return_value=fake_db):
        res_excluded = client.post(
            f"/api/recommendations/events/{ev_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_excluded.status_code == 200
        ids_excluded = [r["participant_id"] for r in res_excluded.json()]
        assert str(not_checked_in_p) in ids_excluded
        assert str(checked_in_p) not in ids_excluded

        res_included = client.post(
            f"/api/recommendations/events/{ev_id}?exclude_checked_in=false",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_included.status_code == 200
        ids_included = [r["participant_id"] for r in res_included.json()]
        assert str(checked_in_p) in ids_included


def test_default_tenant_config_loaded_from_db(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")

    fake_db = FakeDB({
        "tenant_configs": FakeCollection([{
            "group_id": "default",
            "display_name": "ארגון תשרי (ברירת מחדל)",
            "categories": [
                {
                    "key": "conference",
                    "display_name": "כנס / מעמד",
                    "description": "כנסים וכינוסים",
                    "is_active": True,
                },
                {
                    "key": "inactive_cat",
                    "display_name": "לא פעיל",
                    "description": "מושבת",
                    "is_active": False,
                },
            ],
        }])
    })

    with patch("app.routers.tenants.get_database", return_value=fake_db):
        res_cats = client.get("/api/tenants/default/categories")
        assert res_cats.status_code == 200
        keys = [c["key"] for c in res_cats.json()]
        assert keys == ["conference"]
