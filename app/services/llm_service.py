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

_genai_client_singleton = None

def _get_genai_client():
    global _genai_client_singleton
    if _genai_client_singleton is None:
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_GENERATIVE_AI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            return None
        _genai_client_singleton = genai.Client(api_key=key)
    return _genai_client_singleton

def get_safe_genai_config(temperature: float = 0.1, max_output_tokens: int = 2500, response_mime_type: str = "text/plain", system_instruction: str = None):
    from google.genai import types
    kwargs = {
        "temperature": temperature,
        "max_output_tokens": max_output_tokens,
        "response_mime_type": response_mime_type
    }
    if system_instruction:
        kwargs["system_instruction"] = system_instruction
    if hasattr(types, "ThinkingConfig"):
        try:
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
        except Exception:
            pass
    if hasattr(types, "AutomaticFunctionCallingConfig"):
        try:
            kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
        except Exception:
            pass
    try:
        return types.GenerateContentConfig(**kwargs)
    except Exception:
        # Fallback to minimal config if any parameter is unsupported in older versions
        fallback_kwargs = {"temperature": temperature}
        if system_instruction:
            fallback_kwargs["system_instruction"] = system_instruction
        return types.GenerateContentConfig(**fallback_kwargs)

class LLMService:
    async def generate(
        self,
        request: GenerationRequest
    ) -> GenerationResponse:
        client = _get_genai_client()
        
        if client:
            import asyncio
            
            is_json = "json" in request.prompt.lower() or (request.system_instruction and "json" in request.system_instruction.lower())
            cfg = get_safe_genai_config(
                temperature=request.temperature or 0.1,
                max_output_tokens=request.max_tokens or 2500,
                response_mime_type="application/json" if is_json else "text/plain",
                system_instruction=request.system_instruction
            )
            
            # Retry loop for transient rate limits or socket hiccups under high concurrency
            for attempt in range(1, 3):
                try:
                    def _gen():
                        return client.models.generate_content(
                            model=request.model.value,
                            contents=request.prompt,
                            config=cfg
                        )
                    response = await asyncio.wait_for(asyncio.to_thread(_gen), timeout=35.0)
                    parsed = parse(response)
                    if parsed.success and parsed.text.strip():
                        return parsed
                except Exception as e:
                    err_str = str(e).lower()
                    if attempt < 2 and ("429" in err_str or "resource_exhausted" in err_str or "quota" in err_str or "503" in err_str):
                        await asyncio.sleep(0.5 * attempt)
                        continue
                    print(f"[LLMService] Gemini attempt {attempt} failed: {e}. Attempting OpenRouter failover...")
                    break

        # OpenRouter Failover
        openrouter_key = os.getenv("OPENROUTER_API_KEY") or ""
        if openrouter_key:
            try:
                messages = []
                if request.system_instruction:
                    messages.append({"role": "system", "content": request.system_instruction})
                messages.append({"role": "user", "content": request.prompt})

                async with httpx.AsyncClient(timeout=35.0) as http_client:
                    resp = await http_client.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {openrouter_key}",
                            "Content-Type": "application/json"
                        },
                        json={
                            "model": "openai/gpt-4o-mini",
                            "messages": messages,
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
