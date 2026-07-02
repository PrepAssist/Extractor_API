from enum import Enum

from pydantic import BaseModel

from typing import Dict, Any


class WorkflowType(str, Enum):

    DOCUMENT = "document"

    CHAT = "chat"

    SUMMARY = "summary"

    QUIZ = "quiz"

    FLASHCARDS = "flashcards"

    NOTES = "notes"

    PLANNER = "planner"

    CURRENT_AFFAIRS = "current_affairs"


class WorkflowResult(BaseModel):

    success: bool

    workflow: str

    output: Any

    metadata: Dict[str, Any] = {}
