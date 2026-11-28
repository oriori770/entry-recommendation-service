from typing import List, Dict, Optional
from bson import ObjectId
from app.models.participant import Participant
from app.models.event import Event
from app.models.entry import Entry
from app.models.stats import ParticipantStats
from app.classification.service import EventClassificationService
from app.profiles.engine import ProfileEngine


class BackfillService:
    """
    Processes historical entry scans in chronological order to build
    accurate cumulative behavioral stats for participants.
    """

    def __init__(self, classification_service: EventClassificationService, db=None):
        self.classification_service = classification_service
        self.db = db

    async def replay_participant_entries(
        self,
        participant: Participant,
        entries: List[Entry],
        events_by_id: Dict[str, Event],
        group_id: Optional[str] = None
    ) -> Participant:
        """
        Replays sorted historical entries for a single participant.
        """
        sorted_entries = sorted(entries, key=lambda e: e.entryTime)

        for entry in sorted_entries:
            event = events_by_id.get(str(entry.eventId))
            if not event:
                continue

            if not event.category:
                res = await self.classification_service.get_or_classify_event(event, group_id=group_id)
                event.category = res.category_key

            update_op = ProfileEngine.build_atomic_entry_update(participant, event, entry)
            ProfileEngine.apply_update_in_memory(participant, update_op)

        return participant

    async def recompute_participant(
        self,
        participant_id: str,
        group_id: Optional[str] = None
    ) -> Optional[Participant]:
        """
        Resets and recomputes behavioral stats for a single participant from MongoDB entries.
        Returns None if the participant does not exist.
        """
        if self.db is None or not ObjectId.is_valid(participant_id):
            return None

        p_oid = ObjectId(participant_id)
        p_doc = await self.db["participants"].find_one({"_id": p_oid})
        if not p_doc:
            return None

        participant = Participant.model_validate(p_doc)
        participant.stats = ParticipantStats()

        entries_cursor = self.db["entries"].find({"participantId": p_oid}).sort("entryTime", 1)
        p_entries: List[Entry] = []
        event_ids = set()
        async for doc in entries_cursor:
            entry = Entry.model_validate(doc)
            p_entries.append(entry)
            event_ids.add(entry.eventId)

        events_by_id: Dict[str, Event] = {}
        if event_ids:
            events_cursor = self.db["events"].find({"_id": {"$in": list(event_ids)}})
            async for ev_doc in events_cursor:
                ev = Event.model_validate(ev_doc)
                if not ev.category or not ev.time_bucket:
                    await self.classification_service.get_or_classify_event(ev, group_id=group_id)
                events_by_id[str(ev.id)] = ev

        updated_p = await self.replay_participant_entries(
            participant, p_entries, events_by_id, group_id=group_id
        )

        await self.db["participants"].update_one(
            {"_id": updated_p.id},
            {"$set": {"stats": updated_p.stats.model_dump()}}
        )
        return updated_p

    async def backfill_all_participants(self, group_id: Optional[str] = None) -> int:
        """
        Replays all entries in the MongoDB database and updates participant stats.
        """
        if self.db is None:
            return 0

        # 1. Fetch all events and classify them if needed
        events_cursor = self.db["events"].find({})
        events_by_id: Dict[str, Event] = {}
        async for doc in events_cursor:
            ev = Event.model_validate(doc)
            if not ev.category or not ev.time_bucket:
                await self.classification_service.get_or_classify_event(ev, group_id=group_id)
            events_by_id[str(ev.id)] = ev

        # 2. Fetch all entries grouped by participant
        entries_cursor = self.db["entries"].find({}).sort("entryTime", 1)
        entries_by_participant: Dict[str, List[Entry]] = {}
        async for doc in entries_cursor:
            entry = Entry.model_validate(doc)
            p_id = str(entry.participantId)
            entries_by_participant.setdefault(p_id, []).append(entry)

        # 3. Process all participants (including resetting those with 0 entries)
        updated_count = 0
        participants_cursor = self.db["participants"].find({})
        async for p_doc in participants_cursor:
            participant = Participant.model_validate(p_doc)
            participant.stats = ParticipantStats()
            p_entries = entries_by_participant.get(str(participant.id), [])

            updated_p = await self.replay_participant_entries(
                participant, p_entries, events_by_id, group_id=group_id
            )

            await self.db["participants"].update_one(
                {"_id": updated_p.id},
                {"$set": {"stats": updated_p.stats.model_dump()}}
            )
            updated_count += 1

        return updated_count
