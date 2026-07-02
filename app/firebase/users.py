from app.firebase.firestore import db
from app.firebase.collections import USERS


class UserRepository:

    @staticmethod
    def document(uid: str):
        if db is None:
            raise Exception("Firestore db is not initialized. Make sure credentials exist.")
        return db.collection(USERS).document(uid)

    @staticmethod
    def exists(uid: str):

        return UserRepository.document(uid).get().exists

    @staticmethod
    def get(uid: str):

        doc = UserRepository.document(uid).get()

        if doc.exists:

            return doc.to_dict()

        return None

    @staticmethod
    def create(uid: str, data: dict):

        UserRepository.document(uid).set(data)

    @staticmethod
    def update(uid: str, data: dict):

        UserRepository.document(uid).update(data)

    @staticmethod
    def delete(uid: str):

        UserRepository.document(uid).delete()
