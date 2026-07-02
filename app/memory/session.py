from typing import Dict

from app.memory.short_term import ShortTermMemory


_sessions: Dict[str, ShortTermMemory] = {}


def get_session(session_id: str):

    if session_id not in _sessions:

        _sessions[session_id] = ShortTermMemory()

    return _sessions[session_id]
