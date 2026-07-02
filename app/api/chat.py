from fastapi import APIRouter
from pydantic import BaseModel

from app.agents.supervisor import Supervisor

router = APIRouter(tags=["Chat"])

supervisor = Supervisor()


class ChatRequest(BaseModel):

    question: str

    tenant_id: str

    user_id: str

    session_id: str


@router.post("/chat")
async def chat(

    body: ChatRequest

):

    result = await supervisor.execute(

        question=body.question,

        tenant_id=body.tenant_id,

        user_id=body.user_id,

        session_id=body.session_id

    )

    return result
