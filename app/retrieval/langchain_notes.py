import hashlib
import time
from typing import List, Dict, Any, Optional
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser

from app.services.retrieval_service import RetrievalService
from app.api.vectorize import generate_upsc_identity
from app.services.llm_service import llm_service
from app.services.models import GenerationRequest, LLMModel
from app.constants.prompts import get_notes_merge_prompt

retrieval_service = RetrievalService()


class NotesGenKVCache:
    """In-process KV cache for Notes Generation results.

    Eliminates redundant Pinecone vector searches and Gemini LLM generation
    for repeated topic queries within the same session or across sessions.

    Cache key: SHA-256(userId : subject : topic) — strictly user-isolated.
    TTL: 24 hours. LRU eviction at 1,000 entries (20% oldest pruned).

    IMPORTANT: Only successful note generations (non-empty markdownContext)
    are stored. Errors and empty fallbacks are never cached so that subsequent
    requests always attempt a fresh live generation.
    """

    def __init__(self, max_entries: int = 1000, ttl_seconds: int = 86400):
        self.max_entries = max_entries
        self.ttl = ttl_seconds
        self._cache: Dict[str, Dict[str, Any]] = {}

    def _make_key(self, topic: str, subject: Optional[str], user_id: Optional[str]) -> str:
        uid = str(user_id or "anonymous").strip().lower()
        sub = str(subject or "general").strip().lower()
        top = str(topic or "").strip().lower()
        raw = f"{uid}:{sub}:{top}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, topic: str, subject: Optional[str] = None, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        key = self._make_key(topic, subject, user_id)
        item = self._cache.get(key)
        if not item:
            return None
        if time.time() > item["expires_at"]:
            del self._cache[key]
            return None
        print(f"[Notes Gen KV Cache] HIT for topic='{topic}' user={user_id or 'anon'} (0ms Pinecone + 0ms Gemini)")
        return item["data"]

    def set(self, topic: str, subject: Optional[str], user_id: Optional[str], data: Dict[str, Any]) -> None:
        if len(self._cache) >= self.max_entries:
            # LRU eviction: prune oldest 20%
            sorted_keys = sorted(self._cache, key=lambda k: self._cache[k]["created_at"])
            for k in sorted_keys[: max(1, self.max_entries // 5)]:
                self._cache.pop(k, None)
        key = self._make_key(topic, subject, user_id)
        now = time.time()
        self._cache[key] = {"data": data, "created_at": now, "expires_at": now + self.ttl}


_notes_gen_kv_cache = NotesGenKVCache()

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


# Prompt template for synthesizing updates into large notes efficiently
LARGE_NOTES_SYNTHESIS_PROMPT = """You are an elite UPSC Civil Services exam mentor specializing in synthesizing high-yield current affairs developments.
The student has extensive study notes on the topic summarized below:

### Core Context & Themes of Existing Notes:
{summary_context}

### New Global Current Affairs Updates to Synthesize:
{updates_string}

INSTRUCTIONS:
1. Synthesize all updates into a comprehensive, cohesive, and academically rigorous "### Contemporary Matrix & Recent Developments" section designed to integrate directly with the student's existing notes.
2. Structure with clear subheadings (e.g., #### Jurisprudential & Legal Dimensions, #### Key Policy & Regulatory Shifts, #### Analytical Insights & Way Forward).
3. Bold key terms, cite relevant Supreme Court judgments, Articles, Acts, Committees, or metrics where applicable, and use clean bullet points.
4. Prioritize high factual density and academic depth aligned with UPSC GS standards.
5. OUTPUT ONLY THE RAW MARKDOWN OF THIS UPDATE SECTION. NO PREAMBLE, NO CHATTER, NO CODE FENCES."""


def _html_to_clean_markdown(text: str) -> str:
    """Helper to convert stored HTML to clean markdown to save tokens and avoid mixed formatting."""
    import re
    if not text or '<' not in text:
        return text or ""
    t = text
    t = re.sub(r'<h([1-6])[^>]*>(.*?)</h\1>', lambda m: f'\n\n{"#" * int(m.group(1))} {m.group(2).strip()}\n\n', t, flags=re.IGNORECASE | re.DOTALL)
    t = re.sub(r'<(?:strong|b)[^>]*>(.*?)</(?:strong|b)>', r'**\1**', t, flags=re.IGNORECASE | re.DOTALL)
    t = re.sub(r'<(?:em|i)[^>]*>(.*?)</(?:em|i)>', r'*\1*', t, flags=re.IGNORECASE | re.DOTALL)
    t = re.sub(r'<li[^>]*>(.*?)</li>', r'\n- \1', t, flags=re.IGNORECASE | re.DOTALL)
    t = re.sub(r'<p[^>]*>(.*?)</p>', r'\n\n\1\n\n', t, flags=re.IGNORECASE | re.DOTALL)
    t = re.sub(r'<br\s*/?>', '\n', t, flags=re.IGNORECASE)
    t = re.sub(r'<[^>]+>', '', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t.strip()


class LangChainNotesMergePipeline:
    def __init__(self):
        self.prompt = PromptTemplate.from_template(NOTES_MERGE_PROMPT_TEMPLATE)
        self.output_parser = StrOutputParser()

    async def execute(self, existing_content: str, updates: List[Dict[str, Any]]) -> str:
        import re

        clean_content = _html_to_clean_markdown(existing_content)

        updates_string = "\n\n".join([
            f"Update {i+1} ({u.get('date', 'Recent')} - {u.get('source', 'News')}): {u.get('title', '')}\n{u.get('excerpt', u.get('content', ''))}"
            for i, u in enumerate(updates)
        ])

        # If note is long (> 12,000 characters), avoid regenerating tens of thousands of tokens
        # which causes 60s+ latency, output truncation, or 502 gateway timeouts.
        if len(clean_content) > 12000:
            headings = re.findall(r'^#{1,4}\s+.+$', clean_content, flags=re.MULTILINE)
            headings_summary = "\n".join(headings[:10]) if headings else ""
            summary_context = clean_content[:2500]
            if headings_summary:
                summary_context += f"\n\nExisting Document Structure:\n{headings_summary}"

            prompt_text = LARGE_NOTES_SYNTHESIS_PROMPT.format(
                summary_context=summary_context,
                updates_string=updates_string
            )

            gen_req = GenerationRequest(
                prompt=prompt_text,
                model=LLMModel.GEMINI_FLASH,
                temperature=0.3
            )
            gen_res = await llm_service.generate(gen_req)
            synthesized_updates = self.output_parser.parse(gen_res.text)
            synthesized_updates = re.sub(r'^```[a-z]*\s*', '', synthesized_updates, flags=re.IGNORECASE)
            synthesized_updates = re.sub(r'```$', '', synthesized_updates).strip()

            pattern = r'(###?\s*(?:Contemporary Matrix|Recent Developments|Contemporary Context)[\s\S]*?)(?=\n#{1,3}\s+|\Z)'
            if re.search(pattern, clean_content, flags=re.IGNORECASE):
                merged_text = re.sub(pattern, synthesized_updates, clean_content, flags=re.IGNORECASE)
            else:
                merged_text = clean_content.rstrip() + "\n\n" + synthesized_updates

            return merged_text

        # Standard path for notes <= 12,000 characters: full contextual interweave
        formatted_prompt = self.prompt.format(
            existing_content=clean_content,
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
        # 0. KV Cache check — saves Pinecone + Gemini call entirely on repeat topics
        cached = _notes_gen_kv_cache.get(topic, subject=subject, user_id=user_id)
        if cached:
            return {**cached, "kv_cache_hit": True}

        # 1. Vector Search via Pinecone (strictly user-isolated by user_id)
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

        result = {
            "title": topic,
            "markdownContext": markdown_text,
            "contextUsed": len(matches) > 0,
            "kv_cache_hit": False
        }

        # Only cache successful generations (non-empty markdown)
        if markdown_text and len(markdown_text.strip()) > 100:
            _notes_gen_kv_cache.set(topic, subject=subject, user_id=user_id, data=result)

        return result


langchain_notes_merge_pipeline = LangChainNotesMergePipeline()
langchain_notes_generation_pipeline = LangChainNotesGenerationPipeline()
