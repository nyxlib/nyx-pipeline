<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, inject, reactive, watch} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import {useActions, useRefresh, useToolbar} from '../utilities/view.js';
import {downloadFile} from '../utilities/transfer.js';

import NyxNotice from '../components/Notice.vue';
import NyxSearch from '../components/Search.vue';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const dialog = inject('dialog');

const props = defineProps({rpc: Object, runId: String});
const {busy, error, action, background} = useActions();

const toolbar = useToolbar();

const state = reactive({
    execution: {
        runs: [],
        filter: '',
        selected: '',
        run: null,
        tasks: [],
    },

    log: {
        entries: [],
        id: '',
        text: '',
        visible: false,
    },

    artifact: {
        entries: [],
        selected: null,
        member: '',
    },

    document: {
        content: null,
        name: '',
    },
});

const terminal = ['SUCCEEDED', 'FAILED', 'CANCELLED', 'INTERRUPTED'];

const stateThemes = {
    PENDING: 'theme-secondary',
    SCHEDULED: 'theme-info',
    QUEUED: 'theme-secondary',
    PREPARING: 'theme-info',
    RUNNING: 'theme-primary',
    CANCELLING: 'theme-warning',
    SUCCEEDED: 'theme-success',
    FAILED: 'theme-danger',
    CANCELLED: 'theme-warning',
    INTERRUPTED: 'theme-warning',
    SKIPPED: 'theme-secondary',
};

let generation = 0;

let selecting = false;

/*--------------------------------------------------------------------------------------------------------------------*/
/* COMPUTED                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

const filtered = computed(() => {

    const query = state.execution.filter.toLowerCase();

    return state.execution.runs.filter(item => JSON.stringify(item).toLowerCase().includes(query));
});

const completed = computed(() => state.execution.tasks.filter(item => item.state === 'SUCCEEDED').length);
const active = computed(() => ['SCHEDULED', 'QUEUED', 'PREPARING', 'RUNNING', 'CANCELLING'].includes(state.execution.run?.state));

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const formatDate = (value) => {

    const date = new Date(value || NaN);

    return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString();
};

/*--------------------------------------------------------------------------------------------------------------------*/

