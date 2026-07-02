from app.agents.base.agent import BaseAgent
from app.agents.base.context import AgentContext
from app.agents.base.response import AgentResponse


class CitationAgent(BaseAgent):

    def __init__(self):
        super().__init__("citation")

    async def execute(
        self,
        context: AgentContext
    ) -> AgentResponse:

        return AgentResponse(
            success=True,
            answer="Citation service placeholder.",
            agent_name=self.name
        )
