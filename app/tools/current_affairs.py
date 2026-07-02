from app.tools.base import BaseTool
from app.tools.models import ToolResult


class CurrentAffairsTool(BaseTool):

    def __init__(self):
        super().__init__("current_affairs")

    async def execute(self, topic: str = "") -> ToolResult:

        return ToolResult(
            success=True,
            tool=self.name,
            output="Current affairs provider not connected yet."
        )