const refresh = (current = () => true) => {

    const id = state.execution.selected;
    const revision = ++generation;

    return props.rpc.call('runs.list_runs').then(items => {

        if(!current() || revision !== generation)
        {
            return;
        }

        if(JSON.stringify(state.execution.runs) !== JSON.stringify(items))
        {
            state.execution.runs = items;
        }

        if(!id)
        {
            return;
        }

        if(!items.some(item => item.id === id))
        {
            return select('');
        }

        return Promise.all([
            props.rpc.call('runs.get_run', {run_id: id}),
            props.rpc.call('runs.list_tasks', {run_id: id}),
            props.rpc.call('runs.list_logs', {run_id: id}),
        ]).then(([run, jobs, files]) => {

            if(!current() || revision !== generation || state.execution.selected !== id)
            {
                return;
            }

            state.execution.run = run;
            state.execution.tasks = jobs;

            const entries = files.map(item => ({id: item.id, path: item.path}));

            if(JSON.stringify(state.log.entries) !== JSON.stringify(entries))
            {
                state.log.entries = entries;
            }

            if(!entries.some(item => item.id === state.log.id))
            {
                state.log.id = '';
                state.log.text = '';
            }

            if(!state.log.id && ['FAILED', 'INTERRUPTED'].includes(run.state))
            {
                const prefix = `run-${String(run.attempt).padStart(4, '0')}/`;
                const file = files.find(item => item.path === `${prefix}snakemake.log`) ||
                             files.find(item => item.path === `${prefix}worker.log`);

                if(file)
                {
                    state.log.id = file.id;
                }
            }

            if(!state.log.id && entries.length)
            {
                state.log.id = entries[0].id;
            }

            /*--------------------------------------------------------------------------------------------------------*/
            /* PRODUCTS MAY NOT EXIST UNTIL THE WORKFLOW HAS BEEN COMPILED                                            */
            /*--------------------------------------------------------------------------------------------------------*/

            return Promise.resolve().then(() => props.rpc.call('runs.list_artifacts', {run_id: id})).then(products => {

                if(current() && revision === generation && JSON.stringify(state.artifact.entries) !== JSON.stringify(products))
                {
                    state.artifact.entries = products;
                }
            }).catch(exception => {
                if(exception.code !== 'NOT_FOUND')
                {
                    throw exception;
                }
            }).then(() => {
                if(current() && revision === generation && state.log.id && state.log.visible)
                {
                    const currentLog = state.log.id;

                    return props.rpc.call('runs.get_log', {run_id: id, log_id: currentLog}).then(text => {
                        if(current() && revision === generation && currentLog === state.log.id && state.log.visible)
                        {
                            state.log.text = text;
                        }
                    });
                }
            });
        });
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const select = (id) => {

    generation++;
    selecting = false;
    state.execution.selected = id;
    state.execution.run = null;
    state.execution.tasks = [];
    state.log.entries = [];
    state.artifact.entries = [];
    state.log.id = '';
    state.log.text = '';
    state.log.visible = false;
    state.document.content = null;
    state.document.name = '';
    state.artifact.selected = null;
    return refresh();
};

/*--------------------------------------------------------------------------------------------------------------------*/

const toggleRun = (id) => {

    return select(state.execution.selected === id ? '' : id);
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* EXECUTION COMMANDS                                                                                                 */
/*--------------------------------------------------------------------------------------------------------------------*/

const command = (name) => {

    const id = state.execution.selected;

    return Promise.resolve(dialog.confirm(`${name} this execution?`, 'Execution', {icon: 'question'})).then(confirmed => {
        if(confirmed)
        {
            return props.rpc.call(`runs.${name}_run`, {run_id: id}).then(result => {
                return name === 'restart' ? select(result.id) : refresh();
            });
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const deleteRun = (id, deleteData) => {

    const message = deleteData ? 'Delete this execution and all its generated data?' :
                                 'Delete this execution from the list but keep its generated data?';

    return Promise.resolve(dialog.confirm(message,
                                          'Delete execution', {icon: 'warning'})).then(confirmed => {
        if(confirmed)
        {
            generation++;

            return props.rpc.call('runs.delete_run', {run_id: id, delete_data: deleteData}).then(() => {
                return state.execution.selected === id ? select('') : refresh();
            });
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* ARTIFACTS AND WORKFLOW DOCUMENTS                                                                                   */
/*--------------------------------------------------------------------------------------------------------------------*/

const inspect = (item) => {

    return props.rpc.call('runs.get_artifact', {run_id: state.execution.selected, artifact_id: item.id}).then(artifact => {
        state.artifact.selected = artifact;
        state.artifact.member = artifact.files?.[0] || '';
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const download = () => {

    const item = state.artifact.selected;
    const filename = state.artifact.member || item.path;

    return props.rpc.download({run_id: state.execution.selected, artifact_id: item.id, member: state.artifact.member || null}).then(blob => {
        downloadFile(blob, filename.split('/').pop());
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const showDetails = (name) => {

    if(state.document.name === name)
    {
        state.document.content = null;
        state.document.name = '';

        return Promise.resolve();
    }

    const id = state.execution.selected;

    return props.rpc.call(`runs.get_${name}`, {
        run_id: id,
        ...(name === 'graph' ? {expanded: true} : {}),
    }).then(result => {
        if(state.execution.selected === id)
        {
            state.document.content = result;
            state.document.name = name;
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const focusSelect = () => {

    if(!selecting)
    {
        selecting = true;
        generation++;
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const blurSelect = () => {

    selecting = false;
};

/*--------------------------------------------------------------------------------------------------------------------*/

const selectLog = () => {

    state.log.visible = true;

    const id = state.execution.selected;
    const logId = state.log.id;

    return props.rpc.call('runs.get_log', {run_id: id, log_id: logId}).then(text => {
        if(state.execution.selected === id && state.log.id === logId && state.log.visible)
        {
            state.log.text = text;
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const toggleLog = () => {

    if(state.log.visible)
    {
        state.log.visible = false;
        state.log.text = '';

        return Promise.resolve();
    }
    else
    {
        return selectLog();
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const poll = () => {

    if(!selecting)
    {
        return background(current => refresh(() => current() && !selecting));
    }

    return Promise.resolve();
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* WATCHERS                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

watch(() => props.runId, id => {
    if(id && id !== state.execution.selected)
    {
        action(() => select(id));
    }
}, {immediate: true});

/*--------------------------------------------------------------------------------------------------------------------*/
/* INITIALIZATION                                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

useRefresh(poll);

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div class="nyx-flex-content h-100 d-flex flex-column">
        <div class="nyx-flex-content flex-grow-1 overflow-auto p-3">
            <!-- *************************************************************************************************** -->
            <!-- EXECUTIONS                                                                                          -->
            <!-- *************************************************************************************************** -->

            <div class="table-responsive">
                <table class="table table-sm align-middle mb-0">
                    <thead>
                        <tr>
                            <th>Run</th>
                            <th>Pipeline</th>
                            <th>Version</th>
                            <th>Submitted</th>
                            <th>Scheduled</th>
                            <th>Started</th>
                            <th>State</th>
                            <th>Attempt</th>
                            <th class="text-center">Tools</th>
                        </tr>
                    </thead>
                    <tbody>
                        <template v-for="item in filtered" :key="item.id">
                            <tr :class="{'table-active': state.execution.selected === item.id}">
                                <td>
                                    <button class="btn-sm btn-outline theme-primary"
                                        type="button"
                                        :aria-expanded="state.execution.selected === item.id"
                                        @click="action(() => toggleRun(item.id))">
                                        <i :class="state.execution.selected === item.id ? 'bi bi-chevron-down' : 'bi bi-chevron-right'"></i>
                                        {{ item.id }}
                                    </button>
                                </td>
                                <td>
                                    <span data-bs-toggle="tooltip" data-bs-placement="bottom" :data-bs-title="item.pipeline_id">{{ item.pipeline_name || item.pipeline_id }}</span>
                                </td>
                                <td>{{ item.version }}</td>
                                <td class="text-nowrap">{{ formatDate(item.created_at) }}</td>
                                <td class="text-nowrap">{{ formatDate(item.scheduled_at) }}</td>
                                <td class="text-nowrap">{{ formatDate(item.started_at) }}</td>
                                <td>
                                    <span class="chip" :class="stateThemes[item.state] || 'theme-secondary'">{{ item.state }}</span>
                                </td>
                                <td>{{ item.attempt }}</td>
                                <td class="text-center text-nowrap">
                                    <button class="btn-sm btn-link me-2"
                                        type="button"
                                        data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Delete run"
                                        aria-label="Delete run"
                                        :disabled="busy || !terminal.includes(item.state)"
                                        @click="action(() => deleteRun(item.id, false))">
                                        <i class="bi bi-trash2 fg-warning"></i>
                                    </button>
                                    <button class="btn-sm btn-link"
                                        type="button"
                                        data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Delete run and data"
                                        aria-label="Delete run and data"
                                        :disabled="busy || !terminal.includes(item.state)"
                                        @click="action(() => deleteRun(item.id, true))">
                                        <i class="bi bi-trash2 fg-danger"></i>
                                    </button>
                                </td>
                            </tr>

                            <!-- *********************************************************************************** -->
                            <!-- SELECTED EXECUTION                                                                  -->
                            <!-- *********************************************************************************** -->

                            <tr v-if="state.execution.selected === item.id && state.execution.run?.id === item.id">
                                <td colspan="9" class="p-3">
                                    <div class="border rounded p-3 mb-3">
                                        <h6>{{ state.execution.run.id }} · {{ state.execution.run.state }}</h6>
                                        <div class="small text-danger" v-if="state.execution.run.error">{{ state.execution.run.error }}</div>
                                        <div class="small text-muted" v-else-if="state.execution.run.state === 'SCHEDULED'">Scheduled for {{ formatDate(state.execution.run.scheduled_at) }}</div>
                                        <div class="small text-muted" v-else-if="state.execution.run.state === 'QUEUED'">Waiting for available resources</div>
                                        <div class="small text-muted" v-else-if="state.execution.run.state === 'PREPARING'">Preparing workflow / Snakemake dry run</div>
                                        <div class="progress my-2" role="progressbar" :aria-valuenow="completed" :aria-valuemax="state.execution.tasks.length">
                                            <div class="progress-bar"
                                                :style="{width: `${state.execution.tasks.length ? completed / state.execution.tasks.length * 100 : 0}%`}"></div>
                                        </div>
                                        <div class="small text-muted mb-2">{{ completed }} / {{ state.execution.tasks.length }} tasks succeeded</div>
                                        <div class="d-flex gap-2 flex-wrap">
                                            <button class="btn-sm btn-outline theme-danger"
                                                :disabled="busy || !['SCHEDULED', 'QUEUED', 'PREPARING', 'RUNNING'].includes(state.execution.run.state)"
                                                @click="action(() => command('cancel'))">Cancel</button>
                                            <button class="btn-sm btn-outline theme-primary"
                                                :disabled="busy || !['CANCELLED', 'INTERRUPTED'].includes(state.execution.run.state)"
                                                @click="action(() => command('resume'))">Resume</button>
                                            <button class="btn-sm btn-outline theme-primary"
                                                :disabled="busy || state.execution.run.state !== 'FAILED'"
                                                @click="action(() => command('retry'))">Retry</button>
                                            <button class="btn-sm btn-outline theme-primary"
                                                :disabled="busy || active"
                                                @click="action(() => command('restart'))">Restart</button>
                                            <button class="btn-sm btn-outline theme-secondary"
                                                :aria-expanded="state.document.name === 'workflow'"
                                                @click="action(() => showDetails('workflow'))">Snakefile</button>
                                            <button class="btn-sm btn-outline theme-secondary"
                                                :aria-expanded="state.document.name === 'graph'"
                                                @click="action(() => showDetails('graph'))">Expanded graph</button>
                                            <button class="btn-sm btn-outline theme-secondary"
                                                :aria-expanded="state.document.name === 'manifest'"
                                                @click="action(() => showDetails('manifest'))">Manifest</button>
                                        </div>
                                    </div>
                                    <div v-if="state.document.content !== null" class="border rounded p-2 mb-3">
                                        <pre class="nyx-log small overflow-auto text-break mb-0">{{ state.document.content.snakefile ?? JSON.stringify(state.document.content, null, 2) }}</pre>
                                    </div>
                                    <h6>Tasks</h6>
                                    <table class="table table-sm align-middle">
                                        <thead>
                                            <tr>
                                                <th class="bg-secondary bg-opacity-10">Task</th>
                                                <th class="bg-secondary bg-opacity-10">PF</th>
                                                <th class="bg-secondary bg-opacity-10">State</th>
                                                <th class="bg-secondary bg-opacity-10">Attempts</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            <tr v-for="item in state.execution.tasks" :key="item.id">
                                                <td class="bg-secondary bg-opacity-10">{{ item.id }}</td>
                                                <td class="bg-secondary bg-opacity-10">{{ item.pf }}</td>
                                                <td class="bg-secondary bg-opacity-10">
                                                    <span class="chip" :class="stateThemes[item.state] || 'theme-secondary'">{{ item.state }}</span>
                                                    <div v-if="item.state === 'RUNNING' && item.attempts.at(-1)?.message"
                                                        class="small text-muted">{{ item.attempts.at(-1).message }}</div>
                                                    <div v-if="item.state === 'FAILED' && item.attempts.at(-1)?.error"
                                                        class="small text-danger">{{ item.attempts.at(-1).error }}</div>
                                                </td>
                                                <td class="bg-secondary bg-opacity-10">{{ item.attempts.length }}</td>
                                            </tr>
                                        </tbody>
                                    </table>
                                    <h6>Artifacts</h6>
                                    <table class="table table-sm align-middle">
                                        <thead>
                                            <tr>
                                                <th class="bg-secondary bg-opacity-10">Task / slot</th>
                                                <th class="bg-secondary bg-opacity-10">Targets</th>
                                                <th class="bg-secondary bg-opacity-10">Type</th>
                                                <th class="bg-secondary bg-opacity-10">Tools</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            <tr v-for="item in state.artifact.entries" :key="item.id">
                                                <td class="bg-secondary bg-opacity-10">{{ item.task_id }} / {{ item.slot }}</td>
                                                <td class="bg-secondary bg-opacity-10">{{ item.targets.join(', ') }}</td>
                                                <td class="bg-secondary bg-opacity-10">{{ item.type }}</td>
                                                <td class="bg-secondary bg-opacity-10">
                                                    <button class="btn-sm btn-outline theme-primary"
                                                        @click="action(() => inspect(item))">Inspect</button>
                                                </td>
                                            </tr>
                                        </tbody>
                                    </table>
                                    <div v-if="state.artifact.selected" class="border rounded p-2">
                                        <p class="small text-break">{{ state.artifact.selected.path }}</p>
                                        <select v-if="state.artifact.selected.files" class="form-control form-control-sm mb-2" v-model="state.artifact.member"
                                            aria-label="Artifact member"
                                            :disabled="!state.artifact.selected.files.length"
                                            @pointerdown="focusSelect" @focus="focusSelect" @blur="blurSelect">
                                            <option v-for="file in state.artifact.selected.files" :key="file" :value="file">{{ file }}</option>
                                        </select>
                                        <button class="btn-sm btn-solid theme-primary"
                                            :disabled="busy || (state.artifact.selected.files && !state.artifact.member)"
                                            @click="action(download)">Download</button>
                                        <button class="btn-sm btn-outline theme-secondary ms-2" @click="state.artifact.selected = null">Close</button>
                                    </div>
                                    <h6 class="mt-3">Logs</h6>
                                    <div class="input-group input-group-sm mb-2">
                                        <select class="form-control form-control-sm" v-model="state.log.id"
                                            aria-label="Log"
                                            :disabled="!state.log.entries.length"
                                            @pointerdown="focusSelect" @focus="focusSelect" @blur="blurSelect"
                                            @change="action(selectLog)">
                                            <option v-for="item in state.log.entries"
                                                :key="item.id"
                                                :value="item.id">{{ item.path }}</option>
                                        </select>
                                        <button class="btn-sm btn-outline theme-secondary"
                                            type="button"
                                            :disabled="!state.log.id"
                                            @click="action(toggleLog)">
                                            {{ state.log.visible ? 'Hide log' : 'Show log' }}
                                        </button>
                                    </div>
                                    <pre v-if="state.log.id && state.log.visible" class="nyx-log small overflow-auto text-break border rounded p-2">{{ state.log.text }}</pre>
                                </td>
                            </tr>
                        </template>
                    </tbody>
                </table>
            </div>
        </div>

        <nyx-notice v-if="error" :error="error" @dismiss="error = ''" />
    </div>

    <!-- *********************************************************************************************************** -->
    <!-- BUTTONS                                                                                                     -->
    <!-- *********************************************************************************************************** -->

    <teleport to="#nyx_toolbar" v-if="toolbar">

        <div class="d-flex align-items-center gap-2">
            <nyx-search v-model="state.execution.filter"
                class="w-auto mb-0"
                label="Filter runs"
                placeholder="Filter runs…" />

            <button class="btn-sm btn-outline theme-secondary"
                type="button"
                :disabled="busy"
                @click="action(refresh)">
                <i class="bi bi-arrow-clockwise"></i> Refresh
            </button>
        </div>

    </teleport>

    <!-- *********************************************************************************************************** -->

</template>
