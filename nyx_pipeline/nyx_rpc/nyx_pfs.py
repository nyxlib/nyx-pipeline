# -*- coding: utf-8 -*-
########################################################################################################################

import nyx_pipeline.nyx_rpc.nyx_common as rpc
import nyx_pipeline.nyx_rpc.nyx_repositories as repositories

########################################################################################################################

def list_pfs(service, offset: int = 0, limit: int = 1000, search: str = '', include_uninstalled: bool = False):
    """List searchable installed executable PFs."""

    return rpc.list_records(service.list_pfs(include_uninstalled), offset, limit, search)

########################################################################################################################

def get_pf(service, installation_id: str, pf: str):
    """Return an exact installed descriptor."""

    return service.get_pf(installation_id, pf)

########################################################################################################################

def get_dependencies(service, installation_id: str, pf: str):
    """Return the locked PF dependency closure."""

    service.get_pf(installation_id, pf)

    return repositories.get_dependencies(service, installation_id)

########################################################################################################################
