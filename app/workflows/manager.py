from app.workflows.registry import registry

from app.workflows.router import detect_workflow


class WorkflowManager:

    async def execute(

        self,

        message,

        **kwargs

    ):

        workflow = detect_workflow(message)

        executor = registry.get(workflow.value)

        return await executor.execute(

            message=message,

            **kwargs

        )


workflow_manager = WorkflowManager()
