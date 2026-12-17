# -*- coding: utf-8 -*-
########################################################################################################################

import signal

########################################################################################################################

import nyx_pipeline.nyx_device as device
import nyx_pipeline.nyx_service as service

########################################################################################################################

def run_server(config) -> None:
    """Run one service and native MQTT device, without an HTTP listener."""

    instance = service.Service(config)
    node = device.NyxDevice(instance)

    ####################################################################################################################
    # INSTALL SIGNAL HANDLERS                                                                                          #
    ####################################################################################################################

    def stop(signum, frame):
        """Request a graceful shutdown from the polling loop."""

        node.stop.set()

    ####################################################################################################################

    previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}

    try:
        instance.start()
        node.run()

    finally:
        instance.close()

        for sig, handler in previous.items():
            signal.signal(sig, handler)

########################################################################################################################
