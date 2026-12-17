# -*- coding: utf-8 -*-
########################################################################################################################

import fcntl
import shutil
import threading

########################################################################################################################

import nyx_pipeline.nyx_builtin as builtin
import nyx_pipeline.nyx_catalog as catalog
import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_database as database
import nyx_pipeline.nyx_execution as execution
import nyx_pipeline.nyx_graph as graph
import nyx_pipeline.nyx_operation as operation
import nyx_pipeline.nyx_repository as repository
import nyx_pipeline.nyx_storage as storage
import nyx_pipeline_pf as pf

########################################################################################################################

class Service:
    """Application service independent of the MQTT transport."""

    ####################################################################################################################

    def __init__(self, config):
        """Acquire the exclusive scheduler lock and initialize managers."""

        ################################################################################################################
        # ACQUIRE SERVER LOCK                                                                                          #
        ################################################################################################################

        self.config = config
        self.config.root.mkdir(parents = True, exist_ok = True)
        self.lockfile = (config.root / '.server.lock').open('a')
        fcntl.flock(self.lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.lock = threading.RLock()

        ################################################################################################################
        # INITIALIZE MANAGERS                                                                                          #
        ################################################################################################################

        self.database = database.Database(config.root / 'database' / 'pipeline.sqlite')
        self.database.remove_composites(execution.process_alive)
        builtin.register(self.database)
        self.catalogs = catalog.CatalogManager(config, self.database)
        self.repositories = repository.RepositoryManager(config, self.database)
        self.storage = storage.StorageManager(config, self.database)
        self.operations = operation.OperationManager(self.database, config.root)
        self.execution = execution.ExecutionManager(config, self.database, self.storage)

    ####################################################################################################################

    def start(self) -> None:
        """Start the execution scheduler."""

        self.execution.start()

    ####################################################################################################################

    def close(self) -> None:
        """Close background services and release the exclusive lock."""

        self.execution.close()
        self.operations.close()
        self.lockfile.close()

    ####################################################################################################################

    def get_installation(self, id: str) -> dict:
        """Resolve an installation record from its immutable identity."""

        record = self.database.get('installations', id)

        if record['descriptor'].get('kind', 'executable') == 'executable':

            try:
                record['descriptor'] = pf.Descriptor.model_validate(record['descriptor']).model_dump(mode = 'json')

            except ValueError:
                pass  # Preserve obsolete installation metadata for inspection and removal.

        return record

    ####################################################################################################################

    def list_pfs(self, include_uninstalled: bool = False) -> list[dict]:
        """List installed descriptors and optionally the contracts of retired PFs."""

        result = []

        for item in self.database.list('installations'):

            if item['descriptor'].get('kind', 'executable') != 'executable':
                continue

            if not include_uninstalled and item['state'] != 'READY':
                continue

            if item.get('sdk_version') not in (None, pf.__version__) and not item['id'].startswith('nyx.builtin.'):
                continue

            try:
                descriptor = pf.Descriptor.model_validate(item['descriptor']).model_dump(mode = 'json')

            except ValueError:
                continue

            result.append(dict(installation_id = item['id'], repository_id = item['repository_id'],
                               commit = item['commit'], installed = item['state'] == 'READY', descriptor = descriptor))

        return result

    ####################################################################################################################

    def get_pf(self, installation_id: str, pf: str) -> dict:
        """Read an exact PF descriptor and reject mismatched identities."""

        record = self.get_installation(installation_id)

        if (record['descriptor']['id'] != pf or
                record['descriptor'].get('kind', 'executable') != 'executable'):
            raise KeyError(pf)

        return record['descriptor']

    ####################################################################################################################

    def validate_graph(self, value: dict) -> dict:
        """Parse and validate a graph independently of the execution engine."""

        with self.repositories.lock:

            return graph.GraphCompiler(self.get_installation).compile(self.resolve_graph(value))

    ####################################################################################################################

    def matching_installations(self, descriptor, installation_id = None) -> list[dict]:
        """Find ready installations matching the complete normalized PF contract."""

        contract = descriptor.model_dump(mode = 'json')

        return [item for item in self.list_pfs()
                if (installation_id is None or item['installation_id'] == installation_id)
                and item['descriptor'] == contract
                and self.get_installation(item['installation_id'])['state'] == 'READY']

    ####################################################################################################################

    def resolve_graph(self, value: dict):
        """Resolve pending PFs without changing their saved draft or guessing an ambiguous identity."""

        model = pf.Graph.model_validate(value)

        for node in model.nodes:

            if node.pending_descriptor is not None:

                descriptor = node.pending_descriptor

                if node.pf != descriptor.id:
                    raise graph.GraphValidationError([graph.node_diagnostic(node, 'PF identity mismatch', 'INVALID_PF', descriptor)])

                installation_id = None if node.installation_id.startswith('pending.') else node.installation_id
                matches = self.matching_installations(descriptor, installation_id)

                if len(matches) != 1:
                    raise graph.GraphValidationError([graph.node_diagnostic(node, 'PF not installed or ambiguous',
                                                                           'INVALID_PF', descriptor)])

                node.installation_id = matches[0]['installation_id']
                node.pending_descriptor = None

        return model

    ####################################################################################################################

    def add_pf(self, descriptor: dict, pipeline_id: str | None = None, name: str | None = None,
               installation_id: str | None = None, parameters: dict | None = None) -> dict:
        """Append one PF to the latest draft, or create a new workflow, without installing code."""

        descriptor = pf.Descriptor.model_validate(descriptor)

        if installation_id is not None:
            pf.Node(id = 'check', installation_id = installation_id, pf = descriptor.id)

            if installation_id.startswith('pending.'):
                raise ValueError('Reserved installation identifier')

        if name is not None and not isinstance(name, str):
            raise ValueError('Workflow name must be a string')

        if parameters is not None and not isinstance(parameters, dict):
            raise ValueError('Parameters must be an object')

        if (pipeline_id is None) == (name is None) or (name is not None and not name.strip()):
            raise ValueError('Select an existing workflow or provide a new workflow name')

        with self.lock, self.repositories.lock:

            ############################################################################################################
            # RESOLVE INSTALLATION AND PARAMETERS                                                                      #
            ############################################################################################################

            matches = self.matching_installations(descriptor, installation_id)
            installed = len(matches) == 1
            values = {}

            for key, declaration in descriptor.parameters.items():

                value = declaration.default

                if value is None and declaration.type == 'bool':
                    value = False
                elif value is None and declaration.type == 'enum':
                    value = declaration.choices[0]

                values[key] = value

            for key, value in (parameters or {}).items():

                if key not in descriptor.parameters:
                    raise ValueError(f'Unknown parameter: {key}')

                values[key] = descriptor.parameters[key].check(value)

            ############################################################################################################
            # APPEND TO THE CURRENT DRAFT                                                                              #
            ############################################################################################################

            if pipeline_id is not None:
                record = self.database.get('pipelines', pipeline_id)

                if record['archived']:
                    raise ValueError('Workflow is archived')

                draft = dict(record['draft'])
                draft['nodes'] = list(draft.get('nodes', []))
                pf.Graph.model_validate(draft)
            else:
                draft = pf.Graph(name = name.strip(), nodes = []).model_dump(mode = 'json')

            x = max((item.get('position', {}).get('x', index * 260) for index, item in enumerate(draft['nodes'])),
                    default = -260) + 280
            node = pf.Node(id = common.new_id(),
                           installation_id = matches[0]['installation_id'] if installed else
                                             installation_id or f'pending.{common.new_id()}',
                           pf = descriptor.id, parameters = values, position = dict(x = x, y = 80),
                           pending_descriptor = None if installed else descriptor)

            draft['nodes'].append(node.model_dump(mode = 'json'))
            pf.Graph.model_validate(draft)

            if pipeline_id is not None:
                record = self.update_pipeline(pipeline_id, draft, record['draft_revision'])
            else:
                record = self.create_pipeline(draft['name'], draft = draft)

            return dict(pipeline_id = record['id'], node_id = node.id, installed = installed,
                        draft_revision = record['draft_revision'])

    ####################################################################################################################

    def create_pipeline(self, name: str, description: str = '', draft: dict | None = None) -> dict:
        """Create an editable pipeline definition."""

        return self.database.put(
            'pipelines',
            dict(
                id = common.new_id(),
                name = name,
                description = description,
                draft = draft or dict(nodes = []),
                draft_revision = 1,
                archived = False,
            ),
            create = True,
        )

    ####################################################################################################################

    def update_pipeline(self, id: str, draft: dict, draft_revision: int, name: str | None = None,
                        description: str | None = None) -> dict:
        """Save a draft using optimistic concurrency."""

        with self.lock:

            record = self.database.get('pipelines', id)

            if record['archived'] or record['draft_revision'] != draft_revision:
                raise RuntimeError('Draft revision conflict')

            record.update(draft = draft, draft_revision = draft_revision + 1)

            if name is not None:
                record['name'] = name

            if description is not None:
                record['description'] = description

            return self.database.put('pipelines', record)

    ####################################################################################################################

    def set_pipeline_archived(self, id: str, archived: bool) -> dict:
        """Change workflow visibility without losing metadata or historical runs."""

        with self.lock:

            record = self.database.get('pipelines', id)

            if record['archived'] != archived:
                return self.database.update('pipelines', id, archived = archived,
                                            draft_revision = record['draft_revision'] + 1)

            return record

    ####################################################################################################################

    def purge_pipeline(self, id: str) -> None:
        """Remove an archived draft only when no published or execution history exists."""

        with self.lock, self.repositories.lock, self.database.lock:

            record = self.database.get('pipelines', id)

            if not record['archived']:
                raise RuntimeError('Archive the workflow before deleting it')

            if self.list_versions(id) or any(item['pipeline_id'] == id for item in self.database.list('runs')):
                raise RuntimeError('Workflow has published versions or execution history; keep it archived')

            self.database.delete('pipelines', id)

    ####################################################################################################################

    def list_versions(self, id: str) -> list[dict]:
        """List immutable versions belonging to a pipeline."""

        self.database.get('pipelines', id)

        runs = self.database.list('runs')

        return [dict(item, run_count = sum(run.get('version_id') == item['id'] or
                                           (run.get('pipeline_id') == id and run.get('version') == item['version'])
                                           for run in runs))
                for item in self.database.list('pipeline_versions') if item['pipeline_id'] == id]

    ####################################################################################################################

    def delete_version(self, id: str, version: int) -> None:
        """Delete an unused published version without reusing its number."""

        with self.lock, self.repositories.lock, self.execution.lock:

            self.database.delete_pipeline_version(id, version)

        self.repositories.cleanup_uninstalled()

    ####################################################################################################################

    def get_version(self, id: str, version: int) -> dict:
        """Return the selected published version."""

        return self.database.get('pipeline_versions', f'{id}.{version}')

    ####################################################################################################################

    @staticmethod
    def publication_graph(value: dict) -> dict:
        """Normalize a graph for publication comparison, excluding node placement."""

        result = pf.Graph.model_validate(value).model_dump(mode = 'json')

        for node in result['nodes']:
            node.pop('position', None)

            if node.get('pending_descriptor') is None:
                node.pop('pending_descriptor', None)

        return result

    ####################################################################################################################

    def publish_pipeline(self, id: str, draft_revision: int) -> dict:
        """Publish a changed graph or return its latest immutable version."""

        with self.lock, self.repositories.lock:

            record = self.database.get('pipelines', id)

            if record['archived'] or record['draft_revision'] != draft_revision:
                raise RuntimeError('Draft revision conflict')

            ############################################################################################################
            # RESOLVE GRAPH                                                                                            #
            ############################################################################################################

            original = self.resolve_graph(record['draft']).model_dump(mode = 'json')

            for node in original['nodes']:
                node.pop('pending_descriptor', None)

            ############################################################################################################
            # COMPARE WITH LAST PUBLISHED VERSION                                                                       #
            ############################################################################################################

            versions = self.list_versions(id)
            latest = max(versions, key = lambda item: item['version'], default = None)

            if latest is not None:
                if common.digest(self.publication_graph(original)) == common.digest(self.publication_graph(latest['graph'])):
                    previous = self.get_version(id, latest['version'])

                    try:
                        graph.check_version(previous)
                    except ValueError:
                        pass
                    else:
                        return previous

            ############################################################################################################
            # VALIDATE CHANGES                                                                                         #
            ############################################################################################################

            expanded = self.validate_graph(original)
            dependencies = set(expanded['installations'])
            pending = list(dependencies)

            ############################################################################################################
            # RESOLVE TRANSITIVE INSTALLATIONS                                                                         #
            ############################################################################################################

            while pending:

                installation = self.get_installation(pending.pop())

                for item in installation['dependencies'].values():

                    target = item['installation_id']

                    if target not in dependencies:
                        dependencies.add(target)
                        pending.append(target)

            ############################################################################################################
            # PUBLISH IMMUTABLE VERSION                                                                                #
            ############################################################################################################

            expanded['installations'] = sorted(dependencies)
            version = 1 + max(record.get('version_high_water', 0),
                              max((item['version'] for item in versions), default = 0))
            lock = [self.get_installation(item) for item in expanded['installations']]
            result = dict(
                id = f'{id}.{version}',
                pipeline_id = id,
                version = version,
                graph = original,
                expanded = expanded,
                lock = lock,
                digest = common.digest([original, lock]),
            )
            result = self.database.publish('pipeline_versions', [(result, expanded['installations'])])[0]

            return result

    ####################################################################################################################

    def submit_run(self, request: dict) -> dict:
        """Submit an immutable pipeline version to the execution manager."""

        with self.repositories.lock:

            version = self.get_version(request['pipeline_id'], request['version'])

            for id in version['expanded']['installations']:

                record = self.get_installation(id)

                if record['state'] != 'READY':
                    raise ValueError(f"PF not installed: {record['descriptor']['name']}")

            return self.execution.submit(version, request)

    ####################################################################################################################

    def delete_installation(self, id: str) -> None:
        """Uninstall a PF without losing graph contracts, published versions or existing runs."""

        with self.lock, self.repositories.lock:

            if id in builtin.NATIVE:
                raise ValueError('Built-in PFs cannot be removed')

            ############################################################################################################
            # RETIRE THE PF AND ITS DEPENDANTS                                                                          #
            ############################################################################################################

            affected = self.database.uninstall(id)

            ############################################################################################################
            # REMOVE ONLY UNREFERENCED ENVIRONMENTS                                                                     #
            ############################################################################################################

            self.repositories.cleanup_uninstalled()

            for repository_id in {item['repository_id'] for item in affected}:
                self.repositories.remove_unused(repository_id)

    ####################################################################################################################

    def delete_repository(self, id: str) -> None:
        """Deregister an origin only after all of its installations are removed."""

        with self.repositories.lock:

            if any(item['repository_id'] == id and item['state'] == 'READY'
                   for item in self.database.list('installations')):
                raise ValueError('Repository still has installed PFs')

            self.database.delete('repositories', id)

    ####################################################################################################################

    def delete_run(self, id: str, delete_data: bool = True) -> None:
        """Delete an inactive run and optionally its isolated filesystem workspace."""

        with self.execution.lock:

            record = self.database.get('runs', common.check_id(id))

            if record['state'] not in execution.TERMINAL or execution.process_alive(record.get('worker') or {}):
                raise ValueError('Run is not terminal')

            ############################################################################################################
            # REMOVE ONLY THE PRIVATE WORKSPACE                                                                        #
            ############################################################################################################

            root = self.storage.root / id

            if root.is_symlink():
                raise ValueError('Run workspace must not be a symbolic link')

            if delete_data and root.exists():
                shutil.rmtree(root)

            self.database.delete('runs', id)

        self.repositories.cleanup_uninstalled()

    ####################################################################################################################

    def status(self) -> dict:
        """Return a common operational status and resource snapshot."""

        runs = self.database.list('runs')

        return dict(
            state = 'RUNNING',
            resources = self.execution.resources(),
            runs = {state: sum(item['state'] == state for item in runs)
                for state in ('SCHEDULED', 'QUEUED', *execution.ACTIVE, *execution.TERMINAL)},
            pfs = len(self.list_pfs()),
            pipelines = len(self.database.list('pipelines')),
        )

    ####################################################################################################################

