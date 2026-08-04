from fastapi import APIRouter

from pydantic import BaseModel

from app.agents.supervisor import Supervisor

supervisor = Supervisor()


router = APIRouter()

class Question(BaseModel):

    question: str


@router.post("/ask")
async def ask_ai(body: Question):

    result = await supervisor.execute(
        question=body.question,
        tenant_id="demo",
        user_id="demo",
        session_id="demo",
        namespace="default"
    )

    return result.model_dump() if hasattr(result, "model_dump") else result.dict()
