import os

from google import genai

from app.agents.base.agent import BaseAgent
from app.agents.base.context import AgentContext
from app.agents.base.response import AgentResponse


_client = None


def get_client():
    global _client

    if _client is None:
        _client = genai.Client(
            api_key=os.getenv("GEMINI_API_KEY", "")
        )

    return _client


class ChatAgent(BaseAgent):

    def __init__(self):
        super().__init__("chat")

    async def execute(self, context: AgentContext) -> AgentResponse:

        client = get_client()

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=context.question
        )

        return AgentResponse(
            success=True,
            answer=response.text,
            agent_name=self.name
        )
