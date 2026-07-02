from app.tools.base import BaseTool
from app.tools.models import ToolResult
from app.services.llm_service import llm_service
from app.services.models import GenerationRequest


class PlannerTool(BaseTool):

    def __init__(self):
        super().__init__("planner")

    async def execute(self, goal: str) -> ToolResult:

        result = await llm_service.generate(
            GenerationRequest(
                prompt=f"Create a study plan for:\n\n{goal}"
            )
        )

        return ToolResult(
            success=True,
            tool=self.name,
            output=result.text
        )
