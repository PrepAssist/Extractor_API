from app.agents.base.context import AgentContext

from app.agents.router.classifier import classify

from app.agents.router.dispatcher import dispatch


async def process(

    context: AgentContext

):

    route = classify(

        context.question

    )

    context.namespace = route.namespace

    agent = dispatch(

        route.agent.value

    )

    return await agent.execute(context)
