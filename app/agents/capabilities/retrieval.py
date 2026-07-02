from app.agents.base.agent import BaseAgent
from app.agents.base.context import AgentContext
from app.agents.base.response import AgentResponse

from app.retrieval.pipeline import ask


class RetrievalAgent(BaseAgent):

    def __init__(self):
        super().__init__("retrieval")

    async def execute(
        self,
        context: AgentContext
    ) -> AgentResponse:

        answer = ask(
            question=context.question,
            namespace=context.namespace
        )

        return AgentResponse(
            success=True,
            answer=answer,
            agent_name=self.name
        )
