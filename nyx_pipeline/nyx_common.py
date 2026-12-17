# -*- coding: utf-8 -*-
########################################################################################################################

import datetime
import hashlib
import json
import pathlib
import re
import uuid

########################################################################################################################

def new_id() -> str:
    """Return a new opaque identifier."""

    return uuid.uuid4().hex

########################################################################################################################

def timestamp() -> str:
    """Return the current UTC time as an ISO timestamp."""

    return datetime.datetime.now(datetime.timezone.utc).isoformat()

########################################################################################################################

def digest(value) -> str:
    """Hash the canonical JSON representation of a value."""

    return hashlib.sha256(json.dumps(value, sort_keys = True, allow_nan = False).encode()).hexdigest()

########################################################################################################################

def read_json(path: pathlib.Path):
    """Read a JSON file."""

    return json.loads(path.read_text(encoding = 'utf-8'))

########################################################################################################################

def write_json(path: pathlib.Path, value) -> None:
    """Atomically replace a JSON document in the same directory."""

    path.parent.mkdir(parents = True, exist_ok = True)
    temporary = path.with_name(f'.{path.name}.{new_id()}.tmp')

    try:

        with temporary.open('w', encoding = 'utf-8') as stream:
            json.dump(value, stream, indent = 4, allow_nan = False)
            stream.write('\n')

        temporary.replace(path)

    finally:

        temporary.unlink(missing_ok = True)

########################################################################################################################

def check_id(value: str) -> str:
    """Validate an identifier used in a filesystem or database namespace."""

    if not isinstance(value, str) or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', value) is None:
        raise ValueError(f'Invalid identifier: {value!r}')

    return value

########################################################################################################################

def check_path(root: pathlib.Path, value: str, exists: bool = True) -> pathlib.Path:
    """Resolve an untrusted relative path without following symbolic links."""

    relative = pathlib.Path(value)

    if relative.is_absolute() or '..' in relative.parts or not relative.parts:
        raise ValueError(f'Invalid relative path: {value!r}')

    path = root

    for part in relative.parts:

        path = path / part

        if path.is_symlink():
            raise ValueError(f'Symbolic link forbidden: {value!r}')

    if not path.resolve().is_relative_to(root.resolve()) or (exists and not path.exists()):
        raise ValueError(f'Invalid path: {value!r}')

    return path

########################################################################################################################
