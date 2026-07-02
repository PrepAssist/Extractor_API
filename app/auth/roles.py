from enum import Enum


class Role(str, Enum):

    OWNER = "owner"

    ADMIN = "admin"

    EDITOR = "editor"

    VIEWER = "viewer"
