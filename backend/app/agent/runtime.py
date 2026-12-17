"""Admin-editable runtime settings stored in the database."""
from sqlalchemy.orm import Session

from ..config import DEFAULT_RUNTIME_SETTINGS
from ..models import Setting


def get_runtime_setting(db: Session, key: str):
    row = db.get(Setting, key)
    if row is not None:
        return row.value.get("v")
    return DEFAULT_RUNTIME_SETTINGS[key]


def all_runtime_settings(db: Session) -> dict:
    return {k: get_runtime_setting(db, k) for k in DEFAULT_RUNTIME_SETTINGS}


def set_runtime_setting(db: Session, key: str, value) -> None:
    if key not in DEFAULT_RUNTIME_SETTINGS:
        raise KeyError(key)
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value={"v": value}))
    else:
        row.value = {"v": value}
