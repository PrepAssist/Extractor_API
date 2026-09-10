import os
from typing import List, Dict, Any, Optional
from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from app.services.retrieval_service import RetrievalService
from app.services.embedding_service import embedding_service
from app.services.llm_service import llm_service
from app.services.models import GenerationRequest, LLMModel

retrieval_service = RetrievalService()

UPSC_RAG_PROMPT_TEMPLATE = """You are a top-tier UPSC Civil Services Examination mentor specializing in synthesizing exhaustive, structured study material.

Answer the candidate's query strictly using the provided vector context, enriched with your foundational academic UPSC knowledge.

### Provided Vector Context:
{context}

### Candidate Query:
{question}

INSTRUCTIONS:
1. Provide a clear, structured response featuring Markdown headings (###), bold key terms, and bullet points.
2. If contemporary/current affairs metrics are in the context, interweave them seamlessly under a "### Contemporary Context" heading.
3. Keep the tone academic, authoritative, and aligned with UPSC GS paper evaluation benchmarks."""

class LangChainRAGPipeline:
    def __init__(self):
        self.prompt = PromptTemplate.from_template(UPSC_RAG_PROMPT_TEMPLATE)
        self.output_parser = StrOutputParser()

    def format_docs(self, matches: List[Dict[str, Any]]) -> str:
        if not matches:
            return "[No relevant vector context extracted.]"
        formatted = []
        for i, match in enumerate(matches):
            meta = match.get("metadata", {}) if isinstance(match, dict) else getattr(match, "metadata", {})
            text = meta.get("text", "") or meta.get("content", "")
            title = meta.get("heading", "") or meta.get("title", f"Context Passage {i+1}")
            formatted.append(f"#### Source {i+1}: {title}\n{text}")
        return "\n\n---\n\n".join(formatted)

    async def execute(self, query: str, subject: Optional[str] = None, top_k: int = 5) -> Dict[str, Any]:
        # 1. Generate query vector embedding (768 dimensions)
        query_vector = embedding_service.embed_rag(query)

        # 2. Retrieve matches via Pinecone vector service
        matches = retrieval_service.search(query_vector, top_k=top_k, subject=subject)

        # 3. Format retrieved context
        context_str = self.format_docs(matches)

        # 4. Build prompt via LangChain PromptTemplate
        formatted_prompt = self.prompt.format(context=context_str, question=query)

        # 5. Execute generation via LLM service
        gen_req = GenerationRequest(
            prompt=formatted_prompt,
            model=LLMModel.GEMINI_FLASH,
            temperature=0.3
        )
        gen_res = await llm_service.generate(gen_req)

        # 6. Parse output via LangChain StrOutputParser
        answer_text = self.output_parser.parse(gen_res.text)

        # 7. Extract source metadata
        sources = []
        for m in matches:
            meta = m.get("metadata", {}) if isinstance(m, dict) else getattr(m, "metadata", {})
            sources.append({
                "id": m.get("id") if isinstance(m, dict) else getattr(m, "id", ""),
                "score": m.get("score") if isinstance(m, dict) else getattr(m, "score", 0.0),
                "title": meta.get("heading") or meta.get("title", ""),
                "subject": meta.get("subject", ""),
                "text": (meta.get("text") or meta.get("content", ""))[:200]
            })

        return {
            "query": query,
            "answer": answer_text,
            "sources": sources,
            "contextUsed": len(matches) > 0
        }

langchain_rag_pipeline = LangChainRAGPipeline()
