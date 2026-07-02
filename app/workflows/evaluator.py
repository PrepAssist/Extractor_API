from app.workflows.base import BaseWorkflow

from app.workflows.models import WorkflowResult


class EvaluatorWorkflow(BaseWorkflow):

    def __init__(self):

        super().__init__("evaluation")


    async def execute(self, **kwargs):

        return WorkflowResult(

            success=True,

            workflow=self.name,

            output="Evaluation workflow placeholder"

        )
