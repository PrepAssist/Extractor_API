from pydantic import BaseModel
from typing import Dict, Any, List


class Embedding(BaseModel):

    id: str

    document_id: str

    chunk_id: str

    vector: List[float]

    metadata: Dict[str, Any]
