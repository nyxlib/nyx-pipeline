# -*- coding: utf-8 -*-
########################################################################################################################

import datetime
import json
import logging
import os
import pathlib
import re
import shutil
import types

########################################################################################################################

import nyx_pipeline_pf.nyx_descriptor as descriptor_model
import nyx_pipeline_pf.nyx_slot as slot

########################################################################################################################

class Context:
    """Resolved task configuration and isolated scientific working context.

    The environment attribute is a read-only snapshot of the effective process
    environment, including inherited workflow and node bindings.
    Values may contain credentials and must not be logged.
    """

    ####################################################################################################################

    def __init__(
        self,
        config: dict,
        descriptor: descriptor_model.Descriptor,
        workdir: pathlib.Path,
        logger: logging.Logger,
        threads: int
    ) -> None:
        """Validate input bindings and expose typed paths and parameters.

        Parameters
        ----------
        config : dict
            Resolved task configuration, including slot paths and event metadata.
        descriptor : contract.Descriptor
            Public contract of the executable PF.
        workdir : pathlib.Path
            Private working directory of the current attempt.
        logger : logging.Logger
            Logger associated with the current attempt.
        threads : int
            Number of allocated CPU threads.
        """

        ################################################################################################################
        # VALIDATE CONFIGURATION                                                                                       #
        ################################################################################################################

        if not isinstance(config, dict) or config.get('schema_version') != 1:
            raise ValueError('Unsupported configuration schema')

        ################################################################################################################
        # INITIALIZE CONTEXT                                                                                           #
        ################################################################################################################

        self.config = config
        self.workdir = workdir
        self.logger = logger
        self.threads = threads
        self.started_at = datetime.datetime.now(datetime.timezone.utc)

        self.environment = types.MappingProxyType(dict(os.environ))

        self.parameters = descriptor.effective_parameters(config.get('parameters', {}))

        self.inputs: dict[str, pathlib.Path | None] = {}
        self.outputs: dict[str, pathlib.Path] = {}

        if not isinstance(config.get('inputs'), dict) or not isinstance(config.get('outputs'), dict):
            raise ValueError('Input and output bindings must be objects')

        if set(config['inputs']) - set(descriptor.inputs) or set(config['outputs']) != set(descriptor.outputs):
            raise ValueError('Invalid configuration slots')

        ################################################################################################################
        # RESOLVE INPUTS                                                                                               #
        ################################################################################################################

        for name, input_slot in descriptor.inputs.items():

            value = config['inputs'].get(name)

            if value is None:

                if input_slot.required:
                    raise ValueError(f'Missing input: {name}')

                self.inputs[name] = None

            else:

                path = pathlib.Path(value)

                slot.check_path(path, input_slot, allow_references = name in config.get('reference_inputs', []))

                self.inputs[name] = path

        ################################################################################################################
        # RESOLVE OUTPUTS                                                                                              #
        ################################################################################################################

        for name in descriptor.outputs:

            path = pathlib.Path(config['outputs'][name])

            path.parent.mkdir(parents = True, exist_ok = True)

            self.outputs[name] = path

    ####################################################################################################################

    def files(self, name: str) -> list[pathlib.Path]:
        """Resolve the ordered members of an input collection.

        Parameters
        ----------
        name : str
            Name of a bound input collection slot.

        Returns
        -------
        list[pathlib.Path]
            Paths in the order declared by the collection manifest.
        """

        path = self.inputs[name]

        if path is None:
            return []

        return [path / member for member in slot.read_collection(
            path, allow_references = name in self.config.get('reference_inputs', []))]

    ####################################################################################################################

    def collection(self, name: str) -> list[pathlib.Path]:
        """Return input files (compatibility alias for files)."""

        return self.files(name)

    ####################################################################################################################

    def publish(self, name: str, paths) -> None:
        """Publish an ordered list of regular files into a local output collection."""

        output = self.outputs[name]
        paths = [pathlib.Path(path) for path in paths]
        output.mkdir(parents = True, exist_ok = True)
        names = slot.filenames(paths)

        for path, filename in zip(paths, names):

            if not path.is_file() or path.is_symlink():
                raise ValueError(f'Invalid output file: {path}')

            destination = output / filename

            if path.resolve() != destination.resolve():

                if destination.exists() or destination.is_symlink():
                    raise ValueError(f'Output already exists: {destination}')

                shutil.copy2(path, destination)

        (output / 'manifest.json').write_text(json.dumps(dict(schema_version = 1, files = names)),
                                               encoding = 'utf-8')

    ####################################################################################################################

    def filename(
        self,
        kind: str,
        extension: str,
        *,
        timestamp: bool = True,
        index: int | None = None,
        prefix: str = '',
        suffix: str = '',
    ) -> str:
        """Generate a portable filename using the start time of this PF attempt.

        Parameters
        ----------
        kind : str
            Product type, for example 'master_dark'.
        extension : str
            File suffix beginning with a dot, for example '.fits' or '.tar.gz'.
        timestamp : bool
            Include the UTC attempt timestamp, with microsecond precision.
        index : int or None
            Optional non-negative sequence number, padded to six digits.
        prefix : str
            Optional prefix preceding the product type.
        suffix : str
            Optional suffix following the timestamp and sequence number.

        Returns
        -------
        str
            A basename, not a path. Identical arguments within one attempt give
            the same result; use distinct indices for multiple products.
        """

        ################################################################################################################
        # VALIDATE NAME COMPONENTS                                                                                     #
        ################################################################################################################

        if not kind or any(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', value) is None
                           for value in (kind, prefix, suffix) if value):
            raise ValueError('Invalid filename component')

        if re.fullmatch(r'\.[A-Za-z0-9][A-Za-z0-9._-]*', extension) is None:
            raise ValueError('Invalid filename extension')

        if type(timestamp) is not bool or (index is not None and (type(index) is not int or index < 0)):
            raise ValueError('Invalid timestamp flag or filename index')

        ################################################################################################################
        # ASSEMBLE THE BASENAME                                                                                        #
        ################################################################################################################

        parts = [prefix, kind]

        if timestamp:
            parts.append(self.started_at.strftime('%Y%m%dT%H%M%S%fZ'))

        if index is not None:
            parts.append(f'{index:06d}')

        parts.append(suffix)

        return '_'.join(part for part in parts if part) + extension

    ####################################################################################################################

    def progress(self, percent: float, message: str = '') -> None:
        """Append a structured progress event to the current attempt spool.

        Parameters
        ----------
        percent : float
            Percentage of the current PF completed, between zero and one hundred.
        message : str
            Optional human-readable description of the current processing stage.
        """

        if not 0 <= percent <= 100:
            raise ValueError('Progress must be between 0 and 100')

        ################################################################################################################
        # BUILD PROGRESS EVENT                                                                                         #
        ################################################################################################################

        event = dict(
            timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat(),
            event = 'task.progress',
            level = 'INFO',
            progress = percent,
            message = message,
            schema_version = 1,
        )

        for key in ('run_id', 'task_id', 'attempt', 'pf', 'installation_id'):
            event[key] = self.config.get(key)

        ################################################################################################################
        # PUBLISH PROGRESS EVENT                                                                                       #
        ################################################################################################################

        if self.config.get('events'):

            with open(self.config['events'], 'a', encoding = 'utf-8') as stream:
                stream.write(json.dumps(event, allow_nan = False) + '\n')

        self.logger.info('%.1f%% %s', percent, message)

########################################################################################################################
