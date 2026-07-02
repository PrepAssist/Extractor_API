from app.agents.startup import registry


def dispatch(name: str):

    return registry.get(name)

# Later, during startup, you'll register all agents once:

# registry.register(RetrievalAgent())
# registry.register(SummaryAgent())
# registry.register(QuizAgent())
# registry.register(FlashcardAgent())
