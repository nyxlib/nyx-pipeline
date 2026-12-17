# -*- coding: utf-8 -*-
########################################################################################################################

import pathlib
import tempfile

import pydantic

########################################################################################################################

import nyx_pipeline.nyx_rpc.nyx_common as rpc
import nyx_pipeline.nyx_compiler as compiler
import nyx_pipeline.nyx_environment as environment
import nyx_pipeline.nyx_graph as graph

########################################################################################################################

def list_pipelines(service, offset: int = 0, limit: int = 1000, search: str = '', summary: bool = False):
    """List saved pipeline drafts and archived definitions."""

    records = rpc.list_records(service.database.list('pipelines'), offset, limit, search)

    if summary:
        return [{key: item[key] for key in ('id', 'name', 'archived')} for item in records]

    return records

########################################################################################################################

def create_pipeline(service, body: dict):
    """Create a new pipeline draft."""

    return service.create_pipeline(body['name'], body.get('description', ''), body.get('draft'))

########################################################################################################################

def add_pf(service, body: dict):
    """Append a PF descriptor to an existing or new workflow draft."""

    return service.add_pf(**body)

########################################################################################################################

def validate_pipeline(service, body: dict):
    """Return graph validation diagnostics without modifying a pipeline."""

    try:

        expanded = service.validate_graph(body)

        return dict(valid = True, diagnostics = expanded['warnings'], expanded = expanded)

    except graph.GraphValidationError as error:

        return dict(valid = False, diagnostics = error.diagnostics)

    except pydantic.ValidationError as error:

        return dict(valid = False, diagnostics = schema_diagnostics(body, error))

    except (ValueError, KeyError, TypeError) as error:

        return dict(
            valid = False,
            diagnostics = [dict(code = 'INVALID_GRAPH', severity = 'error', message = str(error))],
        )

########################################################################################################################

def schema_diagnostics(body: dict, error: pydantic.ValidationError) -> list[dict]:
    """Convert schema errors to safe field locations without echoing input values."""

    diagnostics = []
    nodes = body.get('nodes', [])

    for item in error.errors(include_url = False, include_context = False, include_input = False):

        path = list(item['loc'])
        result = dict(code = 'INVALID_FIELD', severity = 'error', message = item['msg'], path = path)
        location = path

        if (len(path) >= 2 and path[0] == 'nodes' and isinstance(path[1], int) and
                isinstance(nodes, list) and 0 <= path[1] < len(nodes) and isinstance(nodes[path[1]], dict)):
            node = nodes[path[1]]
            result.update(node = node.get('id'), node_name = node.get('label') or node.get('pf'))
            location = path[2:]

        if location:
            section = location[0]
            field = location[1] if len(location) > 1 else section
            result.update(section = section, field = field, field_label = str(field))

        diagnostics.append(result)

    return diagnostics

########################################################################################################################

def import_pipeline(service, body: dict):
    """Import graph JSON as an editable draft without installing any code."""

    graph = body['graph']
    record = service.create_pipeline(graph.get('name') or 'Imported pipeline',
                                                       graph.get('description', ''), graph)

    return dict(pipeline = record, validation = validate_pipeline(service, graph))

########################################################################################################################

def get_pipeline(service, pipeline_id: str):
    """Read an editable pipeline definition."""

    return service.database.get('pipelines', pipeline_id)

########################################################################################################################

def update_pipeline(service, pipeline_id: str, body: dict):
    """Replace a draft only if the expected revision matches."""

    return service.update_pipeline(pipeline_id, body['draft'], body['draft_revision'],
                                                     body.get('name'), body.get('description'))

########################################################################################################################

def archive_pipeline(service, pipeline_id: str):
    """Archive a workflow without deleting its published versions."""

    return service.set_pipeline_archived(pipeline_id, True)

########################################################################################################################

def restore_pipeline(service, pipeline_id: str):
    """Restore an archived workflow."""

    return service.set_pipeline_archived(pipeline_id, False)

########################################################################################################################

def delete_pipeline(service, pipeline_id: str):
    """Retain the legacy archive command for older clients."""

    service.set_pipeline_archived(pipeline_id, True)

########################################################################################################################

def purge_pipeline(service, pipeline_id: str):
    """Permanently remove an archived workflow without retained history."""

    service.purge_pipeline(pipeline_id)

########################################################################################################################

def list_versions(service, pipeline_id: str, offset: int = 0, limit: int = 1000):
    """List immutable published pipeline versions."""

    return rpc.list_records(service.list_versions(pipeline_id), offset, limit)

########################################################################################################################

def create_version(service, pipeline_id: str, body: dict):
    """Publish a changed graph or return its latest immutable version."""

    return service.publish_pipeline(pipeline_id, body['draft_revision'])

########################################################################################################################

def delete_version(service, pipeline_id: str, version: int):
    """Remove a published version only when no run references it."""

    service.delete_version(pipeline_id, version)

########################################################################################################################

def get_version(service, pipeline_id: str, version: int):
    """Read a frozen graph and dependency lock."""

    return service.get_version(pipeline_id, version)

########################################################################################################################

def export_version(service, pipeline_id: str, version: int):
    """Export a versioned graph and all immutable PF references."""

    record = get_version(service, pipeline_id, version)

    return dict(graph = record['graph'], lock = record['lock'], digest = record['digest'])

########################################################################################################################

def compile_version(service, pipeline_id: str, version: int, body: dict):
    """Generate and return a preview workflow without launching the engine."""

    record = service.get_version(pipeline_id, version)
    graph.check_version(record)
    expanded = environment.with_defaults(record['expanded'], body.get('environment', {}))
    resources = body.get('resources') or dict(threads = service.config.threads, mem_mb = service.config.mem_mb)

    with tempfile.TemporaryDirectory(dir = service.config.root) as temporary:

        ################################################################################################################
        # PREPARE PREVIEW WORKSPACE                                                                                    #
        ################################################################################################################

        root = pathlib.Path(temporary)
        inputs = service.storage.bind_inputs(root, expanded['inputs'], body.get('inputs', {}))
        plan = compiler.compile_workflow(
            root,
            expanded,
            inputs,
            body.get('targets') or list(expanded['outputs']),
            resources,
            dataset_roots = service.config.dataset_roots,
        )

        return dict(plan = plan, snakefile = (root / 'Snakefile').read_text(), preview = True)

########################################################################################################################

