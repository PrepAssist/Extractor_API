from abc import ABC, abstractmethod

from app.tools.models import ToolResult


class BaseTool(ABC):

    def __init__(self, name: str):

        self.name = name

    @abstractmethod
    async def execute(self, **kwargs) -> ToolResult:

        pass
