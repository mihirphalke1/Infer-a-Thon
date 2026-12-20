"""Where Landmark's bundled files live: the repository, or the installed package."""

from pathlib import Path

_PACKAGE = Path(__file__).resolve().parent
_REPOSITORY = _PACKAGE.parent
INSTALLED = not (_REPOSITORY / "cases" / "catalog.json").is_file()
ROOT = _PACKAGE / "_data" if INSTALLED else _REPOSITORY


def data_directory(environment):
    """Runs are kept in the repository when developing, or in the home folder once installed."""
    if environment.get("LANDMARK_DATA_DIR"):
        return Path(environment["LANDMARK_DATA_DIR"])
    return Path.home() / ".landmark" if INSTALLED else _REPOSITORY / ".landmark"
