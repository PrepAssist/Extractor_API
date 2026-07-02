from app.logging.logger import logger


def move_to_dead_letter(job):

    logger.error(

        f"Dead Letter Queue -> {job.id}"

    )
