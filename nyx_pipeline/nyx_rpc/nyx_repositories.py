# -*- coding: utf-8 -*-
########################################################################################################################

import nyx_pipeline.nyx_rpc.nyx_common as rpc
import nyx_pipeline.nyx_common as common
import nyx_pipeline_pf as pf

########################################################################################################################

def list_repositories(service, offset: int = 0, limit: int = 1000):
    """List all registered Git origins."""

    return rpc.list_records(service.database.list('repositories'), offset, limit)

########################################################################################################################

def create_repository(service, body: dict):
    """Register and trust a repository origin explicitly."""

    return service.repositories.register(body['id'], body['URL'])

########################################################################################################################

def get_repository(service, repository_id: str):
    """Inspect the registered origin."""

    return service.database.get('repositories', repository_id)

########################################################################################################################

def delete_repository(service, repository_id: str):
    """Remove an origin only if no installations remain."""

    service.delete_repository(repository_id)

########################################################################################################################

def list_refs(service, repository_id: str | None = None, URL: str | None = None):
    """List remote branches and tags."""

    return service.repositories.refs(repository_id, URL)

########################################################################################################################

def list_revisions(service, repository_id: str):
    """List installed revisions and their individual PF identities."""

    service.database.get('repositories', repository_id)

    return [record for record in service.database.list('installations') if record['repository_id'] == repository_id and record['state'] == 'READY']

########################################################################################################################

def create_revision(service, body: dict, repository_id: str | None = None):
    """Queue installation by Git URL or a previously registered repository ID."""

    url = body.get('URL')
    reference = pf.Reference.model_validate(body['ref'])

    if (repository_id is None) == (url is None):
        raise ValueError('Provide either a repository ID or a Git URL')

    if repository_id is not None:
        service.database.get('repositories', repository_id)

    else:
        url = service.repositories.check_url(url)

    return service.operations.submit('repository.install', repository_id or url, service.repositories.install,
                                     repository_id, reference, url)

########################################################################################################################

def get_installation(service, installation_id: str):
    """Inspect one immutable installed PF."""

    return service.get_installation(installation_id)

########################################################################################################################

def get_dependencies(service, installation_id: str):
    """Return the complete locked transitive dependency graph."""

    pending = [installation_id]
    result = {}

    while pending:

        id = pending.pop()

        if id not in result:

            record = service.get_installation(id)
            result[id] = record
            pending.extend(item['installation_id'] for item in record['dependencies'].values())

    return result

########################################################################################################################

def list_pfs(service, installation_id: str):
    """Return the descriptor associated with this installation."""

    return [service.get_installation(installation_id)['descriptor']]

########################################################################################################################

def delete_installation(service, installation_id: str):
    """Retire an installation while preserving retention references."""

    service.delete_installation(installation_id)

########################################################################################################################

def get_operation(service, operation_id: str):
    """Read the state of an administrative operation."""

    return service.database.get('operations', operation_id)

########################################################################################################################

def cancel_operation(service, operation_id: str):
    """Cancel a pending administrative operation."""

    return service.operations.cancel(operation_id)

########################################################################################################################

def get_operation_logs(service, operation_id: str, tail: int = 65536):
    """Read bounded operation diagnostics."""

    service.database.get('operations', operation_id)
    path = service.operations.root / f'{common.check_id(operation_id)}.log'

    return rpc.read_log(path, tail) if path.exists() else ''

########################################################################################################################

