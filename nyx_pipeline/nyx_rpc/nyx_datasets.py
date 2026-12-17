# -*- coding: utf-8 -*-
########################################################################################################################

import nyx_pipeline.nyx_rpc.nyx_common as rpc

########################################################################################################################

def list_datasets(service, offset: int = 0, limit: int = 1000):
    """List registered dataset roots."""

    return rpc.list_records(service.database.list('datasets'), offset, limit)

########################################################################################################################

def create_dataset(service, body: dict):
    """Register a dataset inside a configured root."""

    return service.storage.register_dataset(body['name'], body['root'])

########################################################################################################################

def get_dataset(service, dataset_id: str):
    """Inspect a registered dataset."""

    return service.database.get('datasets', dataset_id)

########################################################################################################################

def delete_dataset(service, dataset_id: str):
    """Remove a registration without deleting source data."""

    service.database.delete('datasets', dataset_id)

########################################################################################################################

def list_files(service, dataset_id: str, offset: int = 0, limit: int = 1000, search: str = ''):
    """Browse a bounded page of source-relative file names."""

    return rpc.list_records(service.storage.list_files(dataset_id), offset, limit, search)

########################################################################################################################

def refresh_dataset(service, dataset_id: str):
    """Refresh the current dataset inventory and return its size."""

    files = service.storage.list_files(dataset_id)

    return service.database.update('datasets', dataset_id, file_count = len(files))

########################################################################################################################
