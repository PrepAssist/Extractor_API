from app.services.models import GenerationResponse


def parse(response):
    text = ""
    try:
        text = response.text if hasattr(response, "text") and response.text else ""
    except Exception:
        try:
            candidates = getattr(response, "candidates", [])
            if candidates and hasattr(candidates[0], "content") and hasattr(candidates[0].content, "parts"):
                parts = [p.text for p in candidates[0].content.parts if hasattr(p, "text") and p.text]
                text = "".join(parts)
        except Exception:
            text = ""

    return GenerationResponse(
        success=bool(text.strip()),
        text=text,
        model=getattr(response, "model_version", "") or "",
    )
