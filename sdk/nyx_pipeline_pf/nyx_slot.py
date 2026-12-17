# -*- coding: utf-8 -*-
########################################################################################################################

import json
import pathlib
import re
import typing

import pydantic

########################################################################################################################

import nyx_pipeline_pf.nyx_model as model

########################################################################################################################

class Slot(model.Model):
    """Ordered collection of zero or more files."""

    type: typing.Literal['files'] = 'files'
    label: str = ''
    description: str = ''
    extensions: list[str] = pydantic.Field(default_factory = list)
    product: model.Identifier | None = None
    required: bool = True
    min_items: int = pydantic.Field(default = 0, ge = 0)
    max_items: int | None = pydantic.Field(default = None, ge = 0)

    ####################################################################################################################

    @pydantic.field_validator('type', mode = 'before')
    @classmethod
    def read_legacy_type(cls, value):
        """Accept the former name of an ordered file collection."""

        return 'files' if value == 'collection' else value

    ####################################################################################################################

    @pydantic.model_validator(mode = 'after')
    def validate_slot(self):
        """Check extension grammar and collection cardinality."""

        if any(re.fullmatch(r'\.[A-Za-z0-9][A-Za-z0-9._-]*', item) is None for item in self.extensions):
            raise ValueError('Extensions must be safe suffixes beginning with a dot')

        if self.max_items is not None and self.max_items < self.min_items:
            raise ValueError('max_items must be greater than or equal to min_items')

        return self

########################################################################################################################

def read_collection(path: pathlib.Path, allow_references: bool = False) -> list[str]:
    """Read ordered local members or explicitly allowed absolute references."""

    manifest = path / 'manifest.json'

    if not path.is_dir() or manifest.is_symlink():
        raise ValueError(f'Invalid collection: {path}')

    data = json.loads(manifest.read_text(encoding = 'utf-8'))

    if not isinstance(data, dict) or data.get('schema_version') not in (1, 2):
        raise ValueError('Invalid collection manifest schema')

    names = data.get('files')

    if not isinstance(names, list) or not all(isinstance(name, str) and name for name in names):
        raise ValueError('Collection requires a list of filenames')

    references = data['schema_version'] == 2

    if references and not allow_references:
        raise ValueError('External collection references are not allowed here')

    for name in names:

        member = pathlib.Path(name)

        if member.is_absolute() != references or '..' in member.parts or not member.parts:
            raise ValueError(f'Invalid collection member path: {name}')

    if not references and len(set(names)) != len(names):
        raise ValueError('Duplicate collection member')

    return names

########################################################################################################################

def check_path(path: pathlib.Path, slot: Slot, allow_references: bool = False) -> None:
    """Validate a collection against its extensions and cardinality.

    Parameters
    ----------
    path : pathlib.Path
        Location of the product to validate.
    slot : Slot
        Expected product kind, extensions and cardinality.
    allow_references : bool
        Permit a trusted source collection with absolute filenames.

    Raises
    ------
    ValueError
        If the product violates its contract or contains symbolic links.
    OSError
        If a required filesystem operation fails.
    """

    if path.is_symlink():
        raise ValueError(f'Symbolic links are not allowed: {path}')

    ####################################################################################################################
    # VALIDATE COLLECTION                                                                                              #
    ####################################################################################################################

    names = read_collection(path, allow_references = allow_references)

    if len(names) < slot.min_items:
        raise ValueError('Collection size below minimum')

    if slot.max_items is not None and len(names) > slot.max_items:
        raise ValueError('Collection size above maximum')

    root = path.resolve()

    for name in names:

        relative = pathlib.Path(name)
        member = path / relative

        if not relative.is_absolute() and not member.resolve().is_relative_to(root):
            raise ValueError(f'Collection path escapes payload: {name}')

        if any(item.is_symlink() for item in member.parents
               if relative.is_absolute() or item.is_relative_to(path)):
            raise ValueError(f'Symbolic link in collection: {name}')

        if member.is_symlink() or not member.is_file():
            raise ValueError(f'Missing file or symbolic link: {member}')

        if slot.extensions and not any(member.name.lower().endswith(ext.lower()) for ext in slot.extensions):
            raise ValueError(f'Invalid file extension: {member}')

########################################################################################################################


def filenames(paths: list[pathlib.Path]) -> list[str]:
    """Preserve unique basenames and resolve collisions without subdirectories."""

    names = []
    reserved = {path.name.casefold() for path in paths}
    used = {'manifest.json', '.snakemake_timestamp'}

    for path in paths:

        name = path.name
        suffix = ''.join(path.suffixes)
        stem = name[:-len(suffix)] if suffix else name
        index = 2

        if name.casefold() in used:

            while True:

                name = f'{stem}_{index}{suffix}'
                index += 1

                if name.casefold() not in used and name.casefold() not in reserved:
                    break

        used.add(name.casefold())
        names.append(name)

    return names

########################################################################################################################
