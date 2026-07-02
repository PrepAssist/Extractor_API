from enum import Enum
from pydantic import BaseModel


class AgentType(str, Enum):

    RETRIEVAL = "retrieval"

    SUMMARY = "summary"

    QUIZ = "quiz"

    FLASHCARD = "flashcard"

    NOTES = "notes"

    COMPARISON = "comparison"

    EXPLAIN = "explain"

    CHAT = "chat"


class RouterResult(BaseModel):

    agent: AgentType

    confidence: float

    reason: str

    namespace: str
