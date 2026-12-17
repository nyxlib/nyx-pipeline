# -*- coding: utf-8 -*-
########################################################################################################################

import nyx_pipeline.nyx_rpc.nyx_common as rpc

########################################################################################################################

def list_catalogs(service, offset: int = 0, limit: int = 1000):
    """List registered official and third-party catalogues."""

    return rpc.list_records(service.database.list('catalogs'), offset, limit)

########################################################################################################################

def create_catalog(service, body: dict):
    """Register an administrator-approved catalogue URL."""

    return service.catalogs.register(body['name'], body['URL'])

########################################################################################################################

def list_entries(service, catalog_id: str, offset: int = 0, limit: int = 1000, search: str = ''):
    """Return cached catalogue entries without network access."""

    record = service.database.get('catalogs', catalog_id)

    return rpc.list_records(record['entries'], offset, limit, search)

########################################################################################################################

def refresh_catalog(service, catalog_id: str):
    """Queue retrieval and validation of a catalogue."""

    service.database.get('catalogs', catalog_id)

    return service.operations.submit('catalog.refresh', catalog_id, service.catalogs.refresh, catalog_id)

########################################################################################################################

def delete_catalog(service, catalog_id: str):
    """Remove a third-party catalogue registration."""

    if catalog_id == 'official':
        raise ValueError('The official catalogue cannot be removed')

    service.database.delete('catalogs', catalog_id)

########################################################################################################################
