from firebase_admin import auth


def verify_token(id_token: str):
    """
    Verify Firebase ID Token.
    """

    return auth.verify_id_token(id_token)


def get_user(uid: str):
    """
    Get Firebase User.
    """

    return auth.get_user(uid)


def create_user(email: str, password: str, display_name: str = ""):
    """
    Create Firebase User.
    """

    return auth.create_user(
        email=email,
        password=password,
        display_name=display_name
    )


def delete_user(uid: str):

    auth.delete_user(uid)


def disable_user(uid: str):

    auth.update_user(
        uid,
        disabled=True
    )


def enable_user(uid: str):

    auth.update_user(
        uid,
        disabled=False
    )
