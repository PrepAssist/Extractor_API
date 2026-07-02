import secrets


def generate_request_id():

    return secrets.token_hex(16)
