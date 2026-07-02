from app.logging.logger import logger


def log_llm(

    model,

    tokens,

    latency

):

    logger.info(

        f"{model} | {tokens} tokens | {latency}s"

    )
