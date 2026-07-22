import os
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
        if not client:
            raise ValueError("Google Gemini API Key is missing in environment variables.")

        response = client.models.generate_content(

            model=request.model.value,

            contents=request.prompt

        )

        return parse(response)


llm_service = LLMService()
