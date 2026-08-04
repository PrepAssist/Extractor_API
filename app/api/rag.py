from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.retrieval.langchain_rag import langchain_rag_pipeline

router = APIRouter(prefix="/rag", tags=["RAG"])

class RAGQueryRequest(BaseModel):
    query: str
    subject: Optional[str] = None
    top_k: Optional[int] = 5

@router.post("/query", dependencies=[Depends(require_permission(Scope.DOCUMENT_READ))])
async def rag_query(req: RAGQueryRequest):
    if not req.query or not req.query.strip():
        raise HTTPException(status_code=400, detail="Query string is required.")

    try:
        result = await langchain_rag_pipeline.execute(
            query=req.query.strip(),
            subject=req.subject,
            top_k=req.top_k or 5
        )
        return result
    except Exception as e:
        print(f"[RAG API Error] {e}")
        raise HTTPException(status_code=500, detail=f"LangChain RAG pipeline failure: {str(e)}")
