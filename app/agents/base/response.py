from pydantic import BaseModel
from typing import List, Dict, Any


class AgentResponse(BaseModel):

    success: bool

    answer: str

    citations: List[Dict[str, Any]] = []

    metadata: Dict[str, Any] = {}

    tokens_used: int = 0

    execution_time: float = 0

    agent_name: str = ""
