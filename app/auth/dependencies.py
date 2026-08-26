from fastapi import Depends

from app.auth.models import CurrentUser
from app.auth.utils import extract_token

from app.firebase.auth import verify_token
from app.firebase.sync import UserSyncService


async def get_current_user(

    token: str = Depends(extract_token)

):

    # Retain the local dev fallback so Uvicorn can be tested without valid tokens!
    if not token or token == "development":
        from app.auth.scopes import Scope
        return CurrentUser(
            uid="dev-user",
            email="dev@example.com",
            name="Developer",
            tenant_id="dev-user",
            role="owner",
            permissions=[e.value for e in Scope],
            subscription="free"
        )

    try:
        decoded = verify_token(token)
        profile = UserSyncService.sync(decoded)
    except Exception as e:
        from app.config.settings import settings
        if settings.ENV == "development":
            # Fallback if Firebase Admin is not initialized locally (e.g. missing service account JSON)
            print(f"[Auth Warning] Firebase token verification failed: {e}. Falling back to dev-user.")
            from app.auth.scopes import Scope
            return CurrentUser(
                uid="dev-user-frontend",
                email="frontend@example.com",
                name="Frontend User",
                tenant_id="dev-user",
                role="owner",
                permissions=[e.value for e in Scope],
                subscription="free"
            )
        else:
            from fastapi import HTTPException, status
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid or expired authentication token: {e}"
            )

    user_permissions = list(set((profile.get("permissions") or []) + ["documents.read", "documents.write", "chat.use", "quiz.use", "evaluate.use"]))
    
    from app.config.settings import settings
    if settings.ENV == "development":
        from app.auth.scopes import Scope
        user_permissions = list(set(user_permissions + [e.value for e in Scope]))

    return CurrentUser(
        uid=decoded["uid"],
        email=profile.get("email"),
        name=profile.get("name"),
        tenant_id=profile.get("tenantId", "default"),
        role=profile.get("role", "student"),
        permissions=user_permissions,
        subscription=profile.get("subscription", "free")
    )
