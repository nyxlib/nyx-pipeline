# -*- coding: utf-8 -*-
########################################################################################################################

import pathlib

########################################################################################################################

import nyx_pipeline.nyx_rpc.nyx_common as rpc
import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_task as task

########################################################################################################################

def get_root(service, run_id: str) -> pathlib.Path:
    """Resolve an existing run workspace by its server-assigned identity."""

    service.database.get('runs', run_id)

    return service.storage.root / common.check_id(run_id)

########################################################################################################################

def get_plan(service, run_id: str) -> dict:
    """Read the generated run plan once it exists."""

    path = get_root(service, run_id) / 'plan.json'

    if not path.exists():
        raise KeyError('Run plan is not available yet')

    return common.read_json(path)

########################################################################################################################

def list_runs(service, offset: int = 0, limit: int = 1000, search: str = ''):
    """List all submitted runs."""

    pipelines = {item['id']: item['name'] for item in service.database.list('pipelines')}

    records = []

    for item in service.database.list('runs'):

        id = item.get('pipeline_id', '')

        records.append(dict(item, pipeline_name = pipelines.get(id, id)))

    return rpc.list_records(list(reversed(records)), offset, limit, search)

########################################################################################################################

def create_run(service, body: dict):
    """Freeze inputs and queue execution of a published pipeline."""

    return service.submit_run(body)

########################################################################################################################

def get_run(service, run_id: str):
    """Read a persistent run state."""

    return service.database.get('runs', run_id)

########################################################################################################################

def delete_run(service, run_id: str, delete_data: bool = True):
    """Delete an inactive run and optionally its data."""

    service.delete_run(run_id, delete_data = delete_data)

########################################################################################################################

def cancel_run(service, run_id: str):
    """Cancel the selected run."""

    return service.execution.cancel(run_id)

########################################################################################################################

def resume_run(service, run_id: str):
    """Resume an interrupted or cancelled run."""

    return service.execution.resume(run_id, 'resume')

########################################################################################################################

def retry_run(service, run_id: str):
    """Retry a failed run using its frozen inputs."""

    return service.execution.resume(run_id, 'retry')

########################################################################################################################

def restart_run(service, run_id: str):
    """Submit a new run with the same version and original dataset bindings."""

    request = dict(service.database.get('runs', run_id)['request'])
    request.pop('scheduled_at', None)

    return service.submit_run(request)

########################################################################################################################

def force_run(service, run_id: str, body: dict):
    """Invalidate selected leaves and their affected descendants."""

    return service.execution.force(run_id, body['nodes'])

########################################################################################################################

def get_graph(service, run_id: str, expanded: bool = False):
    """Return the original or compiled frozen task graph."""

    record = common.read_json(get_root(service, run_id) / 'pipeline.json')

    return record['expanded' if expanded else 'graph']

########################################################################################################################

def list_tasks(service, run_id: str):
    """Read task states and preserved attempts."""

    return service.execution.tasks(run_id)

########################################################################################################################

def list_artifacts(service, run_id: str):
    """Inventory published artifacts without rereading scientific data during polling."""

    plan = get_plan(service, run_id)
    root = get_root(service, run_id)
    result = []

    ####################################################################################################################
    # COLLECT VERIFIED PRODUCTS                                                                                        #
    ####################################################################################################################

    for node in plan['tasks'].values():

        if task.check_receipt(node, verify_content = False):

            for name, value in node['paths'].items():

                relative = pathlib.Path(value).relative_to(root).as_posix()
                result.append(dict(id = common.digest(relative), task_id = node['id'], slot = name,
                                   type = node['outputs'][name]['type'], path = relative,
                                   targets = [key for key, path in plan['outputs'].items() if path == value]))

    return result

########################################################################################################################

def get_artifact_path(service, run_id, artifact_id):
    """Resolve only an artifact returned by the verified inventory."""

    for artifact in list_artifacts(service, run_id):

        if artifact['id'] == artifact_id:

            node = get_plan(service, run_id)['tasks'][artifact['task_id']]

            if not task.check_receipt(node):
                raise ValueError('Artifact failed integrity verification')

            return artifact, common.check_path(get_root(service, run_id), artifact['path'])

    raise KeyError(artifact_id)

########################################################################################################################

def get_artifact(service, run_id: str, artifact_id: str):
    """Inspect an artifact and its regular file members."""

    artifact, path = get_artifact_path(service, run_id, artifact_id)

    if path.is_dir():
        artifact['files'] = sorted(item.relative_to(path).as_posix() for item in path.rglob('*') if item.is_file())

    return artifact

########################################################################################################################

def download_artifact(service, run_id: str, artifact_id: str, member: str | None = None, offset: int = 0,
                      size: int = 262144, revision: str | None = None):
    """Return a bounded base64 chunk of a verified artifact or directory member."""

    _, path = get_artifact_path(service, run_id, artifact_id)

    if path.is_dir():

        if member is None:
            raise ValueError('Directory downloads require a relative member')

        path = common.check_path(path, member)

    if not path.is_file():
        raise ValueError('Not a regular file')

    return rpc.read_chunk(path, offset, size, revision)

########################################################################################################################

def list_logs(service, run_id: str):
    """List per-run and per-task log files."""

    return rpc.list_logs(get_root(service, run_id) / 'logs')

########################################################################################################################

def get_log(service, run_id: str, log_id: str, tail: int = 65536):
    """Tail one log selected by its opaque ID."""

    root = get_root(service, run_id) / 'logs'

    for log in rpc.list_logs(root):

        if log['id'] == log_id:

            path = common.check_path(root, log['path'])

            return rpc.read_log(path, tail)

    raise KeyError(log_id)

########################################################################################################################

def get_workflow(service, run_id: str):
    """Return the generated workflow and canonical execution plan."""

    return dict(plan = get_plan(service, run_id), snakefile = (get_root(service, run_id) / 'Snakefile').read_text())

########################################################################################################################

def get_manifest(service, run_id: str):
    """Return frozen provenance and current execution metadata."""

    root = get_root(service, run_id)

    return dict(
        pipeline = common.read_json(root / 'pipeline.json'),
        inputs = common.read_json(root / 'inputs.json'),
        run = get_run(service, run_id),
        tasks = list_tasks(service, run_id),
    )

########################################################################################################################
