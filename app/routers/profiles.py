from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from app.auth import verify_service_or_admin
from app.classification.factory import get_event_classifier
from app.classification.service import EventClassificationService
from app.database import get_database
from app.models.entry import Entry
from app.models.event import Event
from app.models.participant import Participant
from app.profiles.backfill import BackfillService
from app.profiles.engine import ProfileEngine

router = APIRouter(prefix="/api/profiles", tags=["Profiles"])


class ProcessEntryRequest(BaseModel):
    entry_id: Optional[str] = None
    participant_id: str
    event_id: str
    entry_time: Optional[datetime] = None


@router.post("/entries")
async def process_entry_scan(
    payload: ProcessEntryRequest,
    _auth=Depends(verify_service_or_admin),
):
    if not ObjectId.is_valid(payload.participant_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid participant_id")
    if not ObjectId.is_valid(payload.event_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid event_id")
    if payload.entry_id is not None and not ObjectId.is_valid(payload.entry_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid entry_id")

    db = get_database()

    p_doc = await db["participants"].find_one({"_id": ObjectId(payload.participant_id)})
    if not p_doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Participant not found")

    ev_doc = await db["events"].find_one({"_id": ObjectId(payload.event_id)})
    if not ev_doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")

    if payload.entry_id is not None:
        entry_oid = ObjectId(payload.entry_id)
        existing_entry = await db["entries"].find_one({"_id": entry_oid})
        if not existing_entry:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found")
        claimed = await db["entries"].find_one_and_update(
            {"_id": entry_oid, "stats_processed": {"$ne": True}},
            {"$set": {"stats_processed": True}},
        )
        if claimed is None:
            return {
                "status": "already_processed",
                "participant_id": payload.participant_id,
                "event_id": payload.event_id,
            }

    participant = Participant.model_validate(p_doc)
    event = Event.model_validate(ev_doc)

    if not event.category or not event.time_bucket:
        class_service = EventClassificationService(classifier=get_event_classifier(), db=db)
        await class_service.get_or_classify_event(event)

    entry = Entry(
        participantId=participant.id,
        eventId=event.id,
        entryTime=payload.entry_time or datetime.now(timezone.utc),
    )
    update_op = ProfileEngine.build_atomic_entry_update(participant, event, entry)
    await db["participants"].update_one({"_id": participant.id}, update_op)

    return {
        "status": "updated",
        "participant_id": payload.participant_id,
        "event_id": payload.event_id,
        "category": event.category,
        "time_bucket": event.time_bucket,
    }


@router.post("/participants/{participant_id}/recompute")
async def recompute_participant_profile(
    participant_id: str,
    _auth=Depends(verify_service_or_admin),
):
    if not ObjectId.is_valid(participant_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid participant_id")

    db = get_database()
    class_service = EventClassificationService(classifier=get_event_classifier(), db=db)
    backfill_service = BackfillService(classification_service=class_service, db=db)

    updated = await backfill_service.recompute_participant(participant_id)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Participant not found")

    return {
        "status": "recomputed",
        "participant_id": participant_id,
        "total_attendances": updated.stats.total_attendances,
    }
