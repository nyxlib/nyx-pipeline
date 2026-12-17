# -*- coding: utf-8 -*-
########################################################################################################################

import pydantic

########################################################################################################################

import nyx_pipeline.nyx_rpc.nyx_catalogs as catalogs
import nyx_pipeline.nyx_rpc.nyx_datasets as datasets
import nyx_pipeline.nyx_rpc.nyx_pfs as pfs
import nyx_pipeline.nyx_rpc.nyx_pipelines as pipelines
import nyx_pipeline.nyx_rpc.nyx_repositories as repositories
import nyx_pipeline.nyx_rpc.nyx_runs as runs
import nyx_pipeline.nyx_rpc.nyx_system as system

########################################################################################################################

COMMANDS = {

    'catalogs.create_catalog': ('admin', pydantic.validate_call(catalogs.create_catalog)),
    'catalogs.delete_catalog': ('admin', pydantic.validate_call(catalogs.delete_catalog)),
    'catalogs.list_catalogs': ('reader', pydantic.validate_call(catalogs.list_catalogs)),
    'catalogs.list_entries': ('reader', pydantic.validate_call(catalogs.list_entries)),
    'catalogs.refresh_catalog': ('admin', pydantic.validate_call(catalogs.refresh_catalog)),
    'datasets.create_dataset': ('admin', pydantic.validate_call(datasets.create_dataset)),
    'datasets.delete_dataset': ('admin', pydantic.validate_call(datasets.delete_dataset)),
    'datasets.get_dataset': ('reader', pydantic.validate_call(datasets.get_dataset)),
    'datasets.list_datasets': ('reader', pydantic.validate_call(datasets.list_datasets)),
    'datasets.list_files': ('reader', pydantic.validate_call(datasets.list_files)),
    'datasets.refresh_dataset': ('admin', pydantic.validate_call(datasets.refresh_dataset)),
    'pfs.get_dependencies': ('reader', pydantic.validate_call(pfs.get_dependencies)),
    'pfs.get_pf': ('reader', pydantic.validate_call(pfs.get_pf)),
    'pfs.list_pfs': ('reader', pydantic.validate_call(pfs.list_pfs)),
    'pipelines.add_pf': ('operator', pydantic.validate_call(pipelines.add_pf)),
    'pipelines.compile_version': ('operator', pydantic.validate_call(pipelines.compile_version)),
    'pipelines.create_pipeline': ('operator', pydantic.validate_call(pipelines.create_pipeline)),
    'pipelines.create_version': ('operator', pydantic.validate_call(pipelines.create_version)),
    'pipelines.archive_pipeline': ('admin', pydantic.validate_call(pipelines.archive_pipeline)),
    'pipelines.restore_pipeline': ('admin', pydantic.validate_call(pipelines.restore_pipeline)),
    'pipelines.purge_pipeline': ('admin', pydantic.validate_call(pipelines.purge_pipeline)),
    'pipelines.delete_version': ('admin', pydantic.validate_call(pipelines.delete_version)),
    'pipelines.delete_pipeline': ('admin', pydantic.validate_call(pipelines.delete_pipeline)),
    'pipelines.export_version': ('reader', pydantic.validate_call(pipelines.export_version)),
    'pipelines.get_pipeline': ('reader', pydantic.validate_call(pipelines.get_pipeline)),
    'pipelines.get_version': ('reader', pydantic.validate_call(pipelines.get_version)),
    'pipelines.import_pipeline': ('operator', pydantic.validate_call(pipelines.import_pipeline)),
    'pipelines.list_pipelines': ('reader', pydantic.validate_call(pipelines.list_pipelines)),
    'pipelines.list_versions': ('reader', pydantic.validate_call(pipelines.list_versions)),
    'pipelines.update_pipeline': ('operator', pydantic.validate_call(pipelines.update_pipeline)),
    'pipelines.validate_pipeline': ('reader', pydantic.validate_call(pipelines.validate_pipeline)),
    'repositories.cancel_operation': ('admin', pydantic.validate_call(repositories.cancel_operation)),
    'repositories.create_repository': ('admin', pydantic.validate_call(repositories.create_repository)),
    'repositories.create_revision': ('admin', pydantic.validate_call(repositories.create_revision)),
    'repositories.delete_installation': ('admin', pydantic.validate_call(repositories.delete_installation)),
    'repositories.delete_repository': ('admin', pydantic.validate_call(repositories.delete_repository)),
    'repositories.get_dependencies': ('reader', pydantic.validate_call(repositories.get_dependencies)),
    'repositories.get_installation': ('reader', pydantic.validate_call(repositories.get_installation)),
    'repositories.get_operation': ('reader', pydantic.validate_call(repositories.get_operation)),
    'repositories.get_operation_logs': ('reader', pydantic.validate_call(repositories.get_operation_logs)),
    'repositories.get_repository': ('reader', pydantic.validate_call(repositories.get_repository)),
    'repositories.list_pfs': ('reader', pydantic.validate_call(repositories.list_pfs)),
    'repositories.list_refs': ('admin', pydantic.validate_call(repositories.list_refs)),
    'repositories.list_repositories': ('reader', pydantic.validate_call(repositories.list_repositories)),
    'repositories.list_revisions': ('reader', pydantic.validate_call(repositories.list_revisions)),
    'runs.cancel_run': ('operator', pydantic.validate_call(runs.cancel_run)),
    'runs.create_run': ('operator', pydantic.validate_call(runs.create_run)),
    'runs.delete_run': ('admin', pydantic.validate_call(runs.delete_run)),
    'runs.download_artifact': ('reader', pydantic.validate_call(runs.download_artifact)),
    'runs.force_run': ('operator', pydantic.validate_call(runs.force_run)),
    'runs.get_artifact': ('reader', pydantic.validate_call(runs.get_artifact)),
    'runs.get_graph': ('reader', pydantic.validate_call(runs.get_graph)),
    'runs.get_log': ('reader', pydantic.validate_call(runs.get_log)),
    'runs.get_manifest': ('reader', pydantic.validate_call(runs.get_manifest)),
    'runs.get_run': ('reader', pydantic.validate_call(runs.get_run)),
    'runs.get_workflow': ('reader', pydantic.validate_call(runs.get_workflow)),
    'runs.list_artifacts': ('reader', pydantic.validate_call(runs.list_artifacts)),
    'runs.list_logs': ('reader', pydantic.validate_call(runs.list_logs)),
    'runs.list_runs': ('reader', pydantic.validate_call(runs.list_runs)),
    'runs.list_tasks': ('reader', pydantic.validate_call(runs.list_tasks)),
    'runs.restart_run': ('operator', pydantic.validate_call(runs.restart_run)),
    'runs.resume_run': ('operator', pydantic.validate_call(runs.resume_run)),
    'runs.retry_run': ('operator', pydantic.validate_call(runs.retry_run)),
    'system.get_health': ('reader', pydantic.validate_call(system.get_health)),
    'system.get_info': ('reader', pydantic.validate_call(system.get_info)),
    'system.get_resources': ('reader', pydantic.validate_call(system.get_resources)),
    'system.get_status': ('reader', pydantic.validate_call(system.get_status)),
}

########################################################################################################################
