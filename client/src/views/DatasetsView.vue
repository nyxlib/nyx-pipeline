<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {inject, reactive, useId} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import {useActions, useRefresh} from '../utilities/view.js';

import NyxNotice from '../components/Notice.vue';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const dialog = inject('dialog');

const props = defineProps({rpc: Object});
const {busy, error, action, background} = useActions();

const fieldId = useId();

const state = reactive({
    datasets: [],
    selected: null,

    name: '',
    root: '',

    search: '',
    offset: 0,
    files: [],
});

const limit = 100;

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const refresh = (current = () => true) => {

    return props.rpc.call('datasets.list_datasets').then(items => {
        if(current())
        {
            state.datasets = items;
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const register = () => {

    return props.rpc.call('datasets.create_dataset', {body: {name: state.name, root: state.root}}).then(() => {
        state.name = '';
        state.root = '';

        return refresh();
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const browse = (item, page = 0) => {

    state.selected = item;
    state.offset = page;

    return props.rpc.call('datasets.list_files', {dataset_id: item.id, offset: page, limit, search: state.search}).then(files => {
        state.files = files;
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const remove = (item) => {

    return Promise.resolve(dialog.confirm('Unregister this dataset? Source files will not be deleted.',
                                          'Unregister dataset', {icon: 'warning'})).then(confirmed => {
        if(confirmed)
        {
            return props.rpc.call('datasets.delete_dataset', {dataset_id: item.id}).then(() => {
                if(state.selected?.id === item.id)
                {
                    state.selected = null;
                    state.files = [];
                }

                return refresh();
            });
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* INITIALIZATION                                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

useRefresh(() => background(refresh), 5000);

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div class="nyx-flex-content h-100 d-flex flex-column">
        <div class="nyx-flex-content flex-grow-1 overflow-auto p-3">
            <h5>Datasets</h5>

            <!-- *************************************************************************************************** -->
            <!-- REGISTER DATASET                                                                                    -->
            <!-- *************************************************************************************************** -->

            <form class="row g-2 align-items-end mb-3" @submit.prevent="action(register)">
                <div class="col-md-4 form-field">
                    <label :for="`${fieldId}-name`">Dataset name</label>
                    <input :id="`${fieldId}-name`" class="form-control" v-model.trim="state.name" required />
                </div>
                <div class="col-md-6 form-field">
                    <label :for="`${fieldId}-root`">Server directory</label>
                    <input :id="`${fieldId}-root`" class="form-control" v-model.trim="state.root" required placeholder="/data/observations/session" />
                </div>
                <div class="col-md-2">
                    <button class="btn-solid theme-primary" :disabled="busy">Register</button>
                </div>
            </form>
            <button class="btn-sm btn-outline theme-secondary mb-2"
                :disabled="busy"
                @click="action(refresh)">Refresh</button>

            <!-- *************************************************************************************************** -->
            <!-- REGISTERED DATASETS                                                                                 -->
            <!-- *************************************************************************************************** -->

            <table class="table table-sm align-middle">
                <thead>
                    <tr>
                        <th>Name</th>
                        <th>Server root</th>
                        <th>Actions</th>
                    </tr>
                </thead>
                <tbody>
                    <tr v-for="item in state.datasets" :key="item.id" :class="{'table-active': state.selected?.id === item.id}">
                        <td>{{ item.name }}</td>
                        <td class="text-break">{{ item.root }}</td>
                        <td>
                            <button class="btn-sm btn-outline theme-primary me-1"
                                @click="action(() => browse(item))">Browse</button>
                            <button class="btn-sm btn-outline theme-danger"
                                @click="action(() => remove(item))">Remove</button>
                        </td>
                    </tr>
                </tbody>
            </table>

            <!-- *************************************************************************************************** -->
            <!-- DATASET CONTENTS                                                                                    -->
            <!-- *************************************************************************************************** -->

            <div v-if="state.selected" class="border rounded p-3">
                <h6>{{ state.selected.name }} · Files</h6>
                <form class="input-group input-group-sm mb-2" @submit.prevent="action(() => browse(state.selected))">
                    <input class="form-control" v-model="state.search" placeholder="Filter relative paths" />
                    <button class="btn-outline theme-primary">Search</button>
                </form>
                <div class="font-monospace small text-break" v-for="file in state.files" :key="file">{{ file }}</div>
                <div class="d-flex gap-2 mt-3">
                    <button class="btn-sm btn-outline theme-secondary"
                        :disabled="busy || state.offset === 0"
                        @click="action(() => browse(state.selected, state.offset - limit))">Previous</button>
                    <button class="btn-sm btn-outline theme-secondary"
                        :disabled="busy || state.files.length < limit"
                        @click="action(() => browse(state.selected, state.offset + limit))">Next</button>
                    <small class="text-muted align-self-center">Offset {{ state.offset }} · {{ state.files.length }} files</small>
                </div>
            </div>
        </div>

        <nyx-notice v-if="error" :error="error" @dismiss="error = ''" />
    </div>

</template>
