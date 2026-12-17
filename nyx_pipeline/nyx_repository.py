# -*- coding: utf-8 -*-
########################################################################################################################

import logging
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tomllib
import urllib.parse
import venv

import pydantic

########################################################################################################################

import nyx_pipeline.nyx_common as common
import nyx_pipeline_pf as pf

########################################################################################################################

class Entry(pf.Model):
    """A declared executable repository entry."""

    id: pf.Identifier
    kind: str
    entry: str
    dependencies: dict[pf.Identifier, pf.Dependency] = pydantic.Field(default_factory = dict)

########################################################################################################################

class Manifest(pf.Model):
    """Static repository bootstrap contract."""

    schema_version: int = 1
    id: pf.Identifier
    name: str
    description: str = ''
    processing_functions: list[Entry]

    ####################################################################################################################

    @pydantic.model_validator(mode = 'after')
    def validate_manifest(self):
        """Reject duplicate entries and unsupported kinds."""

        ids = [entry.id for entry in self.processing_functions]

        if self.schema_version != 1 or len(ids) != len(set(ids)) or not ids:
            raise ValueError('Invalid repository manifest')

        if any(entry.kind != 'executable' for entry in self.processing_functions):
            raise ValueError('Only executable PFs are supported')

        return self

########################################################################################################################

