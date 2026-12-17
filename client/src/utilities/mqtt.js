/*--------------------------------------------------------------------------------------------------------------------*/

import {createId, createRequests, PROTOCOL} from './request.js';
import {downloadArtifact} from './transfer.js';
import {IDENTIFIER} from './graph.js';

export {downloadFile} from './transfer.js';

/*--------------------------------------------------------------------------------------------------------------------*/
/* CONSTANTS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const HEARTBEAT_TIMEOUT = 8000;
const PROBE_TIMEOUT = 5000;
const PROBE_INTERVAL = 2000;
const SUBSCRIPTION_INTERVAL = 5000;
const POLL_INTERVAL = 1000;

// Reference counts for shared subscriptions within one host MQTT session.
const subscriptionsByHost = new WeakMap();

/*--------------------------------------------------------------------------------------------------------------------*/

/** Manage only the Pipeline subscriptions on the shared Nyx Lab MQTT connection. */
export function createTransport(mqtt, device, onState = () => {})
{
    /*----------------------------------------------------------------------------------------------------------------*/
    /* INITIALIZE PRIVATE CLIENT IDENTITY                                                                             */
    /*----------------------------------------------------------------------------------------------------------------*/

    if(!mqtt || !IDENTIFIER.test(device))
    {
        throw new Error('Invalid Nyx MQTT transport or Pipeline device identifier.');
    }

    const clientId = createId();
    const prefix = `nyx/pipeline/${device}`;
    const replies = `${prefix}/reply/${clientId}/`;
    const events = `${prefix}/events`;

    let running = false;
    let subscribed = false;
    let timer = null;
    let state = 'disconnected';
    let lastSeen = 0;
    let lastHeartbeat = 0;
    let serverId = null;
    let generation = 0;
    let probing = false;
    let info = null;
    let lastSubscription = 0;
    let lastProbe = 0;
    let sent = 0;
    let received = 0;

    /*----------------------------------------------------------------------------------------------------------------*/
    /* REQUEST CORRELATION                                                                                            */
    /*----------------------------------------------------------------------------------------------------------------*/

    const requests = createRequests(
        mqtt,
        prefix,
        clientId,
        probe => running && subscribed && mqtt.connected() && (probe || state === 'online'),
        () => {
            sent++;
        }
    );
    const request = requests.request;

    /*----------------------------------------------------------------------------------------------------------------*/

    function update(value, message)
    {
        state = value;
        onState({state, message, info, serverId, sent, received, lastHeartbeat});
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function refresh()
    {
        /*------------------------------------------------------------------------------------------------------------*/
        /* VERIFY SERVER REACHABILITY THROUGH THE PRIVATE REPLY SUBSCRIPTION                                          */
        /*------------------------------------------------------------------------------------------------------------*/

        if(!running || !subscribed || !mqtt.connected() || probing)
        {
            return;
        }

        const revision = generation;
        probing = true;
        lastProbe = Date.now();

        return Promise.resolve().then(() => {
            const promise = request('system.get_info', {}, PROBE_TIMEOUT, true);

            if(sent === 1 || state === 'disconnected')
            {
                update('waiting', 'Waiting for the Pipeline server reply…');
            }

            return promise;
        }).then(result => {

            if(revision !== generation)
            {
                return;
            }

            if(result.protocol_version !== PROTOCOL)
            {
                throw new Error('Unsupported Nyx Pipeline protocol version.');
            }

            info = result;
            lastSeen = Date.now();
            update('online', `${device} · ${info.version}${info.engine_available ? '' : ' · Snakemake unavailable'}`);
        }).catch(error => {
            if(revision === generation)
            {
                if(error.code === 'TIMEOUT')
                {
                    const heartbeat = lastHeartbeat && Date.now() - lastHeartbeat < HEARTBEAT_TIMEOUT;

                    update('waiting', heartbeat ?
                        'Server heartbeat received, but no reply to system.get_info. Check MQTT request/reply permissions.' :
                        `No heartbeat or reply from ${device}. Check the server broker and device identifier.`);
                }
                else
                {
                    update('waiting', error.message);
                }

                console.warn('Nyx Pipeline probe:', error.code || 'ERROR', error.message);
            }
        }).finally(() => {
            if(revision === generation)
            {
                probing = false;
            }
        });
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function onMessage(topic, payload)
    {
        /*------------------------------------------------------------------------------------------------------------*/
        /* IGNORE OTHER ADDONS AND OTHER CLIENTS                                                                      */
        /*------------------------------------------------------------------------------------------------------------*/

        if(!running || !subscribed || !mqtt.connected() || typeof topic !== 'string' ||
           (topic !== events && !topic.startsWith(replies)))
        {
            return;
        }

        try
        {
            received++;
            const value = JSON.parse(payload);

            if(value?.protocol !== PROTOCOL)
            {
                return;
            }

            /*--------------------------------------------------------------------------------------------------------*/
            /* PROCESS SERVER HEARTBEATS                                                                              */
            /*--------------------------------------------------------------------------------------------------------*/

            if(topic === events)
            {
                if(value.event !== 'heartbeat' || typeof value.server_id !== 'string')
                {
                    return;
                }

                if(serverId !== null && serverId !== value.server_id)
                {
                    generation++;
                    probing = false;
                    requests.rejectAll('Pipeline server restarted.');
                    update('waiting', 'Pipeline server restarted · checking availability…');
                }

                if(!lastHeartbeat)
                {
                    console.debug('Nyx Pipeline heartbeat RX:', topic, value.server_id);
                }

                serverId = value.server_id;
                lastSeen = Date.now();
                lastHeartbeat = lastSeen;

                if(state !== 'online' && !probing && Date.now() - lastProbe >= PROBE_INTERVAL)
                {
                    void refresh();
                }

                return;
            }

            /*--------------------------------------------------------------------------------------------------------*/
            /* CORRELATE REPLIES                                                                                      */
            /*--------------------------------------------------------------------------------------------------------*/

            const id = topic.slice(replies.length);

            if(requests.receive(topic, id, value))
            {
                lastSeen = Date.now();
            }
        }
        catch(error)
        {
            // A malformed or unrelated broker message must never disrupt other Nyx callbacks.
            console.warn('Invalid Nyx Pipeline MQTT message:', error.message);
        }
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function disconnect(message)
    {
        generation++;
        probing = false;
        subscribed = false;
        lastSeen = 0;
        lastHeartbeat = 0;
        lastProbe = 0;
        serverId = null;
        info = null;
        requests.rejectAll(message);
        update('disconnected', message);
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function subscribe()
    {
        if(!running || subscribed || !mqtt.connected())
        {
            return;
        }

        try
        {
            // Accept deliveries as soon as the subscription requests have been issued.
            subscribed = true;
            mqtt.subscribe(`${replies}+`);
            mqtt.subscribe(events);

            console.debug('Nyx Pipeline subscriptions:', `${replies}+`, events);
            lastSubscription = Date.now();
            if(state === 'disconnected')
            {
                update('waiting', 'Pipeline subscriptions requested; waiting for a reply…');
            }

            void refresh();
        }
        catch(error)
        {
            subscribed = false;
            lastSubscription = Date.now();
            update('waiting', `Unable to subscribe to Pipeline topics: ${error.message}`);
        }
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function onConnection(value)
    {
        if(value === mqtt.CONNECTED)
        {
            // The host may reconnect with a fresh clean MQTT session.
            disconnect('Restoring Pipeline subscriptions…');
            subscribe();
        }
        else
        {
            disconnect('Pipeline connection suspended.');
        }
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function tick()
    {
        if(!running)
        {
            return;
        }

        /*------------------------------------------------------------------------------------------------------------*/
        /* THE HOST DOES NOT NOTIFY EVERY CONNECTION FAILURE                                                          */
        /*------------------------------------------------------------------------------------------------------------*/

        if(!mqtt.connected())
        {
            if(subscribed || state !== 'disconnected')
            {
                disconnect('Pipeline transport suspended.');
            }

            return;
        }

        subscribe();

        if(state === 'online' && Date.now() - lastSeen > HEARTBEAT_TIMEOUT)
        {
            update('waiting', 'Pipeline server is not responding.');
        }

        if(state !== 'online')
        {
            // Nyx Lab's subscribe() does not expose a SUBACK promise.
            if(Date.now() - lastSubscription > SUBSCRIPTION_INTERVAL && !probing)
            {
                subscribed = false;
                subscribe();
            }

            if(!probing && Date.now() - lastProbe >= PROBE_INTERVAL)
            {
                void refresh();
            }
        }
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function start()
    {
        if(running)
        {
            return;
        }

        running = true;

        if(!subscriptionsByHost.has(mqtt))
        {
            subscriptionsByHost.set(mqtt, new Map());
        }

        const subscriptions = subscriptionsByHost.get(mqtt);
        subscriptions.set(events, (subscriptions.get(events) || 0) + 1);

        mqtt.addConnectionCallback(onConnection);
        mqtt.addMessageCallback(onMessage);

        timer = setInterval(tick, POLL_INTERVAL);

        // The addon may be opened after Nyx Lab has already connected.
        if(mqtt.connected())
        {
            subscribe();
        }
        else
        {
            update('disconnected', 'Host MQTT service is not ready.');
        }
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function close()
    {
        if(!running)
        {
            return;
        }

        running = false;
        clearInterval(timer);
        mqtt.removeConnectionCallback(onConnection);
        mqtt.removeMessageCallback(onMessage);

        const subscriptions = subscriptionsByHost.get(mqtt);
        const count = subscriptions.get(events) - 1;

        if(count)
        {
            subscriptions.set(events, count);
        }
        else
        {
            subscriptions.delete(events);
        }

        if(mqtt.connected())
        {
            try
            {
                mqtt.unsubscribe(`${replies}+`);
                if(!count)
                {
                    mqtt.unsubscribe(events);
                }
            }
            catch(error)
            {
                console.warn('Pipeline unsubscribe:', error.message);
            }
        }

        disconnect('Pipeline view inactive');
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    return {
        start,
        close,
        sync: tick,
        refresh,
        call: request,
        download: args => downloadArtifact(request, args),
    };
}

/*--------------------------------------------------------------------------------------------------------------------*/
