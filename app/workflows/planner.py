from app.workflows.base import BaseWorkflow

from app.workflows.models import WorkflowResult

from app.tools.router import execute


class PlannerWorkflow(BaseWorkflow):

    def __init__(self):

        super().__init__("planner")


    async def execute(

        self,

        message,

        **kwargs

    ):

        result = await execute(

            "planner",

            goal=message

        )

        return WorkflowResult(

            success=True,

            workflow=self.name,

            output=result

        )
