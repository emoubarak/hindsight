"""config.toml and secrets.env, turned into the HINDSIGHT_* variables the scripts read. A variable already set wins.

The folder is HINDSIGHT_HOME, else ~/.config/hindsight. HINDSIGHT_CONFIG names the config file when it ends in .toml;
any other value is the folder, as before 0.7.
"""
import os

KEYS = {
    "sources": "HINDSIGHT_SOURCES", "data_dir": "HINDSIGHT_DATA", "languages": "HINDSIGHT_LANGS",
    "doc_dirs": "HINDSIGHT_DOC_DIRS", "note_dirs": "HINDSIGHT_NOTE_DIRS", "note_skip": "HINDSIGHT_NOTE_SKIP",
    "extra_project_dirs": "HINDSIGHT_EXTRA_PROJECT_DIRS", "embed_url": "HINDSIGHT_EMBED_URL",
    "embed_model": "HINDSIGHT_EMBED_MODEL",
}
PATH_LISTS = {"doc_dirs", "note_dirs", "extra_project_dirs"}


def folder():
    given = os.environ.get("HINDSIGHT_CONFIG", "")
    if given and not given.endswith(".toml"):
        return os.path.expanduser(given)
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.expanduser(os.environ.get("HINDSIGHT_HOME") or os.path.join(base, "hindsight"))


def path():
    given = os.environ.get("HINDSIGHT_CONFIG", "")
    return os.path.expanduser(given) if given.endswith(".toml") else os.path.join(folder(), "config.toml")


def read():
    """The config file as a dict. Raises ValueError when it cannot be read. Needs Python 3.11."""
    if not os.path.exists(path()):
        return {}
    try:
        import tomllib
    except ImportError as error:
        raise ValueError("config.toml needs Python 3.11; use HINDSIGHT_* variables instead") from error
    try:
        with open(path(), "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"cannot read {path()}: {error}") from error
    unknown = set(data) - set(KEYS)
    if unknown:
        raise ValueError(f"unknown keys in {path()}: {', '.join(sorted(unknown))}")
    return data


def load():
    try:
        for key, value in read().items():
            if isinstance(value, list):
                if key in PATH_LISTS:
                    value = ":".join(os.path.expanduser(str(v)) for v in value)
                else:
                    value = ",".join(map(str, value))
            if key == "data_dir":
                value = os.path.expanduser(str(value))
            os.environ.setdefault(KEYS[key], str(value))
    except ValueError:
        pass        # hooks must not fail; `hindsight doctor` reports it
    try:
        with open(os.path.join(folder(), "secrets.env"), encoding="utf-8") as f:
            for line in f:
                key, sep, value = line.strip().partition("=")
                key = key.replace("export ", "").strip()
                if sep and key.isidentifier():
                    os.environ.setdefault(key, value.strip().strip("\"'"))
    except OSError:
        pass
