"""The app package. Its keys are made clean before any module reads its settings."""

from app.utils.clean_keys import clean_keys

clean_keys()
