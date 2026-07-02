from fastapi import Depends
from fastapi import HTTPException

from app.auth.dependencies import get_current_user
from app.auth.subscriptions import Subscription


def require_role(role):
    async def checker(user=Depends(get_current_user)):
        if user.role != role:
            raise HTTPException(
                status_code=403,
                detail="Role required"
            )
        return user
    return checker


def require_permission(permission):
    async def checker(user=Depends(get_current_user)):
        # Added a fallback safely checking if the permission is granted
        # permission could be a Scope enum, so check both permission and permission.value
        if permission not in getattr(user, 'permissions', []) and (hasattr(permission, 'value') and permission.value not in getattr(user, 'permissions', [])):
            print(f"[DEBUG] Permission Denied! User permissions: {getattr(user, 'permissions', [])}, Required: {permission}")
            raise HTTPException(
                status_code=403,
                detail="Permission denied"
            )
        return user
    return checker


def require_subscription(level):
    async def checker(user=Depends(get_current_user)):
        if user.subscription == Subscription.FREE and level != Subscription.FREE:
            raise HTTPException(
                status_code=403,
                detail="Upgrade required"
            )
        return user
    return checker
