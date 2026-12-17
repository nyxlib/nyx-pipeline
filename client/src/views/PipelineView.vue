<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, inject, markRaw, nextTick, reactive, ref, shallowRef, watch} from 'vue';
import {onActivated, onBeforeUnmount, onMounted} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import EditorView from './EditorView.vue';
import RepositoriesView from './RepositoriesView.vue';
import RunsView from './RunsView.vue';

import {createTransport} from '../utilities/mqtt.js';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const addon = inject('addon');

const configStore = addon.configStore();
const nyxStore = addon.nyxStore();
const mqtt = inject('mqtt', null) || addon.app.runWithContext(() => inject('mqtt', null));

const rpc = shallowRef(null);

/*--------------------------------------------------------------------------------------------------------------------*/

const tabs = [
    {id: 'editor', label: 'Workflows', component: markRaw(EditorView)},
    {id: 'runs', label: 'Executions', component: markRaw(RunsView)},
    {id: 'repositories', label: 'Processing Functions', component: markRaw(RepositoriesView)},
];

const shell = ref(null);

let mounted = false;

const state = reactive({
    navigation: {
        tab: 'editor',
        runId: '',
    },

    transport: {
        connection: 'waiting',
        status: 'Initializing Pipeline transport…',
    },
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* COMPUTED                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

const connected = computed(() => nyxStore.isConnected);
const device = computed(() => configStore.globals.nyxPipeline?.device || 'PIPELINE_SERVER');
const ready = computed(() => connected.value && state.transport.connection === 'online' && !!rpc.value);

/*--------------------------------------------------------------------------------------------------------------------*/
/* HOST MQTT LIFECYCLE                                                                                                */
/*--------------------------------------------------------------------------------------------------------------------*/

const start = () => {

    mounted = true;

    /*----------------------------------------------------------------------------------------------------------------*/
    /* USE THE HOST MQTT PROVIDER                                                                                     */
    /*----------------------------------------------------------------------------------------------------------------*/

    try
    {
        if(!mqtt)
        {
            throw new Error('Nyx Lab MQTT service unavailable.');
        }

        if(!rpc.value)
        {
            rpc.value = createTransport(mqtt, device.value, value => {
                state.transport.connection = value.state;
                state.transport.status = value.message;
            });
        }

        rpc.value.start();
        rpc.value.sync();
    }
    catch(error)
    {
        rpc.value?.close();
        rpc.value = null;
        state.transport.connection = 'waiting';
        state.transport.status = error.message;

        console.error('Nyx Pipeline initialization:', error);
    }

    /*----------------------------------------------------------------------------------------------------------------*/
};

/*--------------------------------------------------------------------------------------------------------------------*/

const stop = () => {

    mounted = false;
    rpc.value?.close();
    rpc.value = null;
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* TAB NAVIGATION                                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

const showRun = (id) => {

    state.navigation.runId = id;

    return nextTick().then(() => {
        // NavTabs owns its selection and exposes no v-model. Activate its actual Bootstrap tab button.
        shell.value?.querySelector('button.nyx-pipeline-tab-runs')?.click();
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* WATCHERS                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

watch(device, () => {
    rpc.value?.close();
    rpc.value = null;
    state.navigation.runId = '';

    if(mounted)
    {
        start();
    }
});

/*--------------------------------------------------------------------------------------------------------------------*/

watch(ready, value => {
    if(value)
    {
        state.navigation.tab = 'editor';
    }
});

/*--------------------------------------------------------------------------------------------------------------------*/

watch(connected, () => {
    if(mounted)
    {
        if(rpc.value)
        {
            rpc.value.sync();
        }
        else if(connected.value)
        {
            start();
        }
    }
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* INITIALIZATION                                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

onMounted(start);
onActivated(start);
onBeforeUnmount(stop);

// The host can load an addon into a cached panel after MQTT is already connected.
// Start the transport during setup as well; start() is idempotent.
start();

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div ref="shell" class="nyx-pipeline nyx-flex-content overflow-hidden d-flex flex-column h-100 w-100 px-4 pt-5 pb-0">
        <div v-if="!ready" class="d-flex flex-column align-items-center justify-content-center flex-grow-1 text-center w-100" role="status">
            <div>
                <span class="spinner-grow" style="width: 2.5rem; height: 2.5rem;" aria-hidden="true"></span>
                <br />
                {{ connected ? 'Waiting for Pipeline server...' : 'Waiting for connection...' }}
                <div v-if="connected" class="small text-muted">{{ device }}</div>
                <small v-if="connected" class="d-block text-muted">{{ state.transport.status }}</small>
            </div>
        </div>

        <nav-tabs v-else :nav-class="['px-2 flex-shrink-0', state.navigation.tab === 'editor' ? 'mb-0' : 'mb-5']" content-class="nyx-flex-content overflow-hidden flex-grow-1">

            <!-- *************************************************************************************************** -->
            <!-- APPLICATION PANELS                                                                                  -->
            <!-- *************************************************************************************************** -->

            <tab-pane v-for="(item, index) in tabs"
                :key="item.id"
                :title="item.label"
                :rank="index"
                :tab-class="`nyx-pipeline-tab-${item.id}`"
                @shown="state.navigation.tab = item.id">
                <keep-alive :key="device">
                    <component v-if="state.navigation.tab === item.id && ready"
                        :is="item.component"
                        :rpc="rpc"
                        v-bind="item.id === 'runs' ? {runId: state.navigation.runId} : {}"
                        v-on="item.id === 'editor' ? {'show-run': showRun} : {}" />
                </keep-alive>
            </tab-pane>

            <!-- *************************************************************************************************** -->
        </nav-tabs>
    </div>

</template>
