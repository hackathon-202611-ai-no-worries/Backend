import json

import firebase_admin
from firebase_admin import credentials, firestore_async

from app.core.config import settings

_app = None
_db = None


def get_firebase_app():
    global _app
    if _app is None:
        if settings.FIREBASE_CREDENTIALS_JSON:
            cred = credentials.Certificate(json.loads(settings.FIREBASE_CREDENTIALS_JSON))
        else:
            cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS_PATH)
        _app = firebase_admin.initialize_app(cred, {
            "projectId": settings.FIREBASE_PROJECT_ID,
        })
    return _app


def get_db():
    global _db
    if _db is None:
        get_firebase_app()
        _db = firestore_async.client()
    return _db
