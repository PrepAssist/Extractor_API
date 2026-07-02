from app.agents.base.agent import BaseAgent
from app.agents.base.context import AgentContext
from app.agents.base.response import AgentResponse

from app.services.llm_service import llm_service
from app.services.models import GenerationRequest


class FlashcardAgent(BaseAgent):

    def __init__(self):
        super().__init__("flashcard")

    async def execute(
        self,
        context: AgentContext
    ) -> AgentResponse:

        prompt = f"""
Generate flashcards.

Topic

{context.question}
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
