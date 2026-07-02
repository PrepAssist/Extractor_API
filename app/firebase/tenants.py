from app.firebase.firestore import db


class TenantService:

    @staticmethod
    def create(uid: str):

        db.collection("tenants").document(uid).set(

            {

                "owner": uid,

                "name": "My Workspace"

            }

        )
