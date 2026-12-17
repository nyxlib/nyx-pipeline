# -*- coding: utf-8 -*-
########################################################################################################################

import json
import logging
import queue
import threading
import time

########################################################################################################################

import nyx_pipeline
import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_rpc.nyx_dispatcher as dispatcher
import nyx_pipeline.nyx_rpc.nyx_protocol as protocol

########################################################################################################################

logger = logging.getLogger(__name__)

########################################################################################################################

class NyxDevice:
    """Expose the Pipeline service through the native NyxNode MQTT transport."""

    ####################################################################################################################

    def __init__(self, service):
        """Initialize bounded request and response queues and one service worker."""

        self.service = service
        self.config = service.config
        self.prefix = protocol.topic_prefix(self.config.nyx_device)
        self.server_id = common.new_id()
        self.dispatcher = dispatcher.Dispatcher(service)
        self.stop = threading.Event()
        self.requests = queue.Queue(maxsize = 128)
        self.responses = queue.Queue(maxsize = 128)
        self.pending = set()
        self.worker = None

    ####################################################################################################################

    def receive(self, topic: str, message: bytes) -> None:
        """Validate the topic and enqueue work without blocking Nyx polling."""

        prefix = self.prefix + '/request/'

        if not topic.startswith(prefix):
            return

        logger.debug('MQTT RX %s (%d bytes)', topic, len(message))

        if len(message) > protocol.MAX_MESSAGE:
            logger.warning('MQTT request exceeds the message limit: %s', topic)
            return

        ################################################################################################################
        # VALIDATE ROUTING AND COALESCE IN-FLIGHT DUPLICATES                                                           #
        ################################################################################################################

        parts = topic[len(prefix):].split('/')

        if len(parts) != 3 or parts[0] not in protocol.ROLES:
            logger.warning('Invalid MQTT request topic: %s', topic)
            return

        role, client_id, request_id = parts

        try:
            common.check_id(client_id)
            common.check_id(request_id)

        except ValueError:
            logger.warning('Invalid MQTT request identity: %s', topic)
            return

        key = (client_id, request_id)

        if key in self.pending or self.stop.is_set():
            return

        ################################################################################################################
        # QUEUE REQUEST                                                                                                #
        ################################################################################################################

        try:
            self.requests.put_nowait((role, client_id, request_id, message))
            self.pending.add(key)

        except queue.Full:
            # The caller retries the same envelope until its deadline.
            logger.warning('MQTT request queue is full')

    ####################################################################################################################

    def execute(self) -> None:
        """Dispatch requests independently of the transport thread and scheduler."""

        while not self.stop.is_set():

            try:
                role, client_id, request_id, payload = self.requests.get(timeout = 0.1)

            except queue.Empty:
                continue

            ############################################################################################################
            # DISPATCH AND QUEUE THE RESULT                                                                            #
            ############################################################################################################

            try:
                response = self.dispatcher.dispatch(role, client_id, request_id, payload)

            except Exception:
                logger.exception('MQTT dispatcher could not complete request %s', request_id)
                response = dict(
                    protocol = protocol.PROTOCOL_VERSION,
                    client_id = client_id,
                    request_id = request_id,
                    ok = False,
                    error = dict(code = 'INDETERMINATE', message = 'Inspect server state before retrying')
                )

            while not self.stop.is_set():

                try:
                    self.responses.put((client_id, request_id, response), timeout = 0.1)
                    break

                except queue.Full:
                    continue

    ####################################################################################################################

    def publish(self, node) -> None:
        """Publish completed replies only from the Nyx polling thread."""

        for _ in range(32):

            try:
                client_id, request_id, response = self.responses.get_nowait()

            except queue.Empty:
                break

            self.pending.discard((client_id, request_id))
            topic = f'{self.prefix}/reply/{client_id}/{request_id}'
            node.mqtt_pub(topic, json.dumps(response, allow_nan = False).encode('utf-8'), qos = 1)
            logger.debug('MQTT TX %s (ok=%s)', topic, response.get('ok'))

    ####################################################################################################################

    def run(self) -> None:
        """Run the native Nyx polling loop and re-subscribe on every broker connection."""

        import nyx

        logger.info('Starting Nyx Pipeline %s, device %s', nyx_pipeline.__version__, self.config.nyx_device)

        self.worker = threading.Thread(target = self.execute, name = 'nyx-requests', daemon = True)
        self.worker.start()

        try:

            with nyx.NyxNode(node_id = self.config.nyx_device, vectors = [], indi_url = None,
                             mqtt_url = self.config.nyx_url, nss_url = None,
                             mqtt_username = self.config.nyx_username, mqtt_password = self.config.nyx_password,
                             retry_ms = 1000, enable_xml = False) as node:

                ########################################################################################################
                # REGISTER MQTT CALLBACKS                                                                              #
                ########################################################################################################

                opened = False
                resubscribe = False

                ########################################################################################################

                @node.on_mqtt(nyx.NyxMQTTEvent.OPEN)
                def on_open():
                    """Schedule subscription after the native OPEN callback has returned."""

                    nonlocal opened, resubscribe

                    opened = True
                    resubscribe = True

                    logger.info('MQTT connection opened')

                ########################################################################################################

                @node.on_mqtt(nyx.NyxMQTTEvent.MSG)
                def on_message(topic, message):
                    """Forward incoming requests to the bounded worker queue."""

                    try:
                        self.receive(topic, message)

                    except Exception:
                        logger.exception('MQTT receive callback failed')

                ########################################################################################################
                # POLL TRANSPORT AND PUBLISH HEARTBEATS                                                                #
                ########################################################################################################

                heartbeat = 0.0

                while not self.stop.is_set():

                    node.poll(100)

                    if not opened:
                        continue

                    ####################################################################################################
                    # RESTORE SUBSCRIPTIONS AFTER CONNACK                                                              #
                    ####################################################################################################

                    if resubscribe:

                        topic = self.prefix + '/request/+/+/+'
                        node.mqtt_sub(topic, qos = 1)
                        logger.info('MQTT subscription requested: %s', topic)
                        resubscribe = False
                        heartbeat = 0.0

                    ####################################################################################################
                    # PUBLISH ONLY AFTER THE FIRST OPEN EVENT                                                          #
                    ####################################################################################################

                    self.publish(node)
                    now = time.monotonic()

                    if now >= heartbeat:

                        event = dict(
                            protocol = protocol.PROTOCOL_VERSION,
                            event = 'heartbeat',
                            server_id = self.server_id,
                            version = nyx_pipeline.__version__
                        )

                        node.mqtt_pub(self.prefix + '/events', json.dumps(event).encode('utf-8'), qos = 0)

                        if heartbeat == 0.0:
                            logger.info('First MQTT heartbeat queued: %s/events', self.prefix)
                        else:
                            logger.debug('MQTT heartbeat queued: %s/events', self.prefix)

                        heartbeat = now + protocol.HEARTBEAT_INTERVAL

        finally:

            self.stop.set()
            self.worker.join()

########################################################################################################################
