from app.firebase.users import UserRepository


class ProfileService:

    @staticmethod
    def get(uid: str):

        return UserRepository.get(uid)

    @staticmethod
    def update(uid: str, data: dict):

        UserRepository.update(uid, data)
