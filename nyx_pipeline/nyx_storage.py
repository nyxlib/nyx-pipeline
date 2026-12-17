# -*- coding: utf-8 -*-
########################################################################################################################

import hashlib
import pathlib
import shutil

########################################################################################################################

import nyx_pipeline.nyx_common as common
import nyx_pipeline_pf as pf
import nyx_pipeline_pf.nyx_slot as slot_utils

########################################################################################################################

def fingerprint(path: pathlib.Path) -> str:
    """Hash the content and relative names of a file or directory."""

    if path.is_symlink() or not path.exists():
        raise ValueError(f'Invalid artifact: {path}')

    ####################################################################################################################
    # HASH PRODUCT CONTENT                                                                                             #
    ####################################################################################################################

    hasher = hashlib.sha256()
    files = [path] if path.is_file() else sorted(path.rglob('*'))

    for item in files:

        if item.is_symlink():
            raise ValueError(f'Symbolic link forbidden: {item}')

        if item.name == '.snakemake_timestamp':
            continue

        relative = item.name if path.is_file() else item.relative_to(path).as_posix()
        hasher.update(relative.encode() + b'\0')

        if item.is_file():

            with item.open('rb') as stream:
                hasher.update(hashlib.file_digest(stream, 'sha256').digest())

        elif not item.is_dir():

            raise ValueError(f'Unsupported file type: {item}')

    return hasher.hexdigest()

########################################################################################################################

class StorageManager:
    """Register datasets and materialize immutable run-local inputs."""

    ####################################################################################################################

    def __init__(self, config, database):
        """Initialize storage roots."""

        self.config = config
        self.database = database
        self.root = config.root / 'runs'
        self.root.mkdir(parents = True, exist_ok = True)

    ####################################################################################################################

    def register_dataset(self, name: str, root: str) -> dict:
        """Register an administrator-approved dataset directory."""

        path = pathlib.Path(root).resolve(strict = True)

        if not path.is_dir() or not any(path.is_relative_to(base) for base in self.config.dataset_roots):
            raise ValueError('Dataset is outside configured roots')

        if path.is_relative_to(self.config.root) or self.config.root.is_relative_to(path):
            raise ValueError('Dataset root cannot overlap server storage')

        return self.database.put('datasets', dict(id = common.new_id(), name = name, root = str(path)), create = True)

    ####################################################################################################################

    def list_files(self, id: str) -> list[str]:
        """List regular dataset members using relative paths."""

        root = pathlib.Path(self.database.get('datasets', id)['root'])
        files = []

        for path in root.rglob('*'):

            if path.is_file() and not path.is_symlink() and not any(parent.is_symlink() for parent in path.parents):
                files.append(path.relative_to(root).as_posix())

            if len(files) > 100000:
                raise ValueError('Dataset inventory limit exceeded')

        return sorted(files)

    ####################################################################################################################

    def bind_inputs(self, root: pathlib.Path, declarations: dict, bindings: dict) -> dict:
        """Copy selected dataset products into a dedicated run snapshot."""

        ################################################################################################################
        # VALIDATE INPUT BINDINGS                                                                                      #
        ################################################################################################################

        if set(bindings) - set(declarations):
            raise ValueError('Unknown pipeline input')

        results = {}

        for name, slots in declarations.items():

            binding = bindings.get(name)

            if binding is None:

                if any(item['required'] for item in slots):
                    raise ValueError(f'Missing pipeline input: {name}')

                results[name] = None
                continue

            if set(binding) != {'dataset_id', 'files'} or not isinstance(binding['files'], list):
                raise ValueError('Expected dataset_id and files')

            ############################################################################################################
            # RESOLVE SOURCE PATHS                                                                                     #
            ############################################################################################################

            dataset = pathlib.Path(self.database.get('datasets', binding['dataset_id'])['root'])
            paths = [common.check_path(dataset, value) for value in binding['files']]
            destination = root / 'inputs' / name
            destination.mkdir(parents = True)

            ############################################################################################################
            # MATERIALIZE INPUT SNAPSHOT                                                                               #
            ############################################################################################################

            members = []

            for path, filename in zip(paths, slot_utils.filenames(paths)):

                target = destination / filename
                shutil.copy2(path, target)
                members.append(filename)

            common.write_json(destination / 'manifest.json', dict(schema_version = 1, files = members))
            target = destination

            ############################################################################################################
            # VALIDATE AND RECORD SNAPSHOT                                                                             #
            ############################################################################################################

            for declaration in slots:
                pf.check_path(target, pf.Slot.model_validate(declaration))

            results[name] = dict(path = str(target), digest = fingerprint(target), binding = binding)

        return results

    ####################################################################################################################

    @staticmethod
    def check_inputs(inputs: dict) -> None:
        """Refuse resume if the frozen input snapshot has changed."""

        for name, item in inputs.items():

            if item is not None and fingerprint(pathlib.Path(item['path'])) != item['digest']:
                raise ValueError(f'Input snapshot changed: {name}')

########################################################################################################################
