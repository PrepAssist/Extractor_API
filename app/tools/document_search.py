from app.tools.base import BaseTool

from app.tools.models import ToolResult

from app.retrieval.pipeline import ask


class DocumentSearchTool(BaseTool):

    def __init__(self):

        super().__init__("document_search")

    async def execute(

        self,

        question,

        namespace

    ) -> ToolResult:

        answer = ask(

            question=question,

            namespace=namespace

        )

        return ToolResult(

            success=True,

            tool=self.name,

            output=answer

        )
