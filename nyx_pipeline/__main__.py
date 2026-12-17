# -*- coding: utf-8 -*-
########################################################################################################################

import argparse
import logging
import pathlib

########################################################################################################################

import nyx_pipeline.nyx_config as config
import nyx_pipeline.nyx_server as server
import nyx_pipeline.nyx_probe as probe

########################################################################################################################

def main() -> None:
    """Read configuration and run the native MQTT service."""

    parser = argparse.ArgumentParser(description = 'Nyx Pipeline Server')
    parser.add_argument('--config', required = True, type = pathlib.Path)
    parser.add_argument('--debug-mqtt', action = 'store_true', help = 'Trace MQTT requests, replies and heartbeats')
    parser.add_argument('--probe', action = 'store_true', help = 'Test the running Pipeline server over MQTT')
    args = parser.parse_args()
    settings = config.Config.model_validate_json(args.config.read_text())

    if not settings.nyx_url:
        parser.error('Configure nyx_url with the Nyx MQTT broker address')

    if args.probe:
        raise SystemExit(probe.probe(settings))

    settings.root.mkdir(parents = True, exist_ok = True)
    logging.basicConfig(
        level = logging.INFO,
        handlers = [logging.FileHandler(settings.root / 'server.log'), logging.StreamHandler()],
        format = '%(asctime)s %(levelname)s %(message)s'
    )

    if args.debug_mqtt:
        logging.getLogger('nyx_pipeline.nyx_device').setLevel(logging.DEBUG)

    server.run_server(settings)

########################################################################################################################

if __name__ == '__main__':

    main()

########################################################################################################################
