class Permission:

    READ = "read"

    WRITE = "write"

    ADMIN = "admin"


def has_permission(user, permission):

    return permission in user.get("permissions", [])
