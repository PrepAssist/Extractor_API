from enum import Enum


class Scope(str, Enum):

    DOCUMENT_READ = "documents.read"
    DOCUMENT_WRITE = "documents.write"
    CHAT_USE = "chat.use"
    QUIZ_USE = "quiz.use"
    NOTES_USE = "notes.use"
    FLASHCARD_USE = "flashcards.use"
    SUMMARY_USE = "summary.use"
    EVALUATE_USE = "evaluate.use"
    ADMIN = "admin"
    USERS_MANAGE = "users.manage"
    SETTINGS = "settings.manage"
