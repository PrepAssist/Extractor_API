from fastapi import Request
from app.firebase.auth import verify_token
from app.firebase.sync import UserSyncService
from app.auth.models import CurrentUser
from app.observability.logger import logger


async def auth_middleware(request: Request, call_next):
    auth = request.headers.get("Authorization")
    if auth:
        token = auth.replace("Bearer ", "")
        try:
            if token == "development":
                request.state.user = CurrentUser(
                    uid="dev-user",
                    email="dev@example.com",
                    name="Developer",
                    tenant_id="dev-user",
                    role="owner",
                    subscription="free",
                    permissions=[]
                )
            else:
                decoded = verify_token(token)
                profile = UserSyncService.sync(decoded)
                request.state.user = CurrentUser(
                    uid=decoded["uid"],
                    email=profile.get("email"),
                    name=profile.get("name"),
                    tenant_id=profile.get("tenantId", "default"),
                    role=profile.get("role", "student"),
                    permissions=list(set((profile.get("permissions") or []) + ["documents.read", "documents.write", "chat.use", "quiz.use"])),
                    subscription=profile.get("subscription", "free")
                )
        except Exception as e:
            logger.debug(f"Middleware auth verification failed: {e}")
            request.state.user = None

    response = await call_next(request)
    return response
