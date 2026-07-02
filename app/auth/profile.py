from app.firebase.sync import UserSyncService


def sync_user(decoded):

    return UserSyncService.sync(decoded)
