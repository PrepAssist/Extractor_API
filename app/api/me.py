from fastapi import APIRouter
from fastapi import Depends

from app.auth.dependencies import get_current_user

router = APIRouter()


@router.get("/me")
async def me(

    user=Depends(get_current_user)

):

    return user
