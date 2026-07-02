from app.workflows.base import BaseWorkflow

from app.workflows.models import WorkflowResult

from app.indexing.pipeline import start


class DocumentWorkflow(BaseWorkflow):

    def __init__(self):

        super().__init__("document")


    async def execute(

        self,

        file_path,

        **kwargs

    ):

        job = start(file_path)

        return WorkflowResult(

            success=True,

            workflow=self.name,

            output=job

        )
