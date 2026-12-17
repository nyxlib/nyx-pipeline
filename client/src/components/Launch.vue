<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, inject, onBeforeUnmount, onMounted, reactive, ref, useId} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import {environmentBindings} from '../utilities/environment.js';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const configStore = inject('addon').configStore();

/*--------------------------------------------------------------------------------------------------------------------*/

const props = defineProps({rpc: Object, version: Object});
const emit = defineEmits(['close', 'started']);

const fieldId = useId();
const modal = ref(null);

const state = reactive({
    datasets: [],
    bindings: {},
    targets: Object.keys(props.version.expanded.outputs),

    threads: null,
    memory: null,
    policy: 'fail_fast',
    deferred: false,
    scheduledAt: new Date(Math.ceil(Date.now() / 60000) * 60000 + 60000),

    loaded: false,
    busy: false,
    error: '',
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* COMPUTED                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;

const slots = computed(() => props.version.expanded.inputs);
const terminal = computed(() => Object.values(props.version.expanded.tasks).some(task =>
    task.installation_id === 'nyx.builtin.end.v1'));

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const browse = (name) => {

    const binding = state.bindings[name];
    const id = binding.dataset_id;
    binding.inventory = [];
    binding.file = '';
    binding.paths = '';

    if(id)
    {
        return Promise.resolve().then(() => props.rpc.call('datasets.list_files', {dataset_id: id, limit: 1000})).then(files => {

            if(binding.dataset_id === id)
            {
                binding.inventory = files;
            }
        }).catch(exception => {
            state.error = exception.message;
        });
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const cancel = () => {

    if(!state.busy)
    {
        modal.value?.close();
        emit('close');
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const submit = () => {

    if(state.busy || !state.loaded)
    {
        return;
    }

    state.busy = true;
    state.error = '';

    return Promise.resolve().then(() => {
        const inputs = {};

        /*------------------------------------------------------------------------------------------------------------*/
        /* BUILD DATASET BINDINGS                                                                                     */
        /*------------------------------------------------------------------------------------------------------------*/

        for(const [name, declarations] of Object.entries(slots.value))
        {
            const binding = state.bindings[name];

            if(binding.dataset_id)
            {
                inputs[name] = {
                    dataset_id: binding.dataset_id,
                    files: binding.paths.split('\n').map(path => path.trim()).filter(Boolean),
                };
            }
            else if(declarations.some(item => item.required))
            {
                throw new Error(`Missing input: ${name}`);
            }
        }

        if(!state.targets.length)
        {
            throw new Error('Select at least one output.');
        }

        const body = {
            pipeline_id: props.version.pipeline_id,
            version: props.version.version,
            inputs,
            targets: state.targets,
            resources: {threads: state.threads, mem_mb: state.memory},
            failure_policy: state.policy,
            environment: environmentBindings(configStore.globals.nyxPipeline?.environment || []),
        };

        /*------------------------------------------------------------------------------------------------------------*/
        /* SCHEDULE EXECUTION                                                                                         */
        /*------------------------------------------------------------------------------------------------------------*/

        if(state.deferred)
        {
            if(!(state.scheduledAt instanceof Date) || !(state.scheduledAt.getTime() > Date.now()))
            {
                throw new Error('Select a future execution date and time.');
            }

            body.scheduled_at = state.scheduledAt.toISOString();
        }

        return props.rpc.call('runs.create_run', {body}).then(result => {
            modal.value?.close();
            emit('started', result.id);
        });
    }).catch(exception => {
        state.error = exception.message;
    }).finally(() => {
        state.busy = false;
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* INITIALIZATION                                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

onMounted(() => {

    modal.value.showModal();

    return Promise.resolve().then(() => Promise.all([
        Object.keys(slots.value).length ? props.rpc.call('datasets.list_datasets') : Promise.resolve([]),
        props.rpc.call('system.get_resources'),
    ])).then(([items, resources]) => {
        state.datasets = items;
        state.threads = resources.threads;
        state.memory = resources.mem_mb;

        for(const name of Object.keys(slots.value))
        {
            state.bindings[name] = {dataset_id: '', paths: '', inventory: [], file: ''};
        }

        state.loaded = true;
    }).catch(exception => {
        state.error = exception.message;
    });
});

/*--------------------------------------------------------------------------------------------------------------------*/

onBeforeUnmount(() => {
    modal.value?.close();
});

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <dialog ref="modal" class="dialog dialog-lg" :aria-labelledby="`${fieldId}-title`" @cancel.prevent="cancel">
        <div class="dialog-header">
            <h1 class="dialog-title" :id="`${fieldId}-title`">Run workflow · Published v{{ version.version }}</h1>
            <button type="button" class="btn-close" aria-label="Close" :disabled="state.busy" @click="cancel"></button>
        </div>
        <div class="dialog-body">
            <div v-if="!state.loaded && !state.error" class="small text-muted" role="status">Loading workflow resources…</div>
            <form v-if="state.loaded" :id="`${fieldId}-form`" @submit.prevent="submit">

                <!-- *********************************************************************************************** -->
                <!-- INPUT DATASETS                                                                                  -->
                <!-- *********************************************************************************************** -->

                <fieldset v-for="(binding, name) in state.bindings" :key="name" class="border rounded p-2 mb-3" :disabled="state.busy">
                    <legend class="float-none w-auto fs-6 px-1">{{ name }} · {{ slots[name][0].type }}<span v-if="slots[name].some(item => item.required)"> *</span></legend>
                    <select class="form-control form-control-sm mb-2" v-model="binding.dataset_id" aria-label="Dataset" @change="browse(name)">
                        <option v-for="dataset in state.datasets"
                            :key="dataset.id"
                            :value="dataset.id">{{ dataset.name }}</option>
                    </select>
                    <button v-if="binding.dataset_id" class="btn-sm btn-outline theme-secondary mb-2" type="button"
                        @click="binding.dataset_id = ''; browse(name)">Clear dataset</button>
                    <select v-if="binding.inventory.length"
                        class="form-control form-control-sm mb-2"
                        aria-label="Add file from first 1000 entries"
                        v-model="binding.file"
                        @change="binding.paths += (binding.paths ? '\n' : '') + binding.file; binding.file = ''">
                        <option v-for="file in binding.inventory" :key="file" :value="file">{{ file }}</option>
                    </select>
                    <textarea class="form-control form-control-sm font-monospace"
                        v-model="binding.paths"
                        rows="3"
                        placeholder="Relative server paths, one per line" />
                    <small class="text-muted">{{ slots[name][0].extensions.join(', ') }}</small>
                </fieldset>

                <!-- *********************************************************************************************** -->
                <!-- OUTPUT TARGETS                                                                                  -->
                <!-- *********************************************************************************************** -->

                <h6 v-if="!terminal">Output targets</h6>
                <div v-for="name in terminal ? [] : Object.keys(version.expanded.outputs)" :key="name" class="form-field">
                    <input class="check"
                        type="checkbox"
                        :id="`${fieldId}-target-${name}`"
                        :value="name"
                        v-model="state.targets"
                        :disabled="state.busy" />
                    <label :for="`${fieldId}-target-${name}`">{{ name }}</label>
                </div>

                <!-- *********************************************************************************************** -->
                <!-- EXECUTION RESOURCES                                                                             -->
                <!-- *********************************************************************************************** -->

                <div class="row mt-3 mb-3">
                    <div class="col form-field">
                        <label class="form-label" :for="`${fieldId}-threads`">Threads</label>
                        <input :id="`${fieldId}-threads`" class="form-control" type="number" min="1" required v-model.number="state.threads" :disabled="state.busy" />
                    </div>
                    <div class="col form-field">
                        <label class="form-label" :for="`${fieldId}-memory`">Memory (MiB)</label>
                        <input :id="`${fieldId}-memory`" class="form-control" type="number" min="1" required v-model.number="state.memory" :disabled="state.busy" />
                    </div>
                    <div class="col form-field">
                        <label class="form-label" :for="`${fieldId}-policy`">Failure policy</label>
                        <select :id="`${fieldId}-policy`" class="form-control" v-model="state.policy" :disabled="state.busy">
                            <option value="fail_fast">Fail fast</option>
                            <option value="keep_going">Keep going</option>
                        </select>
                    </div>
                </div>
                <!-- *********************************************************************************************** -->
                <!-- EXECUTION SCHEDULE                                                                              -->
                <!-- *********************************************************************************************** -->

                <div class="vstack gap-3">
                    <div class="form-field">
                        <label class="form-label" :for="`${fieldId}-schedule`">Execution</label>
                        <select :id="`${fieldId}-schedule`" class="form-control" v-model="state.deferred" :disabled="state.busy">
                            <option :value="false">Run now</option>
                            <option :value="true">Run later</option>
                        </select>
                    </div>
                    <fieldset v-if="state.deferred" :disabled="state.busy">
                        <div class="form-field">
                            <label class="form-label" :for="`${fieldId}-scheduled-at`">Scheduled date and time ({{ timeZone }})</label>
                            <date-time :id="`${fieldId}-scheduled-at`" v-model="state.scheduledAt" mode="datetime" :inline="true" />
                        </div>
                    </fieldset>
                </div>
            </form>
            <div v-if="state.error" class="alert theme-danger small mb-0" :class="{'mt-3': state.loaded}" role="alert">
                {{ state.error }}
            </div>
        </div>
        <div class="dialog-footer">
            <button type="button" class="btn-sm btn-outline theme-secondary" :disabled="state.busy" @click="cancel">Cancel</button>
            <button type="submit" :form="`${fieldId}-form`" class="btn-sm btn-solid theme-success"
                :disabled="state.busy || !state.loaded">{{ state.deferred ? 'Schedule run' : 'Start run' }}</button>
        </div>
    </dialog>

</template>
