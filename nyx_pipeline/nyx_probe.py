# -*- coding: utf-8 -*-
########################################################################################################################

import json
import time

########################################################################################################################

import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_rpc.nyx_protocol as protocol

########################################################################################################################

def probe(config, timeout: float = 12.0) -> int:
    """Verify native MQTT connectivity, heartbeat and an actual read-only round trip."""

    import nyx

    ####################################################################################################################
    # BUILD PRIVATE ROUTING                                                                                            #
    ####################################################################################################################

    client_id = common.new_id()
    request_id = common.new_id()
    prefix = protocol.topic_prefix(config.nyx_device)
    events = f'{prefix}/events'
    request = f'{prefix}/request/reader/{client_id}/{request_id}'
    reply = f'{prefix}/reply/{client_id}/{request_id}'
    now = int(time.time() * 1000)

    payload = json.dumps(dict(protocol = protocol.PROTOCOL_VERSION, client_id = client_id, request_id = request_id,
                              operation = 'system.get_info', arguments = {}, issued_at = now,
                              expires_at = now + int(timeout * 1000))).encode('utf-8')

    connected = False
    resubscribe = False
    heartbeat = False
    response = None

    print(f'Device: {config.nyx_device}', flush = True)
    print(f'Waiting for MQTT topics: {events}, {reply}', flush = True)

    with nyx.NyxNode(node_id = f'probe-{client_id}', vectors = [], indi_url = None,
                     mqtt_url = config.nyx_url, nss_url = None, mqtt_username = config.nyx_username,
                     mqtt_password = config.nyx_password, retry_ms = 1000, enable_xml = False) as node:

        ################################################################################################################
        # REGISTER NATIVE CALLBACKS                                                                                    #
        ################################################################################################################

        @node.on_mqtt(nyx.NyxMQTTEvent.OPEN)
        def on_open():
            """Schedule subscriptions after the native OPEN callback has returned."""

            nonlocal connected, resubscribe

            connected = True
            resubscribe = True

            print('MQTT connection opened.', flush = True)

        ################################################################################################################

        @node.on_mqtt(nyx.NyxMQTTEvent.MSG)
        def on_message(topic, message):
            """Track heartbeat and validate the correlated read-only response."""

            nonlocal heartbeat, response

            if topic not in (events, reply):
                return

            try:
                value = json.loads(message)

                if not isinstance(value, dict) or value.get('protocol') != protocol.PROTOCOL_VERSION:
                    return

                if topic == events and value.get('event') == 'heartbeat':
                    if not heartbeat:
                        print('Heartbeat received.', flush = True)
                    heartbeat = True

                if (topic == reply and value.get('client_id') == client_id and
                        value.get('request_id') == request_id):
                    response = value

            except (ValueError, TypeError):
                print(f'Invalid JSON on {topic}.', flush = True)

        ################################################################################################################
        # POLL AND RETRY THE SAME READ-ONLY REQUEST                                                                    #
        ################################################################################################################

        deadline = time.monotonic() + timeout
        next_request = 0.0

        while time.monotonic() < deadline and response is None:

            node.poll(100)
            now = time.monotonic()

            if resubscribe:
                node.mqtt_sub(events, qos = 1)
                node.mqtt_sub(reply, qos = 1)
                resubscribe = False
                next_request = 0.0

                print('MQTT subscriptions requested.', flush = True)

            if connected and now >= next_request:
                node.mqtt_pub(request, payload, qos = 1)

                if next_request == 0.0:
                    print(f'MQTT request queued: {request}', flush = True)

                next_request = now + 1.2

    ####################################################################################################################
    # REPORT THE ACTUAL FAILED STAGE                                                                                   #
    ####################################################################################################################

    if response is not None:
        print(json.dumps(response, indent = 4), flush = True)
        return 0 if response.get('ok') is True else 1

    if not connected:
        print('FAIL: no MQTT OPEN event. Check broker endpoint and credentials.', flush = True)

    elif not heartbeat:
        print('FAIL: no heartbeat or reply. Check device, server connection and broker ACLs.', flush = True)

    else:
        print('FAIL: heartbeat received but no command reply. Check request/reply ACLs and server logs.', flush = True)

    return 1

########################################################################################################################
