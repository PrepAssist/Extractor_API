from app.tools.base import BaseTool

from app.tools.models import ToolResult


class CalculatorTool(BaseTool):

    def __init__(self):

        super().__init__("calculator")

    async def execute(

        self,

        expression

    ) -> ToolResult:

        # Production note: Replace eval() with a safe expression parser before release. eval() is acceptable only as a temporary placeholder during development.
        value = eval(expression)

        return ToolResult(

            success=True,

            tool=self.name,

            output=value

        )
