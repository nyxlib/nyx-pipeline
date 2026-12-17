<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, onBeforeUnmount, onMounted, reactive, ref} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import WorkflowSelect from './WorkflowSelect.vue';

import {createTransport} from '../utilities/mqtt.js';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const props = defineProps({body: {type: Object, required: true}, mqtt: Object, device: String});
const emit = defineEmits(['close']);

const modal = ref(null);

const state = reactive({
    workflows: [],
    workflow: 'new',
    name: '',
    ready: false,
    loaded: false,
    loading: false,
    busy: false,
    uncertain: false,
    error: '',
    status: 'Connecting to the Pipeline server…',
});

let rpc = null;
let active = true;

/*--------------------------------------------------------------------------------------------------------------------*/
/* COMPUTED                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

const canSubmit = computed(() => state.ready && state.loaded && !state.loading && !state.busy && !state.uncertain &&
    (state.workflow !== 'new' || !!state.name.trim()));

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const refresh = () => {

    if(!state.ready || state.loading)
    {
        return;
    }

    state.loading = true;
    state.error = '';

    const workflows = [];
    const limit = 1000;

    const fetchPage = (offset = 0) => {
        if(active)
        {
            return rpc.call('pipelines.list_pipelines', {offset, limit, summary: true}).then(page => {
                workflows.push(...page);

                if(page.length === limit)
                {
                    return fetchPage(offset + limit);
                }
            });
        }
    };

    return Promise.resolve().then(() => fetchPage()).then(() => {
        if(active)
        {
            state.workflows = workflows.filter(item => !item.archived).sort((a, b) => a.name.localeCompare(b.name));

            if(!state.loaded || (state.workflow !== 'new' && !state.workflows.some(item => item.id === state.workflow)))
            {
                state.workflow = state.workflows[0]?.id || 'new';
            }

            state.loaded = true;
        }
    }).catch(error => {
        state.error = error.message;
    }).finally(() => {
        state.loading = false;
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const submit = () => {

    if(!canSubmit.value)
    {
        return;
    }

    state.busy = true;
    state.error = '';

    /*----------------------------------------------------------------------------------------------------------------*/
    /* SUBMIT ONE ATOMIC DRAFT MUTATION                                                                               */
    /*----------------------------------------------------------------------------------------------------------------*/

    return Promise.resolve().then(() => {
        const body = {descriptor: props.body.descriptor};

        if(props.body.installation_id != null)
        {
            body.installation_id = props.body.installation_id;
        }

        if(props.body.parameters != null)
        {
            body.parameters = props.body.parameters;
        }

        if(state.workflow === 'new')
        {
            body.name = state.name.trim();
        }
        else
        {
            body.pipeline_id = state.workflow;
        }

        return rpc.call('pipelines.add_pf', {body});
    }).then(result => {
        emit('close', result);
    }).catch(error => {
        state.error = error.message;
        state.uncertain = ['TIMEOUT', 'DISCONNECTED', 'INDETERMINATE', 'INTERNAL_ERROR'].includes(error.code);
    }).finally(() => {
        state.busy = false;
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const cancel = () => {

    if(!state.busy)
    {
        emit('close', null);
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* LIFECYCLE                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

onMounted(() => {
    try
    {
        modal.value.showModal();
    }
    catch(error)
    {
        emit('close', null, error);
        return;
    }

    try
    {
        rpc = createTransport(props.mqtt, props.device, value => {
            if(active)
            {
                const connected = state.ready;

                state.ready = value.state === 'online';
                state.status = value.message;

                if(state.ready && !connected && !state.busy && !state.uncertain)
                {
                    void refresh();
                }
            }
        });

        rpc.start();
        rpc.sync();
    }
    catch(error)
    {
        state.error = error.message;
    }
});

/*--------------------------------------------------------------------------------------------------------------------*/

onBeforeUnmount(() => {
    active = false;
    rpc?.close();
    modal.value?.close();
});

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <dialog ref="modal" class="dialog"
        aria-labelledby="nyx-add-pf-title" @cancel.prevent="cancel">
        <div class="dialog-header">
            <h1 class="dialog-title" id="nyx-add-pf-title">Add PF to workflow</h1>
            <button type="button" class="btn-close" aria-label="Close"
                :disabled="state.busy" @click="cancel"></button>
        </div>
        <div class="dialog-body">
            <form id="nyx-add-pf-form" @submit.prevent="submit">
                <div class="mb-3">
                    <strong>{{ body.descriptor.name }}</strong>
                    <small class="d-block text-muted text-break">{{ body.descriptor.id }} · {{ body.descriptor.version }}</small>
                </div>
                <div v-if="!state.ready || state.loading" class="small text-muted mb-3" role="status">
                    {{ state.loading ? 'Loading workflows…' : state.status }}
                </div>
                <template v-if="state.loaded">
                    <div class="form-field mb-3">
                        <label for="nyx-add-pf-workflow">Workflow</label>
                        <workflow-select id="nyx-add-pf-workflow"
                            :key="JSON.stringify([state.workflow, state.workflows.map(item => [item.id, item.name])])"
                            v-model="state.workflow"
                            :workflows="[...state.workflows, {id: 'new', name: 'Create a new workflow…'}]"
                            placeholder="Select a workflow…"
                            :disabled="state.busy || state.uncertain" />
                    </div>
                    <div v-if="state.workflow === 'new'" class="form-field mb-3">
                        <label for="nyx-add-pf-name">Workflow name</label>
                        <input id="nyx-add-pf-name"
                            class="form-control form-control-sm"
                            v-model="state.name"
                            type="text"
                            required
                            :disabled="state.busy || state.uncertain" />
                    </div>
                    <p class="small text-muted mb-0">The PF is added to the draft even if it is not installed.</p>
                </template>
                <div v-if="state.error" class="alert theme-danger small mt-3 mb-0" role="alert">
                    {{ state.error }}
                    <button v-if="state.ready && !state.loaded && !state.loading" type="button"
                        class="btn-xs btn-link" @click="refresh">Retry</button>
                </div>
            </form>
        </div>
        <div class="dialog-footer">
            <button type="button" class="btn-sm btn-outline theme-secondary" :disabled="state.busy" @click="cancel">Cancel</button>
            <button type="submit" form="nyx-add-pf-form" class="btn-sm btn-solid theme-primary" :disabled="!canSubmit">Add PF</button>
        </div>
    </dialog>

</template>
