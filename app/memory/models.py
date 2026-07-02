from datetime import datetime

from typing import Dict, Any

from pydantic import BaseModel


class MemoryItem(BaseModel):

    id: str

    user_id: str

    session_id: str

    role: str

    content: str

    created_at: datetime

    metadata: Dict[str, Any] = {}
