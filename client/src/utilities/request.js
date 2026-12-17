/*--------------------------------------------------------------------------------------------------------------------*/

import {roles} from './commands.js';

/*--------------------------------------------------------------------------------------------------------------------*/
/* CONSTANTS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

export const PROTOCOL = 1;

const MAX_MESSAGE = 1048576;
const MAX_LIFETIME = 60000;
const MAX_PENDING = 32;
const RETRY_DELAY = 1200;

/*--------------------------------------------------------------------------------------------------------------------*/

/** Create an identifier using the host UUID provider or the browser fallback. */
export function createId()
{
    /*----------------------------------------------------------------------------------------------------------------*/
    /* USE THE SAME UUID PROVIDER AS NYX LAB                                                                          */
    /*----------------------------------------------------------------------------------------------------------------*/

    if(typeof globalThis.__NYX_UUID__?.v4 === 'function')
    {
        return globalThis.__NYX_UUID__.v4();
    }

    if(typeof globalThis.crypto?.randomUUID === 'function')
    {
        return globalThis.crypto.randomUUID();
    }

    throw new Error('Nyx Lab UUID provider unavailable.');
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Correlate requests and replies, retry the same envelope and settle all pending promises. */
export function createRequests(mqtt, prefix, clientId, available, onSent)
{
    const pending = new Map();

    /*----------------------------------------------------------------------------------------------------------------*/

    function finish(id, error, result)
    {
        const entry = pending.get(id);

        if(entry)
        {
            pending.delete(id);
            clearTimeout(entry.timeout);
            clearInterval(entry.retry);

            if(error)
            {
                entry.reject(error);
            }
            else
            {
                entry.resolve(result);
            }
        }
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function rejectAll(message)
    {
        for(const [id, entry] of pending)
        {
            const error = new Error(entry.role === 'reader' ?
                message : `${message} Inspect server state before retrying.`
            );
            error.code = 'DISCONNECTED';
            finish(id, error);
        }
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function request(operation, args = {}, timeout = 20000, probe = false)
    {
        /*------------------------------------------------------------------------------------------------------------*/
        /* CHECK TRANSPORT AND COMMAND                                                                                */
        /*------------------------------------------------------------------------------------------------------------*/

        if(!available(probe))
        {
            return Promise.reject(new Error('Nyx Pipeline is not connected.'));
        }

        const role = Object.hasOwn(roles, operation) ? roles[operation] : null;

        if(!role || pending.size >= MAX_PENDING)
        {
            return Promise.reject(new Error('Unknown command or too many pending requests.'));
        }

        /*------------------------------------------------------------------------------------------------------------*/
        /* BUILD ONE IMMUTABLE REQUEST ENVELOPE                                                                       */
        /*------------------------------------------------------------------------------------------------------------*/

        if(!Number.isInteger(timeout) || timeout < 1 || timeout > MAX_LIFETIME)
        {
            return Promise.reject(new Error('Invalid MQTT request timeout.'));
        }

        const id = createId();
        const now = Date.now();
        const topic = `${prefix}/request/${role}/${clientId}/${id}`;
        const payload = JSON.stringify({
            protocol: PROTOCOL,
            client_id: clientId,
            request_id: id,
            operation,
            arguments: args,
            issued_at: now,
            expires_at: now + timeout,
        });

        if(new TextEncoder().encode(payload).length > MAX_MESSAGE)
        {
            return Promise.reject(new Error('MQTT request exceeds the message limit.'));
        }

        /*------------------------------------------------------------------------------------------------------------*/
        /* REGISTER CORRELATION BEFORE PUBLISHING                                                                     */
        /*------------------------------------------------------------------------------------------------------------*/

        return new Promise((resolve, reject) => {
            const entry = {resolve, reject, role, probe, timeout: null, retry: null};

            const send = () => {
                if(!mqtt.connected())
                {
                    const error = new Error('MQTT disconnected. Inspect server state before retrying a command.');
                    error.code = 'DISCONNECTED';
                    finish(id, error);
                    return;
                }

                try
                {
                    mqtt.emit(topic, payload);
                    onSent();

                    if(probe)
                    {
                        console.debug('Nyx Pipeline probe TX:', topic);
                    }
                }
                catch(error)
                {
                    finish(id, error);
                }
            };

            pending.set(id, entry);

            entry.timeout = setTimeout(() => {
                const error = new Error(role === 'reader' ? 'No reply from Nyx Pipeline.' :
                    'No reply from Nyx Pipeline. The command outcome is unknown; inspect server state before retrying.');
                error.code = 'TIMEOUT';
                finish(id, error);
            }, timeout);

            // Retry the same identity, including during subscription acknowledgement races.
            entry.retry = setInterval(send, RETRY_DELAY);
            send();
        });
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function receive(topic, id, value)
    {
        if(value.client_id !== clientId || value.request_id !== id || !pending.has(id) ||
           typeof value.ok !== 'boolean')
        {
            return false;
        }

        if(pending.get(id).probe)
        {
            console.debug('Nyx Pipeline probe RX:', topic, value.ok);
        }

        if(value.ok)
        {
            finish(id, null, value.result);
        }
        else
        {
            const error = new Error(value.error?.message || 'Pipeline command rejected.');
            error.code = value.error?.code || 'UNKNOWN_ERROR';
            finish(id, error);
        }

        return true;
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    return {request, receive, rejectAll};
}

/*--------------------------------------------------------------------------------------------------------------------*/
