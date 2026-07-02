from pydantic import BaseModel
from typing import Dict, Any, List


class AgentContext(BaseModel):

    tenant_id: str

    user_id: str

    session_id: str

    namespace: str

    question: str

    history: List[Dict[str, Any]] = []

    metadata: Dict[str, Any] = {}

# Later this will contain
# conversation history
# memory
# uploaded files
# user profile
# workspace
