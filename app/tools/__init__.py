from app.tools.registry import registry

from app.tools.document_search import DocumentSearchTool
from app.tools.calculator import CalculatorTool
from app.tools.quiz import QuizTool
from app.tools.flashcards import FlashcardTool
from app.tools.notes import NotesTool
from app.tools.summarizer import SummarizerTool
from app.tools.planner import PlannerTool
from app.tools.citation import CitationTool
from app.tools.current_affairs import CurrentAffairsTool

registry.register(DocumentSearchTool())
registry.register(CalculatorTool())
registry.register(QuizTool())
registry.register(FlashcardTool())
registry.register(NotesTool())
registry.register(SummarizerTool())
registry.register(PlannerTool())
registry.register(CitationTool())
registry.register(CurrentAffairsTool())

__all__ = ["registry"]
