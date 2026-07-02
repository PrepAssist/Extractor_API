from app.observability.logger import logger


class AlertManager:

    @staticmethod

    def critical(message: str):

        logger.critical(message)

    @staticmethod

    def error(message: str):

        logger.error(message)

    @staticmethod

    def warning(message: str):

        logger.warning(message)

    @staticmethod

    def info(message: str):

        logger.info(message)


alerts = AlertManager()
