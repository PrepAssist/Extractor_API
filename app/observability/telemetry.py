from app.observability.logger import logger


def event(name, data):

    logger.info(

        f"{name}: {data}"

    )
