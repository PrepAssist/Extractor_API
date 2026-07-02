from app.tools.base import BaseTool

from app.tools.models import ToolResult

from app.services.llm_service import llm_service

from app.services.models import GenerationRequest


class QuizTool(BaseTool):

    def __init__(self):

        super().__init__("quiz")

    async def execute(

        self,

        topic

    ) -> ToolResult:

        result = await llm_service.generate(

            GenerationRequest(

                prompt=f"Generate 10 UPSC MCQs on {topic}"

            )

        )

        return ToolResult(

            success=True,

            tool=self.name,

            output=result.text

        )
