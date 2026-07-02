from fastapi import HTTPException
from app.auth.policies import ROLE_PERMISSIONS


class RBAC:

    @staticmethod
    def has_permission(user, permission):
        permissions = ROLE_PERMISSIONS.get(user.role, [])
        return permission in permissions

    @staticmethod
    def require_permission(user, permission):
        if not RBAC.has_permission(user, permission):
            raise HTTPException(
                status_code=403,
                detail="Permission denied"
            )
