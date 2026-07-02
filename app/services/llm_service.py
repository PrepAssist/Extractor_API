import os
from dotenv import load_dotenv

from google import genai

from app.services.models import (
    GenerationRequest,
    GenerationResponse
)

from app.services.response_parser import parse

load_dotenv()

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)


class LLMService:

    async def generate(

        self,

        request: GenerationRequest

    ) -> GenerationResponse:

        response = client.models.generate_content(

            model=request.model.value,

            contents=request.prompt

        )

        return parse(response)


llm_service = LLMService()
