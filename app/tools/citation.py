from app.tools.base import BaseTool

from app.tools.models import ToolResult


class CitationTool(BaseTool):

    def __init__(self):

        super().__init__("citation")

    async def execute(

        self,

        citations

    ) -> ToolResult:

        return ToolResult(

            success=True,

            tool=self.name,

            output=citations

        )
