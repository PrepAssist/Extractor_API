import time

from app.agents.base.context import AgentContext
from app.agents.base.response import AgentResponse
from app.agents.router.pipeline import process
from app.memory import memory_manager


class Supervisor:

    async def execute(

        self,

        question: str,

        tenant_id: str,

        user_id: str,

        session_id: str,

        namespace: str = "default"

    ) -> AgentResponse:

        start = time.perf_counter()

        context = AgentContext(

            tenant_id=tenant_id,

            user_id=user_id,

            session_id=session_id,

            namespace=namespace,

            question=question

        )

        memory_manager.add_user_message(
            session_id,
            user_id,
            question
        )

        response = await process(context)

        memory_manager.add_assistant_message(
            session_id,
            user_id,
            response.answer
        )

        response.execution_time = (

            time.perf_counter() - start

        )

        return response
