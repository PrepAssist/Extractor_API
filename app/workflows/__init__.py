from app.workflows.registry import registry

from app.workflows.chat import ChatWorkflow
from app.workflows.document_ingestion import DocumentWorkflow
from app.workflows.summarize import SummaryWorkflow
from app.workflows.quiz import QuizWorkflow
from app.workflows.flashcards import FlashcardWorkflow
from app.workflows.notes import NotesWorkflow
from app.workflows.planner import PlannerWorkflow
from app.workflows.current_affairs import CurrentAffairsWorkflow
from app.workflows.evaluator import EvaluatorWorkflow

registry.register(ChatWorkflow())
registry.register(DocumentWorkflow())
registry.register(SummaryWorkflow())
registry.register(QuizWorkflow())
registry.register(FlashcardWorkflow())
registry.register(NotesWorkflow())
registry.register(PlannerWorkflow())
registry.register(CurrentAffairsWorkflow())
registry.register(EvaluatorWorkflow())

__all__ = [
    "registry"
]
