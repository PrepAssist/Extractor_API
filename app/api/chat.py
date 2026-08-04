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

from typing import List, Dict, Any
import httpx
import os
from app.config.settings import settings

class AgentRequest(BaseModel):
    messages: List[Dict[str, Any]]

@router.post("/agent")
async def ai_mentor_agent(req: AgentRequest):
    system_prompt = """You are the PrepAssist AI Core, an elite, highly qualified Mentor for students preparing for the grueling Indian UPSC Civil Services Examination. 
      Your goal is to guide students precisely. Use structured formatting.
      - STRICTLY format your major headings using Markdown ### (Example: ### Geography Strategy)
      - Make sure to use **bold** text to emphasize crucial terms.
      - Use numbered lists or bullet points to make logic digestible.
      - Never hallucinate data. Be encouraging, highly professional, and strictly accurate."""

    mapped_messages = [{"role": "system", "content": system_prompt}]
    for msg in req.messages:
        role = "assistant" if msg.get("role") in ["model", "assistant"] else "user"
        content = ""
        if "parts" in msg and isinstance(msg["parts"], list) and len(msg["parts"]) > 0:
            if isinstance(msg["parts"][0], dict):
                content = msg["parts"][0].get("text", "")
            else:
                content = str(msg["parts"][0])
        elif "content" in msg:
            content = str(msg.get("content", ""))
        mapped_messages.append({"role": role, "content": content})

    api_key = settings.OPENROUTER_API_KEY or os.environ.get("OPENROUTER_API_KEY")
    async with httpx.AsyncClient() as client:
        resp = await client.post("https://openrouter.ai/api/v1/chat/completions", headers={
            "Authorization": f"Bearer {api_key}"
        }, json={
            "model": "openai/gpt-4o-mini",
            "messages": mapped_messages,
            "temperature": 0.7,
            "max_tokens": 3000
        }, timeout=60.0)

        if resp.status_code != 200:
            return {"error": f"API Error: {resp.text}"}

        data = resp.json()
        return {"text": data.get("choices", [{}])[0].get("message", {}).get("content", "")}

