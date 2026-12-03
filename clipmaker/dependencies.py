import importlib.util
import os
import site
import sys
from pathlib import Path

REQUIRED_PACKAGES = {"av": "av", "numpy": "numpy", "PIL": "pillow"}
NO_USER_SITE_VARIABLE = "PYTHONNOUSERSITE"
BUNDLED_PACKAGES_FOLDER = Path(__file__).resolve().parent.parent / "libs"


def user_packages_folder() -> Path:
    return Path(site.getusersitepackages())


def package_folders() -> list[Path]:
    return [BUNDLED_PACKAGES_FOLDER, user_packages_folder()]


def ensure_packages_on_path() -> None:
    for folder in package_folders():
        if folder.is_dir() and str(folder) not in sys.path:
            site.addsitedir(str(folder))


def child_environment() -> dict[str, str]:
    environment = dict(os.environ)
    environment.pop(NO_USER_SITE_VARIABLE, None)
    folders = [str(folder) for folder in package_folders()]
    existing = environment.get("PYTHONPATH", "")
    environment["PYTHONPATH"] = os.pathsep.join(folders + ([existing] if existing else []))
    return environment


def missing_packages() -> list[str]:
    ensure_packages_on_path()
    return [pip_name for module, pip_name in REQUIRED_PACKAGES.items()
            if importlib.util.find_spec(module) is None]


def install_message(missing: list[str]) -> str:
    return (f"Missing Python packages: {', '.join(missing)}\n"
            f"This program runs under: {sys.executable}\n"
            f"Bundled packages folder: {BUNDLED_PACKAGES_FOLDER} "
            f"(exists: {BUNDLED_PACKAGES_FOLDER.is_dir()})\n"
            f"User packages folder: {user_packages_folder()} "
            f"(exists: {user_packages_folder().is_dir()})\n"
            f"Install them for that Python with:\n"
            f'  "{sys.executable}" -m pip install {" ".join(missing)}')


def require_dependencies() -> None:
    missing = missing_packages()
    if missing:
        raise SystemExit(install_message(missing))
