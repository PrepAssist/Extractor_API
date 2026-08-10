from typing import List, Dict, Any, Optional
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser

from app.services.retrieval_service import RetrievalService
from app.api.vectorize import generate_upsc_identity
from app.services.llm_service import llm_service
from app.services.models import GenerationRequest, LLMModel
from app.constants.prompts import get_notes_merge_prompt

retrieval_service = RetrievalService()

# Prompt template for merging notes updates via LangChain
NOTES_MERGE_PROMPT_TEMPLATE = """You are a hyper-intelligent UPSC Civil Services exam mentor specializing exclusively in synthesizing robust conceptual structures.

Your objective is to seamlessly MERGE and SUMMARIZE new global current affairs updates strictly into the user's existing core Notes, explicitly retaining all foundational information securely.

### Existing Core Notes:
{existing_content}

### Newly Detected Constraints (Global Updates):
{updates_string}

INSTRUCTIONS:
1. Meticulously synthesize all provided updates into the existing notes.
2. If the existing notes have logical sections (e.g., ### Headers), interweave new updates into their corresponding sections based on context.
3. If an update introduces a new dimension, create a professional "### Contemporary Context" or specific sub-header to house it.
4. Prioritize factual density and academic depth; bold key terms and use clean bullet points for readability.
5. Ensure the final document flows as a single, cohesive, and deeply exhaustive study manual.
6. Explicitly retain the student's original foundational information; do not summarize the original notes away.
7. OUTPUT STRICTLY THE RAW MARKDOWN TEXT. NO INTRODUCTIONS, NO CODE BLOCKS, NO CONVERSATIONAL CHATTER."""

# Prompt template for RAG notes generation via LangChain
NOTES_GENERATION_PROMPT_TEMPLATE = """You are an elite UPSC Civil Services mentor tasked with generating exhaustive, highly structured, high-yield study notes on the given topic.

Answer and synthesize the notes strictly using the retrieved vector context below, complemented with your foundational academic UPSC knowledge.

### Retrieved Context Passages:
{context}

### Target Topic:
{topic}

INSTRUCTIONS:
1. Generate complete, comprehensive study notes in clean Markdown (# Title, ## Headers, ### Subheaders, bold key terms, bullet points).
2. Cover:
   - ## Overview & Background
   - ## Key Provisions & Core Concepts
   - ## Landmark Judgments / Key Metrics (if applicable)
   - ## Contemporary Relevance & Challenges
   - ## Conclusion & Way Forward
3. Maintain high factual density, academic rigor, and UPSC GS evaluation standards.
4. OUTPUT ONLY THE RAW MARKDOWN CONTENT."""


class LangChainNotesMergePipeline:
    def __init__(self):
        self.prompt = PromptTemplate.from_template(NOTES_MERGE_PROMPT_TEMPLATE)
        self.output_parser = StrOutputParser()

    async def execute(self, existing_content: str, updates: List[Dict[str, Any]]) -> str:
        updates_string = "\n\n".join([
            f"Update {i+1} ({u.get('date', 'Recent')} - {u.get('source', 'News')}): {u.get('title', '')}\n{u.get('excerpt', u.get('content', ''))}"
            for i, u in enumerate(updates)
        ])

        formatted_prompt = self.prompt.format(
            existing_content=existing_content,
            updates_string=updates_string
        )

        gen_req = GenerationRequest(
            prompt=formatted_prompt,
            model=LLMModel.GEMINI_FLASH,
            temperature=0.3
        )
        gen_res = await llm_service.generate(gen_req)
        merged_text = self.output_parser.parse(gen_res.text)

        # Cleanup code fences if present
        import re
        merged_text = re.sub(r'^```[a-z]*\s*', '', merged_text, flags=re.IGNORECASE)
        merged_text = re.sub(r'```$', '', merged_text).strip()

        return merged_text


class LangChainNotesGenerationPipeline:
    def __init__(self):
        self.prompt = PromptTemplate.from_template(NOTES_GENERATION_PROMPT_TEMPLATE)
        self.output_parser = StrOutputParser()

    def format_docs(self, matches: List[Dict[str, Any]]) -> str:
        if not matches:
            return "[No relevant vector context retrieved from Vault.]"
        formatted = []
        for i, match in enumerate(matches):
            meta = match.get("metadata", {}) if isinstance(match, dict) else getattr(match, "metadata", {})
            text = meta.get("text", "") or meta.get("content", "")
            title = meta.get("heading", "") or meta.get("title", f"Context Passage {i+1}")
            formatted.append(f"#### Source {i+1}: {title}\n{text}")
        return "\n\n---\n\n".join(formatted)

    async def execute(self, topic: str, subject: Optional[str] = None, user_id: Optional[str] = None, top_k: int = 5) -> Dict[str, Any]:
        # 1. Vector Search via Pinecone (strictly user-isolated)
        context_str = ""
        matches = []
        try:
            query_vector = await generate_upsc_identity(topic)
            matches = retrieval_service.search(query_vector, top_k=top_k, subject=subject, user_id=user_id)
            context_str = self.format_docs(matches)
        except Exception as e:
            print(f"[LangChain Notes Gen] Context extraction warning: {e}")
            context_str = "[Context extraction deferred; generating from core academic model.]"

        # 2. Build prompt via LangChain
        formatted_prompt = self.prompt.format(context=context_str, topic=topic)

        # 3. LLM Generation
        gen_req = GenerationRequest(
            prompt=formatted_prompt,
            model=LLMModel.GEMINI_FLASH,
            temperature=0.4
        )
        gen_res = await llm_service.generate(gen_req)
        markdown_text = self.output_parser.parse(gen_res.text)

        import re
        markdown_text = re.sub(r'^```[a-z]*\s*', '', markdown_text, flags=re.IGNORECASE)
        markdown_text = re.sub(r'```$', '', markdown_text).strip()

        return {
            "title": topic,
            "markdownContext": markdown_text,
            "contextUsed": len(matches) > 0
        }


langchain_notes_merge_pipeline = LangChainNotesMergePipeline()
langchain_notes_generation_pipeline = LangChainNotesGenerationPipeline()
