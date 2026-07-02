from app.logging.logger import logger


def log_request(

    request_id,

    method,

    path

):

    logger.info(

        f"{request_id} {method} {path}"

    )
