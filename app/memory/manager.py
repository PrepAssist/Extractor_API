from app.memory.conversation import (
    add_message,
    history
)

from app.memory.retrieval import (
    build_context
)


class MemoryManager:

    def add_user_message(

        self,

        session_id,

        user_id,

        text

    ):

        add_message(

            session_id,

            user_id,

            "user",

            text

        )

    def add_assistant_message(

        self,

        session_id,

        user_id,

        text

    ):

        add_message(

            session_id,

            user_id,

            "assistant",

            text

        )

    def context(

        self,

        session_id

    ):

        return build_context(session_id)


memory_manager = MemoryManager()
