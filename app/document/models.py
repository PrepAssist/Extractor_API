from dataclasses import dataclass, field
from typing import List, Dict, Any


@dataclass
class Document:

    document_id: str

    document_type: str

    filename: str

    pages: int

    metadata: Dict[str, Any]

    plain_text: str

    markdown: str

    tables: List = field(default_factory=list)

    images: List = field(default_factory=list)

    chunks: List = field(default_factory=list)

    citations: List = field(default_factory=list)

    language: str = ""

    status: str = "success"
