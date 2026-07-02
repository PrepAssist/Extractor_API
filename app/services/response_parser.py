from app.services.models import GenerationResponse


def parse(response):

    return GenerationResponse(

        success=True,

        text=response.text,

        model=response.model_version
        if hasattr(response, "model_version")
        else "",

    )
