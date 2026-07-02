import logging


logging.basicConfig(

    level=logging.INFO,

    format="%(asctime)s %(levelname)s %(name)s %(message)s"

)

LOGGER_NAME = "PrepAssist"

logger = logging.getLogger(LOGGER_NAME)
