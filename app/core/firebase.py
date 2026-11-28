import firebase_admin
from firebase_admin import credentials, firestore

from app.core.config import settings

_app = None


def get_firebase_app():
    global _app
    if _app is None:
        cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS_PATH)
        _app = firebase_admin.initialize_app(cred, {
            "projectId": settings.FIREBASE_PROJECT_ID,
        })
    return _app


def get_db() -> firestore.AsyncClient:
    get_firebase_app()
    return firestore.AsyncClient(project=settings.FIREBASE_PROJECT_ID)
