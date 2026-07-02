from datetime import datetime


class Session:

    def __init__(self, user_id):

        self.user_id = user_id

        self.created = datetime.utcnow()
