from app.workflows.base import BaseWorkflow

from app.workflows.models import WorkflowResult

from app.tools.router import execute


class NotesWorkflow(BaseWorkflow):

    def __init__(self):

        super().__init__("notes")


    async def execute(

        self,

        message,

        **kwargs

    ):

        result = await execute(

            "notes",

            topic=message

        )

        return WorkflowResult(

            success=True,

            workflow=self.name,

            output=result

        )
