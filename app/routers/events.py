from typing import Optional
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from app.auth import verify_service_or_admin
from app.classification.factory import get_event_classifier
from app.classification.service import EventClassificationService
from app.database import get_database
from app.models.event import Event

router = APIRouter(prefix="/api/events", tags=["Events"])


class EventClassifyResponse(BaseModel):
    event_id: str
    category_key: str
    display_name: Optional[str] = None
    time_bucket: str
    confidence: float
    reasoning: str


@router.post("/{event_id}/classify", response_model=EventClassifyResponse)
async def classify_event_endpoint(
    event_id: str,
    force: bool = Query(default=False),
    group_id: Optional[str] = Query(default=None),
    _auth=Depends(verify_service_or_admin),
):
    if not ObjectId.is_valid(event_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid event_id")

    db = get_database()
    ev_doc = await db["events"].find_one({"_id": ObjectId(event_id)})
    if not ev_doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")

    event = Event.model_validate(ev_doc)
    class_service = EventClassificationService(classifier=get_event_classifier(), db=db)
    result = await class_service.get_or_classify_event(event, group_id=group_id, force=force)

    return EventClassifyResponse(
        event_id=event_id,
        category_key=result.category_key,
        display_name=result.display_name,
        time_bucket=event.time_bucket or "other",
        confidence=result.confidence,
        reasoning=result.reasoning,
    )
