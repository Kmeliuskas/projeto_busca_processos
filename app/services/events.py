import asyncio
from datetime import datetime, timezone
import json


class EventBus:
    """Barramento assíncrono em memória para transmitir eventos ao vivo via SSE."""

    def __init__(self):
        self._subscribers: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def publish(self, event_type: str, data: dict) -> None:
        payload = {
            "event": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    @staticmethod
    def format_sse(payload: dict) -> str:
        event_name = payload.get("event", "message")
        json_str = json.dumps(payload, ensure_ascii=False, default=str)
        return f"event: {event_name}\ndata: {json_str}\n\n"


event_bus = EventBus()
