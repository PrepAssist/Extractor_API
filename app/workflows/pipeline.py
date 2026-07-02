from app.workflows.manager import workflow_manager


async def execute(

    message,

    **kwargs

):

    return await workflow_manager.execute(

        message,

        **kwargs

    )
