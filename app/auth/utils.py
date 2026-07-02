from fastapi import Header, HTTPException


def extract_token(
    authorization: str = Header(...)
):

    if not authorization.startswith("Bearer "):

        raise HTTPException(
            status_code=401,
            detail="Invalid Authorization Header"
        )

    return authorization.replace(
        "Bearer ",
        ""
    )