class RepositoryManager:
    """Resolve immutable Git revisions and install complete dependency closures."""

    ####################################################################################################################

    def __init__(self, config, database):
        """Initialize the repository storage and installation lock."""

        self.config = config
        self.database = database
        self.root = config.root / 'repositories'
        self.root.mkdir(parents = True, exist_ok = True)
        self.lock = threading.RLock()

        for record in self.database.list('repositories'):
            if record.get('automatic'):
                self.remove_unused(record['id'])

        self.cleanup_uninstalled()

    ####################################################################################################################

    def check_url(self, url: str) -> str:
        """Accept only explicitly configured Git transports and hosts."""

        if not isinstance(url, str) or not url:
            raise ValueError('A Git URL is required')

        parsed = urllib.parse.urlsplit(url)

        if self.config.local_repositories and parsed.scheme == 'file' and not parsed.netloc:

            path = pathlib.Path(urllib.parse.unquote(parsed.path)).resolve()

            if path.is_dir():
                return path.as_uri()

        if parsed.scheme not in ('https', 'ssh') or parsed.hostname not in self.config.git_hosts:
            raise ValueError('Git origin is not approved')

        if parsed.password or (parsed.username and parsed.scheme == 'https') or parsed.query or parsed.fragment:
            raise ValueError('Credentials and query strings are forbidden in Git URLs')

        return url

    ####################################################################################################################

    def register(self, id: str, url: str, automatic: bool = False) -> dict:
        """Register a trusted origin, distinguishing explicit approval from installation discovery."""

        common.check_id(id)
        url = self.check_url(url)

        with self.lock:

            if any(item['repository_id'] == id and item.get('URL', url) != url
                   for item in self.database.list('installations')):
                raise ValueError('Repository identity is already bound to another origin')

            try:
                existing = self.database.get('repositories', id)

            except KeyError:
                return self.database.put('repositories', dict(id = id, URL = url, automatic = automatic), create = True)

            if existing['URL'] != url:
                raise ValueError('Repository identity is already bound to another origin')

            if not automatic and existing.get('automatic'):
                existing['automatic'] = False

                return self.database.put('repositories', existing)

            return existing

    ####################################################################################################################

    def remove_unused(self, id: str) -> None:
        """Remove an automatically registered origin when no installed PF uses it."""

        with self.lock:

            try:
                record = self.database.get('repositories', id)

            except KeyError:
                return

            if record.get('automatic') and not any(item['repository_id'] == id and item['state'] == 'READY'
                                                   for item in self.database.list('installations')):
                self.database.delete('repositories', id)

    ####################################################################################################################

    def cleanup_uninstalled(self) -> None:
        """Remove retired environments only when no live or historical identity needs them."""

        with self.lock:

            records = self.database.list('installations')
            retained = self.database.retained_installations()
            protected = {item.get('path') for item in records
                         if item.get('state') == 'READY' or item['id'] in retained}
            retired = {item.get('path') for item in records if item.get('state') == 'UNINSTALLED'}

            for path in retired - protected:

                if path:
                    root = pathlib.Path(path)

                    try:
                        if (root.is_dir() and not root.is_symlink() and root.resolve() != self.root.resolve() and
                                root.resolve().is_relative_to(self.root.resolve())):
                            shutil.rmtree(root)

                    except OSError:
                        logging.exception('Unable to remove unused PF environment: %s', root)

    ####################################################################################################################

    def git(self, args: list[str], cwd = None) -> str:
        """Execute Git with explicit protocol policy and no shell."""

        env = dict(
            os.environ,
            GIT_TERMINAL_PROMPT = '0',
            GIT_CONFIG_NOSYSTEM = '1',
            GIT_CONFIG_GLOBAL = '/dev/null',
            GIT_ALLOW_PROTOCOL = 'https:ssh:file' if self.config.local_repositories else 'https:ssh',
        )

        return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null', *args], cwd = cwd, env = env,
                                       stderr = subprocess.PIPE, text = True, timeout = 120).strip()

    ####################################################################################################################

    def refs(self, id: str | None = None, url: str | None = None) -> list[dict]:
        """List branch and tag references without requiring prior registration."""

        if (id is None) == (url is None):
            raise ValueError('Provide either a repository ID or a Git URL')

        if id is not None:
            url = self.database.get('repositories', id)['URL']

        url = self.check_url(url)
        result = []

        for line in self.git(['ls-remote', '--heads', '--tags', url]).splitlines():

            commit, ref = line.split('\t', 1)

            if not ref.endswith('^{}'):
                result.append(dict(commit = commit, ref = ref))

        return result

    ####################################################################################################################

    def install(self, id: str | None, ref: pf.Reference, url: str | None = None) -> dict:
        """Resolve an origin and its PF closure, discovering its manifest ID when needed."""

        if (id is None) == (url is None):
            raise ValueError('Provide either a repository ID or a Git URL')

        with self.lock, tempfile.TemporaryDirectory(dir = self.root) as temporary:

            ############################################################################################################
            # INITIALIZE RESOLUTION STATE                                                                              #
            ############################################################################################################

            sources = {}
            nodes = {}
            active = set()
            root = pathlib.Path(temporary)

            ############################################################################################################

            def source(repository_id, reference, url = None):
                """Fetch one immutable source snapshot per requested reference."""

                if repository_id is not None:
                    url = self.database.get('repositories', repository_id)['URL']

                url = self.check_url(url)
                key = (url, reference.type, reference.value)

                if key not in sources:

                    ####################################################################################################
                    # FETCH SOURCE AND READ MANIFEST                                                                   #
                    ####################################################################################################

                    path = root / common.new_id()
                    path.mkdir()
                    self.git(['init', '-q'], path)
                    revision = {'branch': 'refs/heads/', 'tag': 'refs/tags/', 'commit': ''}[reference.type]
                    self.git(['fetch', '--no-tags', '--depth=1', url, revision + reference.value], path)
                    commit = self.git(['rev-parse', 'FETCH_HEAD^{commit}'], path)
                    self.git(['checkout', '--detach', commit], path)
                    manifest = Manifest.model_validate_json((path / 'repository.json').read_text())

                    for entry in manifest.processing_functions:
                        common.check_path(path, entry.entry)

                    sources[key] = dict(
                        repository_id = manifest.id,
                        URL = url,
                        commit = commit,
                        path = path,
                        manifest = manifest,
                        ref = reference.model_dump(),
                    )

                snapshot = sources[key]

                if repository_id is not None and snapshot['repository_id'] != repository_id:
                    raise ValueError(f"Unexpected repository ID: {snapshot['repository_id']}")

                return snapshot

            ############################################################################################################

            def resolve(snapshot, pf_id, depth = 0):
                """Traverse exact PF dependencies, rejecting active-stack cycles."""

                ########################################################################################################
                # CHECK DEPENDENCY IDENTITY                                                                            #
                ########################################################################################################

                key = (snapshot['repository_id'], snapshot['commit'], pf_id)

                if depth > 32 or len(nodes) > 10000:
                    raise ValueError('Dependency closure limit exceeded')

                if key in active:
                    raise ValueError(f'Dependency cycle: {key}')

                if key in nodes:
                    return key

                ########################################################################################################
                # RESOLVE DIRECT DEPENDENCIES                                                                          #
                ########################################################################################################

                active.add(key)
                entries = {entry.id: entry for entry in snapshot['manifest'].processing_functions}

                if pf_id not in entries:
                    raise ValueError(f'Unknown dependency PF: {key}')

                entry = entries[pf_id]
                dependencies = {}

                for alias, dependency in entry.dependencies.items():

                    if dependency.local_pf is not None:
                        target = resolve(snapshot, dependency.local_pf, depth + 1)

                    else:

                        origin = self.database.get('repositories', dependency.repository)

                        if origin['URL'] != self.check_url(dependency.URL):
                            raise ValueError('Dependency origin must be separately registered and approved')

                        target = resolve(source(dependency.repository, dependency.ref), dependency.pf, depth + 1)

                    dependencies[alias] = target

                ########################################################################################################
                # REGISTER RESOLVED DEPENDENCY                                                                         #
                ########################################################################################################

                nodes[key] = dict(snapshot = snapshot, entry = entry, dependencies = dependencies)
                active.remove(key)

                return key

            ############################################################################################################
            # RESOLVE REPOSITORY CLOSURE                                                                               #
            ############################################################################################################

            snapshot = source(id, ref, url)

            repository_id = snapshot['repository_id']
            self.register(repository_id, snapshot['URL'], automatic = True)

            try:

                for entry in snapshot['manifest'].processing_functions:
                    resolve(snapshot, entry.id)

                return self.materialize(nodes, snapshot)

            finally:
                self.remove_unused(repository_id)

    ####################################################################################################################

    def resolve_sdk(self, version: str) -> str:
        """Resolve the SDK requirement and reject an obsolete local SDK checkout."""

        if self.config.sdk_path is None:
            return f'nyx-pipeline-pf=={version}'

        ################################################################################################################
        # CHECK LOCAL SDK PATH                                                                                         #
        ################################################################################################################

        path = self.config.sdk_path.resolve()

        if not path.exists():
            raise ValueError(f'Configured sdk_path does not exist: {path}')

        ################################################################################################################
        # CHECK LOCAL SDK VERSION                                                                                      #
        ################################################################################################################

        if path.is_dir():

            manifest = path / 'pyproject.toml'

            if not manifest.is_file():
                raise ValueError(f'Configured sdk_path has no pyproject.toml: {path}')

            with manifest.open('rb') as stream:
                project = tomllib.load(stream).get('project', {})

            if project.get('name') != 'nyx-pipeline-pf':
                raise ValueError(f'Configured sdk_path is not a Nyx Pipeline PF SDK: {path}')

            installed = project.get('version')

            if installed != version:
                raise ValueError(f'Configured sdk_path contains SDK {installed}, but server requires {version}: {path}. '
                                 'Update sdk_path in the server configuration to the matching SDK checkout.')

        return str(path)

    ####################################################################################################################

    def install_packages(self, interpreter: pathlib.Path, path: pathlib.Path, sdk: str) -> None:
        """Install the SDK and PF together, preserving pip's failure diagnostic."""

        result = subprocess.run(
            [str(interpreter), '-m', 'pip', 'install', '--no-input', sdk, str(path / 'source')],
            stdout = subprocess.PIPE,
            stderr = subprocess.STDOUT,
            text = True,
            errors = 'replace',
            timeout = 900,
            cwd = path
        )

        if result.returncode != 0:

            # Avoid exposing URL credentials in operation logs; retain the final resolver diagnostics.
            output = re.sub(r'(?i)(https?://)[^/\s@]+@', r'\1***@', result.stdout or '').strip()
            output = output[-8192:]

            raise RuntimeError(f'PF package installation failed (pip exit code {result.returncode}):\n{output}')

    ####################################################################################################################

    def materialize(self, nodes: dict, snapshot: dict) -> dict:
        """Build environments and register validated PFs in dependency order."""

        ################################################################################################################
        # INITIALIZE INSTALLATION STATE                                                                                #
        ################################################################################################################

        sdk_version = pf.__version__

        installed = {}
        environments = {}
        created = []
        records = []

        retained = self.database.retained_installations()
        protected = {record.get('path') for record in self.database.list('installations')
                     if record['state'] == 'READY' or record['id'] in retained}

        try:

            for key, node in nodes.items():

                ########################################################################################################
                # RESOLVE IMMUTABLE INSTALLATION ID                                                                    #
                ########################################################################################################

                repository_id, commit, pf_id = key
                entry = node['entry']
                dependencies = {alias: installed[target] for alias, target in node['dependencies'].items()}
                installation_id = common.digest([repository_id, commit, pf_id, dependencies, sdk_version])

                try:
                    previous = self.database.get('installations', installation_id)

                    if previous['state'] == 'READY':
                        installed[key] = dict(installation_id = installation_id, pf = pf_id)
                        continue

                    if (previous['path'] in protected and pathlib.Path(previous['entry']).is_file() and
                            pathlib.Path(previous['interpreter']).is_file()):
                        records.append(dict(previous, state = 'READY'))
                        installed[key] = dict(installation_id = installation_id, pf = pf_id)
                        continue

                    if installation_id in retained:
                        raise ValueError('Retained PF environment is missing; restore its original files before reinstalling')

                except KeyError:
                    pass

                ########################################################################################################
                # PREPARE SOURCE AND ENVIRONMENT                                                                       #
                ########################################################################################################

                source_key = (repository_id, commit)

                if source_key not in environments:

                    environment_id = common.digest([repository_id, commit, common.new_id()])
                    path = self.root / repository_id / commit / environment_id
                    path.mkdir(parents = True)
                    created.append(path)
                    shutil.copytree(node['snapshot']['path'], path / 'source', ignore = shutil.ignore_patterns('.git'))
                    interpreter = None
                    packages = ''

                    if self.config.development:

                        interpreter = pathlib.Path(sys.executable)

                    else:

                        sdk = self.resolve_sdk(sdk_version)

                        venv.EnvBuilder(with_pip = True).create(path / 'venv')
                        interpreter = path / 'venv' / 'bin' / 'python'

                        self.install_packages(interpreter, path, sdk)

                        ################################################################################################
                        # VERIFY SDK VERSION                                                                       #
                        ################################################################################################

                        version = subprocess.check_output(
                            [str(interpreter), '-I', '-c',
                             "from importlib.metadata import version; print(version('nyx-pipeline-pf'))"],
                            text = True, timeout = 30
                        ).strip()

                        if version != sdk_version:
                            raise ValueError(f'Expected PF SDK {sdk_version}, installed {version}')

                        packages = subprocess.check_output([str(interpreter), '-m', 'pip', 'freeze'], text = True)

                    environments[source_key] = (path, interpreter, packages)

                ########################################################################################################
                # LOAD PF DESCRIPTOR                                                                                   #
                ########################################################################################################

                path, interpreter, packages = environments[source_key]
                entry_path = common.check_path(path / 'source', entry.entry)

                output = subprocess.check_output([str(interpreter), str(entry_path), '--describe'],
                                                 cwd = path / 'source', timeout = 30, text = True)
                descriptor = pf.Descriptor.model_validate_json(output)

                ########################################################################################################
                # VERIFY AND STAGE INSTALLATION                                                                        #
                ########################################################################################################

                if ((descriptor.id, descriptor.kind, descriptor.dependencies) !=
                        (entry.id, entry.kind, entry.dependencies)):
                    raise ValueError(f'PF descriptor disagrees with bootstrap manifest: {entry.id}')

                record = dict(
                    id = installation_id,
                    repository_id = repository_id,
                    commit = commit,
                    URL = node['snapshot']['URL'],
                    ref = node['snapshot']['ref'],
                    state = 'READY',
                    path = str(path),
                    entry = str(entry_path),
                    interpreter = str(interpreter or ''),
                    packages = packages,
                    sdk_version = sdk_version,
                    descriptor = descriptor.model_dump(mode = 'json'),
                    dependencies = dependencies,
                )
                records.append(record)
                installed[key] = dict(installation_id = installation_id, pf = pf_id)

            ############################################################################################################
            # VALIDATE THE ENTIRE CLOSURE BEFORE PUBLISHING IT                                                         #
            ############################################################################################################

            self.database.publish('installations', [(record, [item['installation_id']
                                  for item in record['dependencies'].values()]) for record in records], reactivate = True)

            return dict(repository_id = snapshot['repository_id'], commit = snapshot['commit'],
                        installations = [value for key, value in installed.items()
                                         if key[:2] == (snapshot['repository_id'], snapshot['commit'])])

        except BaseException:

            # Only remove unregistered environments; published records must remain recoverable.

            ############################################################################################################
            # ROLL BACK UNPUBLISHED ENVIRONMENTS                                                                       #
            ############################################################################################################

            registered = {record['path'] for record in self.database.list('installations')}

            for path in created:

                if str(path) not in registered:
                    shutil.rmtree(path, ignore_errors = True)

            raise

########################################################################################################################
