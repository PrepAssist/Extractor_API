from enum import Enum


class Subscription(str, Enum):

    FREE = "free"

    PRO = "pro"

    ENTERPRISE = "enterprise"
