from app.workflows.base import BaseWorkflow

from app.workflows.models import WorkflowResult

from app.tools.router import execute


class QuizWorkflow(BaseWorkflow):

    def __init__(self):

        super().__init__("quiz")


    async def execute(

        self,

        message,

        **kwargs

    ):

        result = await execute(

            "quiz",

            topic=message

        )

        return WorkflowResult(

            success=True,

            workflow=self.name,

            output=result

        )
