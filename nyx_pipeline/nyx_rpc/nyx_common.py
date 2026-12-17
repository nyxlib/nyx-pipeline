# -*- coding: utf-8 -*-
########################################################################################################################

import base64
import json
import os
import pathlib

########################################################################################################################

import nyx_pipeline.nyx_common as common

########################################################################################################################

def list_records(records: list, offset: int = 0, limit: int = 1000, search: str = '') -> list:
    """Return a bounded page in the original stable ordering."""

    if offset < 0 or not 1 <= limit <= 10000:
        raise ValueError('Invalid pagination')

    if search:
        records = [item for item in records if search.casefold() in json.dumps(item).casefold()]

    return records[offset:offset + limit]

########################################################################################################################

def list_logs(root: pathlib.Path) -> list[dict]:
    """Inventory ordinary log files with stable opaque identifiers."""

    result = []

    for path in sorted(root.rglob('*')):

        if path.is_file() and not path.is_symlink() and path.suffix in ('.log', '.jsonl'):

            relative = path.relative_to(root).as_posix()
            result.append(dict(id = common.digest(relative), path = relative, size = path.stat().st_size))

    return result

########################################################################################################################

def read_log(path: pathlib.Path, tail: int = 65536) -> str:
    """Read at most the requested bounded number of trailing bytes."""

    if not 1 <= tail <= 1048576:
        raise ValueError('Invalid log size')

    with path.open('rb') as stream:

        stream.seek(max(0, path.stat().st_size - tail))

        return stream.read(tail).decode('utf-8', errors = 'replace')

########################################################################################################################

def read_chunk(path: pathlib.Path, offset: int, size: int, revision: str | None) -> dict:
    """Read a bounded file chunk and reject changes during a download."""

    if offset < 0 or not 1 <= size <= 262144:
        raise ValueError('Invalid download range')

    ####################################################################################################################
    # VERIFY FILE IDENTITY                                                                                             #
    ####################################################################################################################

    with path.open('rb') as stream:

        stat = os.fstat(stream.fileno())
        identity = common.digest([stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns])

        if revision is not None and revision != identity:
            raise RuntimeError('Artifact changed during download')

        if offset > stat.st_size:
            raise ValueError('Offset exceeds file size')

        stream.seek(offset)
        data = stream.read(size)
        after = os.fstat(stream.fileno())

        if (after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns):
            raise RuntimeError('Artifact changed during download')

    ####################################################################################################################
    # RETURN CHUNK                                                                                                     #
    ####################################################################################################################

    return dict(data = base64.b64encode(data).decode('ascii'), offset = offset, size = len(data),
                total = stat.st_size, revision = identity, filename = path.name)

########################################################################################################################
