from app.workflows.base import BaseWorkflow
from app.workflows.models import WorkflowResult

from app.tools.router import execute


class CurrentAffairsWorkflow(BaseWorkflow):

    def __init__(self):
        super().__init__("current_affairs")

    async def execute(
        self,
        message: str,
        **kwargs
    ) -> WorkflowResult:

        result = await execute(
            "current_affairs",
            topic=message
        )

        return WorkflowResult(
            success=True,
            workflow=self.name,
            output=result
        )
