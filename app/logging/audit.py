from datetime import datetime

from app.logging.logger import logger


def audit(

    user,

    action

):

    logger.info(

        {

            "time": datetime.utcnow().isoformat(),

            "user": user,

            "action": action

        }

    )
