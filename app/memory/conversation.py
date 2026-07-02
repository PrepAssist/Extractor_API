import uuid

from datetime import datetime

from app.memory.models import MemoryItem

from app.memory.session import get_session


def add_message(

    session_id,

    user_id,

    role,

    text

):

    memory = get_session(session_id)

    memory.add(

        MemoryItem(

            id=str(uuid.uuid4()),

            user_id=user_id,

            session_id=session_id,

            role=role,

            content=text,

            created_at=datetime.utcnow()

        )

    )


def history(session_id):

    return get_session(session_id).get()
