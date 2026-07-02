from abc import ABC, abstractmethod

from app.agents.base.context import AgentContext
from app.agents.base.response import AgentResponse


class BaseAgent(ABC):

    def __init__(self, name: str):

        self.name = name

    @abstractmethod
    async def execute(

        self,

        context: AgentContext

    ) -> AgentResponse:

        pass
