<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, inject, reactive, ref, useId} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import {useActions, useRefresh, useToolbar} from '../utilities/view.js';

import NyxSearch from '../components/Search.vue';
import NyxNotice from '../components/Notice.vue';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const dialog = inject('dialog');

const props = defineProps({rpc: Object});
const {busy, error, message, action, background} = useActions();

const toolbar = useToolbar();
const fieldId = useId();

const repositoryTabs = ref(null);

const state = reactive({
    catalogue: {
        active: true,
        id: 'official',
        catalogs: [],
        entries: [],
        search: '',
    },

    git: {
        url: '',
        referenceType: 'tag',
        referenceValue: '',
        references: [],
        selectedReference: '',
    },

    inventory: {
        installations: [],
        details: {},
    },

    operation: {
        record: null,
        logs: '',
    },
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* COMPUTED                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

const canInstall = computed(() => !!state.git.url && !!state.git.referenceValue &&
    !['QUEUED', 'RUNNING'].includes(state.operation.record?.state));

const filtered = computed(() => {

    const query = state.catalogue.search.toLowerCase();

    return state.catalogue.entries.filter(entry => JSON.stringify(entry).toLowerCase().includes(query));
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const refresh = (current = () => true) => {

    const id = state.catalogue.id;
    return Promise.all([
        props.rpc.call('catalogs.list_catalogs'),
        props.rpc.call('pfs.list_pfs'),
        props.rpc.call('catalogs.list_entries', {catalog_id: id}),
    ]).then(([available, installed, items]) => {

        if(current() && id === state.catalogue.id)
        {
            state.catalogue.catalogs = available;
            state.inventory.installations = installed.filter(item => item.repository_id !== 'nyx.builtin');
            state.catalogue.entries = items;
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const selectEntry = (entry) => {

    state.git.url = entry.URL;
    state.git.referenceType = 'tag';
    state.git.referenceValue = entry.tag;
    state.git.references = [];

    repositoryTabs.value?.querySelector('button.nyx-pipeline-tab-install')?.click();
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* GIT REVISIONS                                                                                                      */
/*--------------------------------------------------------------------------------------------------------------------*/

const install = () => {

    if(!canInstall.value)
    {
        return Promise.resolve();
    }

    const body = {
        URL: state.git.url,
        ref: {type: state.git.referenceType, value: state.git.referenceValue},
    };

    return Promise.resolve(dialog.confirm('Install trusted code from this Git repository? Installation executes code on the server.',
                                          'Install Git revision', {icon: 'warning'})).then(confirmed => {
        if(confirmed)
        {
            return props.rpc.call('repositories.create_revision', {body}).then(record => {
                state.operation.record = record;
                state.operation.logs = '';

                return refresh();
            });
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const browseRefs = () => {

    if(!state.git.url)
    {
        return Promise.reject(new Error('A Git URL is required.'));
    }

    const origin = state.git.url;

    return props.rpc.call('repositories.list_refs', {URL: origin}).then(items => {
        if(origin === state.git.url)
        {
            state.git.selectedReference = '';
            state.git.references = items;
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const chooseRef = (value) => {

    if(value.startsWith('refs/heads/'))
    {
        state.git.referenceType = 'branch';
        state.git.referenceValue = value.slice(11);
    }
    else if(value.startsWith('refs/tags/'))
    {
        state.git.referenceType = 'tag';
        state.git.referenceValue = value.slice(10);
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* CATALOGUE AND OPERATION STATUS                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

const refreshCatalog = () => {

    return props.rpc.call('catalogs.refresh_catalog', {catalog_id: state.catalogue.id}).then(record => {
        state.operation.record = record;
        state.operation.logs = '';
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const updateOperation = () => {

    if(!state.operation.record || busy.value || !['QUEUED', 'RUNNING'].includes(state.operation.record.state))
    {
        return Promise.resolve();
    }

    const id = state.operation.record.id;

    return Promise.resolve().then(() => Promise.all([
        props.rpc.call('repositories.get_operation', {operation_id: id}),
        props.rpc.call('repositories.get_operation_logs', {operation_id: id}),
    ])).then(([record, log]) => {
        if(state.operation.record?.id === id)
        {
            state.operation.record = record;
            state.operation.logs = log;

            if(!['QUEUED', 'RUNNING'].includes(record.state))
            {
                return refresh();
            }
        }
    }).catch(exception => {
        error.value = exception.message;
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* INSTALLED PROCESSING FUNCTIONS                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

const inspect = (item, event) => {

    const id = item.installation_id;

    if(event.currentTarget.getAttribute('aria-expanded') === 'true' || state.inventory.details[id]?.loading)
    {
        return;
    }

    state.inventory.details[id] = {loading: true, data: null, error: ''};

    return Promise.resolve().then(() => props.rpc.call('repositories.get_dependencies', {installation_id: id})).then(details => {

        state.inventory.details[id].data = details;

    }).catch(exception => {

        state.inventory.details[id].error = exception.message;

    }).finally(() => {

        state.inventory.details[id].loading = false;
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const remove = (item) => {

    return Promise.resolve(dialog.confirm('Uninstall this PF and its dependent PFs? Workflows and existing runs will be preserved.',
                                          'Remove installation', {icon: 'warning'})).then(confirmed => {
        if(confirmed)
        {
            return props.rpc.call('repositories.delete_installation', {installation_id: item.installation_id}).then(() => refresh());
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* INITIALIZATION                                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

useRefresh(updateOperation);
useRefresh(() => background(refresh), 5000);

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div class="nyx-flex-content h-100 d-flex flex-column">
        <div class="nyx-flex-content flex-grow-1 overflow-auto">
            <div class="col-12 md:col-9 mx-auto d-flex flex-column gap-5">

                <!-- *********************************************************************************************** -->
                <!-- CATALOGUE AND INSTALLATION                                                                      -->
                <!-- *********************************************************************************************** -->

                <div ref="repositoryTabs">
                    <nav-tabs card class="shadow-sm">
                        <template #button>
                            <div v-if="state.catalogue.active" class="d-flex align-items-center gap-2">
                                <button class="btn-sm btn-outline theme-primary"
                                    type="button"
                                    :disabled="busy"
                                    @click="action(refreshCatalog)">Fetch catalogue</button>
                                <nyx-search v-model="state.catalogue.search"
                                    class="w-auto mb-0"
                                    label="Filter catalogue"
                                    placeholder="Filter catalogue…" />
                            </div>
                            <button v-else
                                class="btn-sm btn-solid theme-primary"
                                type="button"
                                :disabled="busy || !canInstall"
                                @click="action(install)">Install</button>
                        </template>

                        <tab-pane title="Catalogue" :rank="0" @shown="state.catalogue.active = true">
                            <div class="form-field mb-3">
                                <select class="form-control form-control-sm w-auto" aria-label="Catalogue"
                                    v-model="state.catalogue.id" @change="action(refresh)">
                                    <option v-for="item in state.catalogue.catalogs"
                                        :key="item.id"
                                        :value="item.id">{{ item.name }}</option>
                                </select>
                            </div>
                            <div class="d-flex flex-column gap-3">
                                <div v-for="entry in filtered" :key="entry.URL + entry.tag" class="border rounded p-3">
                                    <div class="d-flex align-items-center justify-content-between">
                                        <strong>{{ entry.name }}</strong>
                                        <button class="btn-sm btn-outline theme-primary"
                                            @click="selectEntry(entry)">Select</button>
                                    </div>
                                    <small>{{ entry.description }}</small>
                                    <div class="small text-muted">{{ entry.tag }} · {{ entry.licence }} · {{ entry.keywords.join(', ') }}</div>
                                </div>
                            </div>
                        </tab-pane>

                        <!-- *************************************************************************************** -->

                        <tab-pane title="Install Git revision" :rank="1" tab-class="nyx-pipeline-tab-install" @shown="state.catalogue.active = false">
                            <form class="d-flex flex-column gap-3" @submit.prevent="action(install)">

                                <div class="form-field">
                                    <label :for="`${fieldId}-url`">Git URL</label>
                                    <input :id="`${fieldId}-url`" class="form-control form-control-sm" v-model.trim="state.git.url" @input="state.git.references = []" required />
                                </div>

                                <div class="form-field">
                                    <label :for="`${fieldId}-reference`">Reference</label>
                                    <div class="d-flex align-items-center gap-3">
                                        <div class="input-group input-group-sm flex-grow-1">
                                            <select class="form-control" aria-label="Reference type" v-model="state.git.referenceType" style="max-width: 100px;">
                                                <option value="tag">Tag</option>
                                                <option value="branch">Branch</option>
                                                <option value="commit">Commit</option>
                                            </select>
                                            <input :id="`${fieldId}-reference`" class="form-control" v-model.trim="state.git.referenceValue" required />
                                        </div>
                                        <button class="btn-sm btn-outline theme-secondary flex-shrink-0"
                                            type="button"
                                            :disabled="busy || !state.git.url"
                                            @click="action(browseRefs)">Browse refs</button>
                                    </div>
                                </div>

                                <div v-if="state.git.references.length" class="form-field">
                                    <label :for="`${fieldId}-remote`">Remote references</label>
                                    <select :id="`${fieldId}-remote`" class="form-control form-control-sm"
                                        v-model="state.git.selectedReference"
                                        @change="chooseRef(state.git.selectedReference)">
                                        <option v-for="item in state.git.references"
                                            :key="item.ref"
                                            :value="item.ref">{{ item.ref }}</option>
                                    </select>
                                </div>

                            </form>
                        </tab-pane>

                    </nav-tabs>
                </div>

                <!-- *********************************************************************************************** -->
                <!-- INSTALLED PROCESSING FUNCTIONS                                                                  -->
                <!-- *********************************************************************************************** -->

                <div class="card shadow-sm">
                    <div class="card-header d-block">Installed Processing Functions</div>
                    <div class="card-body">
                        <div class="table-responsive">
                            <table class="table table-sm table-striped align-middle mb-0">
                                <thead>
                                    <tr>
                                        <th>Name</th>
                                        <th>Version</th>
                                        <th>Repository / commit</th>
                                        <th>Actions</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    <tr v-for="item in state.inventory.installations" :key="item.installation_id">
                                        <td>{{ item.descriptor.name }}<small class="d-block text-muted">{{ item.descriptor.id }}</small></td>
                                        <td>{{ item.descriptor.version }}</td>
                                        <td>{{ item.repository_id }} / <code>{{ item.commit.slice(0, 10) }}</code></td>
                                        <td>
                                            <button class="btn-sm btn-outline theme-secondary me-2"
                                                type="button"
                                                data-bs-toggle="collapse"
                                                :data-bs-target="`#${fieldId}-dependencies-${item.installation_id}`"
                                                :aria-controls="`${fieldId}-dependencies-${item.installation_id}`"
                                                aria-expanded="false"
                                                @click="inspect(item, $event)">Dependencies</button>
                                            <button class="btn-sm btn-outline theme-danger"
                                                @click="action(() => remove(item))">Remove</button>
                                        </td>
                                    </tr>
                                </tbody>
                            </table>
                        </div>
                        <div :id="`${fieldId}-dependencies`">
                            <div v-for="item in state.inventory.installations"
                                :key="item.installation_id"
                                :id="`${fieldId}-dependencies-${item.installation_id}`"
                                :data-bs-parent="`#${fieldId}-dependencies`"
                                class="collapse">
                                <div class="mt-3">
                                    <div v-if="state.inventory.details[item.installation_id]?.loading" class="small text-muted">Loading dependencies…</div>
                                    <div v-else-if="state.inventory.details[item.installation_id]?.error" class="alert theme-danger mb-0" role="alert">{{ state.inventory.details[item.installation_id].error }}</div>
                                    <pre v-else-if="state.inventory.details[item.installation_id]" class="nyx-log small overflow-auto text-break border rounded p-2 mb-0">{{ JSON.stringify(state.inventory.details[item.installation_id].data, null, 2) }}</pre>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

            </div>
        </div>

        <!-- ******************************************************************************************************* -->
        <!-- OPERATION STATUS                                                                                        -->
        <!-- ******************************************************************************************************* -->

        <div v-if="state.operation.record"
            class="alert align-items-start flex-shrink-0 m-2"
            :class="state.operation.record.state === 'FAILED' ? 'theme-danger' : state.operation.record.state === 'SUCCEEDED' ? 'theme-success' : 'theme-info'"
            :role="state.operation.record.state === 'FAILED' ? 'alert' : 'status'">
            <div class="nyx-flex-content flex-grow-1">
                <strong>{{ state.operation.record.kind }} — {{ state.operation.record.state }}</strong>
                <div v-if="state.operation.record.error" class="small text-break">{{ state.operation.record.error }}</div>
                <pre v-if="state.operation.logs" class="nyx-log small overflow-auto text-break mb-0" style="max-height: 15vh;">{{ state.operation.logs }}</pre>
            </div>
            <button v-if="!['QUEUED', 'RUNNING'].includes(state.operation.record.state)"
                class="btn-close"
                type="button"
                aria-label="Dismiss operation"
                @click="state.operation.record = null; state.operation.logs = ''" />
        </div>

        <nyx-notice v-if="error || message" :error="error" :message="message" @dismiss="error = ''; message = ''" />
    </div>

    <!-- *********************************************************************************************************** -->
    <!-- BUTTONS                                                                                                     -->
    <!-- *********************************************************************************************************** -->

    <teleport to="#nyx_toolbar" v-if="toolbar">

        <button class="btn-sm btn-outline theme-secondary"
            type="button"
            :disabled="busy"
            @click="action(refresh)">
            <i class="bi bi-arrow-clockwise"></i> Refresh
        </button>

    </teleport>

    <!-- *********************************************************************************************************** -->

</template>
