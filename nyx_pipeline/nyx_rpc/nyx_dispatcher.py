# -*- coding: utf-8 -*-
########################################################################################################################

import json
import logging
import sqlite3
import time

########################################################################################################################

import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_rpc.nyx_commands as commands
import nyx_pipeline.nyx_rpc.nyx_protocol as protocol

########################################################################################################################

MAX_MESSAGE = protocol.MAX_MESSAGE
MAX_LIFETIME = protocol.MAX_LIFETIME
PROTOCOL_VERSION = protocol.PROTOCOL_VERSION

########################################################################################################################

class Dispatcher:
    """Validate complete MQTT requests and persist mutation receipts before executing commands."""

    ####################################################################################################################

    def __init__(self, service):
        """Bind the explicit operation registry to a single service."""

        self.service = service

    ####################################################################################################################

    def dispatch(self, role: str, client_id: str, request_id: str, payload: bytes) -> dict:
        """Dispatch one request; only the transport's serialized worker may call this method."""

        response = dict(protocol = PROTOCOL_VERSION, client_id = client_id, request_id = request_id)
        receipt = None

        try:

            ############################################################################################################
            # VALIDATE ENVELOPE AND AUTHORIZATION                                                                      #
            ############################################################################################################

            common.check_id(client_id)
            common.check_id(request_id)

            if len(payload) > MAX_MESSAGE:
                raise ValueError('Request exceeds the message limit')

            request = json.loads(payload)

            if not isinstance(request, dict) or set(request) != {
                'protocol', 'client_id', 'request_id', 'operation', 'arguments', 'issued_at', 'expires_at'
            }:
                raise ValueError('Invalid request envelope')

            if request['protocol'] != PROTOCOL_VERSION or request['client_id'] != client_id or \
                    request['request_id'] != request_id:
                raise ValueError('Request identity or protocol mismatch')

            issued = request['issued_at']
            expires = request['expires_at']
            now = int(time.time() * 1000)

            if type(issued) is not int or type(expires) is not int or not 0 < expires - issued <= MAX_LIFETIME or \
                    issued > now + 5000 or now >= expires:
                raise ValueError('Expired or invalid request lifetime; check client/server UTC clock synchronization')

            operation = request['operation']
            arguments = request['arguments']

            if not isinstance(operation, str) or operation not in commands.COMMANDS or \
                    not isinstance(arguments, dict) or 'service' in arguments:
                raise ValueError('Unknown operation or invalid arguments')

            required_role, callback = commands.COMMANDS[operation]

            if role != required_role:
                return dict(response, ok = False, error = dict(code = 'FORBIDDEN', message = 'Incorrect role topic'))

            ############################################################################################################
            # RESERVE MUTATION IDENTITY BEFORE ANY SIDE EFFECT                                                         #
            ############################################################################################################

            if required_role != 'reader':

                receipt_id = common.digest([client_id, request_id])
                fingerprint = common.digest([role, request])

                try:
                    previous = self.service.database.get('requests', receipt_id)

                except KeyError:
                    previous = None

                if previous is not None:

                    if previous['digest'] != fingerprint:
                        raise ValueError('Request ID reused with a different payload')

                    if previous['state'] == 'DONE':
                        return previous['response']

                    return dict(response, ok = False, error = dict(code = 'INDETERMINATE',
                                message = 'Previous execution was interrupted; inspect server state before retrying'))

                self.service.database.put('requests', dict(id = receipt_id, digest = fingerprint, state = 'PROCESSING'),
                                          create = True)
                receipt = receipt_id

            ############################################################################################################
            # INVOKE THE ALLOWLISTED SERVICE OPERATION                                                                 #
            ############################################################################################################

            result = callback(self.service, **arguments)
            response.update(ok = True, result = result)

            if len(json.dumps(response, allow_nan = False).encode('utf-8')) > MAX_MESSAGE:
                response = dict(protocol = PROTOCOL_VERSION, client_id = client_id, request_id = request_id,
                                ok = False, error = dict(code = 'RESPONSE_TOO_LARGE',
                                message = 'Response exceeds the message limit; use pagination or smaller requests'))

        except KeyError as error:
            response.update(ok = False, error = dict(code = 'NOT_FOUND', message = str(error)))

        except (ValueError, TypeError) as error:
            response.update(ok = False, error = dict(code = 'INVALID_REQUEST', message = str(error)))

        except sqlite3.IntegrityError:
            logging.exception('Metadata integrity conflict: %s', request_id)
            response.update(ok = False, error = dict(code = 'CONFLICT', message = 'Operation conflicts with retained metadata'))

        except RuntimeError as error:
            response.update(ok = False, error = dict(code = 'CONFLICT', message = str(error)))

        except Exception:
            logging.exception('MQTT request failed: %s', request_id)
            response.update(ok = False, error = dict(code = 'INTERNAL_ERROR', message = 'Internal server error'))

        ################################################################################################################
        # PERSIST THE RESPONSE AND RETURN IT                                                                           #
        ################################################################################################################

        if not response.get('ok'):
            response.pop('result', None)
            response['error']['message'] = response['error']['message'][:4096]

        if receipt is not None:
            self.service.database.update('requests', receipt, state = 'DONE', response = response)

        return response

########################################################################################################################
