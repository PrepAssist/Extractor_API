import os
import httpx
from dotenv import load_dotenv
from google import genai
from app.services.models import (
    GenerationRequest,
    GenerationResponse
)
from app.services.response_parser import parse

load_dotenv()

def _get_genai_client():
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_GENERATIVE_AI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key:
        return None
    return genai.Client(api_key=key)

class LLMService:
    async def generate(
        self,
        request: GenerationRequest
    ) -> GenerationResponse:
        client = _get_genai_client()
        
        if client:
            try:
                import asyncio
                def _gen():
                    return client.models.generate_content(
                        model=request.model.value,
                        contents=request.prompt
                    )
                response = await asyncio.wait_for(asyncio.to_thread(_gen), timeout=45.0)
                parsed = parse(response)
                if parsed.success and parsed.text.strip():
                    return parsed
                print("[LLMService] Gemini returned empty text, falling back to OpenRouter...")
            except Exception as e:
                print(f"[LLMService] Google Gemini call failed ({e}). Attempting OpenRouter failover...")

        # OpenRouter Failover
        openrouter_key = os.getenv("OPENROUTER_API_KEY") or ""
        if openrouter_key:
            try:
                async with httpx.AsyncClient(timeout=35.0) as http_client:
                    resp = await http_client.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {openrouter_key}",
                            "Content-Type": "application/json"
                        },
                        json={
                            "model": "openai/gpt-4o-mini",
                            "messages": [{"role": "user", "content": request.prompt}],
                            "temperature": request.temperature
                        }
                    )
                    if resp.status_code == 200:
                        content = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
                        if content.strip():
                            return GenerationResponse(success=True, text=content, model="openai/gpt-4o-mini")
                    else:
                        print(f"[LLMService] OpenRouter failover returned status {resp.status_code}: {resp.text}")
            except Exception as or_err:
                print(f"[LLMService] OpenRouter failover exception: {or_err}")

        raise ValueError("All LLM providers (Google Gemini and OpenRouter fallback) failed.")

llm_service = LLMService()
