from app.tools.base import BaseTool

from app.tools.models import ToolResult

from app.services.llm_service import llm_service

from app.services.models import GenerationRequest


class SummarizerTool(BaseTool):

    def __init__(self):

        super().__init__("summary")

    async def execute(

        self,

        text

    ) -> ToolResult:

        result = await llm_service.generate(

            GenerationRequest(

                prompt=f"Summarize\n\n{text}"

            )

        )

        return ToolResult(

            success=True,

            tool=self.name,

            output=result.text

        )
