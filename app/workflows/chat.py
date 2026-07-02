from app.workflows.base import BaseWorkflow

from app.workflows.models import WorkflowResult

from app.agents.supervisor import Supervisor


class ChatWorkflow(BaseWorkflow):

    def __init__(self):

        super().__init__("chat")

        self.supervisor = Supervisor()


    async def execute(

        self,

        message,

        tenant_id,

        user_id,

        session_id,

        **kwargs

    ):

        result = await self.supervisor.execute(

            question=message,

            tenant_id=tenant_id,

            user_id=user_id,

            session_id=session_id

        )

        return WorkflowResult(

            success=True,

            workflow=self.name,

            output=result

        )
