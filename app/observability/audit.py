from datetime import datetime

from app.observability.logger import logger


def audit_event(

    user_id: str,

    action: str,

    resource: str,

    metadata: dict | None = None

):

    logger.info(

        {

            "type": "audit",

            "timestamp": datetime.utcnow().isoformat(),

            "user_id": user_id,

            "action": action,

            "resource": resource,

            "metadata": metadata or {}

        }

    )
