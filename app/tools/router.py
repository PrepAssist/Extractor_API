from app.tools.registry import registry


async def execute(

    tool_name,

    **kwargs

):

    tool = registry.get(tool_name)

    return await tool.execute(**kwargs)
