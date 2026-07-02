from datetime import datetime

from app.firebase.users import UserRepository
from app.firebase.defaults import default_user
from app.firebase.tenants import TenantService


class UserSyncService:

    @staticmethod
    def sync(decoded: dict):

        uid = decoded["uid"]

        existing = UserRepository.get(uid)

        if existing is None:

            profile = default_user(

                uid,

                decoded.get("email", ""),

                decoded.get("name", "")

            )

            UserRepository.create(uid, profile)

            TenantService.create(uid)

            return profile

        UserRepository.update(

            uid,

            {

                "lastLogin": datetime.utcnow().isoformat(),

                "email": decoded.get("email"),

                "name": decoded.get("name"),

                "photoUrl": decoded.get("picture", "")

            }

        )

        return UserRepository.get(uid)
