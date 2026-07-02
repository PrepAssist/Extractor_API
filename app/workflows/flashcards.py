from app.workflows.base import BaseWorkflow

from app.workflows.models import WorkflowResult

from app.tools.router import execute


class FlashcardWorkflow(BaseWorkflow):

    def __init__(self):

        super().__init__("flashcards")


    async def execute(

        self,

        message,

        **kwargs

    ):

        result = await execute(

            "flashcards",

            topic=message

        )

        return WorkflowResult(

            success=True,

            workflow=self.name,

            output=result

        )
