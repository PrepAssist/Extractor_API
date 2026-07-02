from fastapi import APIRouter

router = APIRouter()


@router.get("/system/health")

async def system_health():

    return {

        "status": "healthy"

    }
