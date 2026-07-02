from app.tools.base import BaseTool
from app.tools.models import ToolResult
from app.services.llm_service import llm_service
from app.services.models import GenerationRequest


class NotesTool(BaseTool):

    def __init__(self):
        super().__init__("notes")

    async def execute(self, topic: str) -> ToolResult:

        result = await llm_service.generate(
            GenerationRequest(
                prompt=f"Create concise revision notes for:\n\n{topic}"
            )
        )

        return ToolResult(
            success=True,
            tool=self.name,
            output=result.text
        )
