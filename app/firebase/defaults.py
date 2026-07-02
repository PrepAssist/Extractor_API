from datetime import datetime


def default_user(uid: str, email: str = "", name: str = "") -> dict:

    now = datetime.utcnow().isoformat()

    return {

        "uid": uid,

        "email": email,

        "name": name,

        "photoUrl": "",

        "tenantId": uid,

        "role": "owner",

        "subscription": "free",

        "permissions": [

            "documents.read",

            "documents.write",

            "chat.use"

        ],

        "createdAt": now,

        "updatedAt": now,

        "lastLogin": now,

        "status": "active"

    }
