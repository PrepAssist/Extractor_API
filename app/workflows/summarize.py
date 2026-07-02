from app.workflows.base import BaseWorkflow

from app.workflows.models import WorkflowResult

from app.tools.router import execute


class SummaryWorkflow(BaseWorkflow):

    def __init__(self):

        super().__init__("summary")


    async def execute(

        self,

        message,

        **kwargs

    ):

        result = await execute(

            "summary",

            text=message

        )

        return WorkflowResult(

            success=True,

            workflow=self.name,

            output=result

        )
