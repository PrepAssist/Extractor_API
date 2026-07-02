from enum import Enum

from pydantic import BaseModel

from typing import Dict, Any


class ToolType(str, Enum):

    DOCUMENT_SEARCH = "document_search"

    CALCULATOR = "calculator"

    SUMMARY = "summary"

    NOTES = "notes"

    QUIZ = "quiz"

    FLASHCARDS = "flashcards"

    PLANNER = "planner"

    CITATION = "citation"

    CURRENT_AFFAIRS = "current_affairs"


class ToolResult(BaseModel):

    success: bool

    tool: str

    output: Any

    metadata: Dict[str, Any] = {}
