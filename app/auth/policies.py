from app.auth.roles import Role
from app.auth.scopes import Scope

ROLE_PERMISSIONS = {
    Role.OWNER: [
        Scope.DOCUMENT_READ,
        Scope.DOCUMENT_WRITE,
        Scope.CHAT_USE,
        Scope.QUIZ_USE,
        Scope.NOTES_USE,
        Scope.FLASHCARD_USE,
        Scope.SUMMARY_USE,
        Scope.USERS_MANAGE,
        Scope.SETTINGS,
        Scope.ADMIN
    ],
    Role.ADMIN: [
        Scope.DOCUMENT_READ,
        Scope.DOCUMENT_WRITE,
        Scope.CHAT_USE,
        Scope.QUIZ_USE,
        Scope.NOTES_USE,
        Scope.FLASHCARD_USE,
        Scope.SUMMARY_USE,
        Scope.ADMIN
    ],
    Role.EDITOR: [
        Scope.DOCUMENT_READ,
        Scope.DOCUMENT_WRITE,
        Scope.CHAT_USE
    ],
    Role.VIEWER: [
        Scope.DOCUMENT_READ
    ]
}
