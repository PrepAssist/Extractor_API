from app.workflows.models import WorkflowType


def detect_workflow(message: str):

    text = message.lower()

    if "quiz" in text:

        return WorkflowType.QUIZ

    if "flashcard" in text:

        return WorkflowType.FLASHCARDS

    if "summary" in text:

        return WorkflowType.SUMMARY

    if "note" in text:

        return WorkflowType.NOTES

    return WorkflowType.CHAT

# Later replace this with Gemini classification.
