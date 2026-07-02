from app.services.models import LLMModel


def choose_model(task: str) -> LLMModel:

    if task == "chat":

        return LLMModel.GEMINI_PRO

    if task == "retrieval":

        return LLMModel.GEMINI_PRO

    if task == "summary":

        return LLMModel.GEMINI_FLASH

    if task == "quiz":

        return LLMModel.GEMINI_FLASH

    if task == "flashcards":

        return LLMModel.GEMINI_FLASH

    return LLMModel.GEMINI_PRO
