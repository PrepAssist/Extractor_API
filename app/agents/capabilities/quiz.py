from app.agents.base.agent import BaseAgent
from app.agents.base.context import AgentContext
from app.agents.base.response import AgentResponse

from app.services.llm_service import llm_service
from app.services.models import GenerationRequest


class QuizAgent(BaseAgent):

    def __init__(self):
        super().__init__("quiz")

    async def execute(
        self,
        context: AgentContext
    ) -> AgentResponse:

        prompt = f"""
Create 10 UPSC MCQs.

Topic

{context.question}

Return JSON.
"""

        result = await llm_service.generate(
            GenerationRequest(
                prompt=prompt
            )
        )

        return AgentResponse(
            success=True,
            answer=result.text,
            agent_name=self.name
        )
