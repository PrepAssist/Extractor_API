
from app.agents.base.registry import AgentRegistry
from app.agents.capabilities.chat import ChatAgent

from app.agents.capabilities.retrieval import RetrievalAgent
from app.agents.capabilities.summary import SummaryAgent
from app.agents.capabilities.quiz import QuizAgent
from app.agents.capabilities.flashcards import FlashcardAgent
from app.agents.capabilities.notes import NotesAgent
from app.agents.capabilities.comparison import ComparisonAgent
from app.agents.capabilities.explain import ExplainAgent
from app.agents.capabilities.citation import CitationAgent

registry = AgentRegistry()
registry.register(ChatAgent())

registry.register(RetrievalAgent())
registry.register(SummaryAgent())
registry.register(QuizAgent())
registry.register(FlashcardAgent())
registry.register(NotesAgent())
registry.register(ComparisonAgent())
registry.register(ExplainAgent())
registry.register(CitationAgent())
