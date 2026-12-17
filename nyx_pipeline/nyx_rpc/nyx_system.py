# -*- coding: utf-8 -*-
########################################################################################################################

import shutil

########################################################################################################################

import nyx_pipeline
import nyx_pipeline.nyx_rpc.nyx_protocol as protocol

########################################################################################################################

def get_info(service):
    """Return service and MQTT protocol capabilities."""

    return dict(
        name = 'Nyx Pipeline',
        version = nyx_pipeline.__version__,
        protocol_version = protocol.PROTOCOL_VERSION,
        engine = 'snakemake',
        engine_available = shutil.which(service.config.snakemake) is not None,
        nyx_configured = service.config.nyx_url is not None,
        development = service.config.development,
    )

########################################################################################################################

def get_resources(service):
    """Report global scheduler reservations and available storage."""

    return dict(service.execution.resources(), disk_free = shutil.disk_usage(service.config.root).free)

########################################################################################################################

def get_status(service):
    """Return the common system status."""

    return service.status()

########################################################################################################################

def get_health(service):
    """Report liveness and whether the engine executable is present."""

    info = get_info(service)

    return dict(live = True, ready = info['engine_available'])

########################################################################################################################

