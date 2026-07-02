from pydantic import BaseModel
from typing import Dict, Any

class Chunk(BaseModel):
    chunk_id: str
    document_id: str

    heading: str

    page: int

    text: str

    token_count: int

    metadata: Dict[str, Any]
