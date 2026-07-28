from enum import Enum

from pydantic import BaseModel

from typing import Optional


class LLMModel(str, Enum):

    GEMINI_PRO = "gemini-2.5-pro"

    GEMINI_FLASH = "gemini-3.5-flash-lite"


class GenerationRequest(BaseModel):

    prompt: str

    model: LLMModel = LLMModel.GEMINI_PRO

    temperature: float = 0.3

    max_tokens: int = 8192

    stream: bool = False


class GenerationResponse(BaseModel):

    success: bool

    text: str

    model: str

    input_tokens: int = 0

    output_tokens: int = 0

    finish_reason: Optional[str] = None
