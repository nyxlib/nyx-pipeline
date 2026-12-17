<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, inject, reactive, watch} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import {IDENTIFIER} from '../utilities/graph.js';
import {environmentBindings} from '../utilities/environment.js';
import {createId} from '../utilities/request.js';

import NyxNotice from '../components/Notice.vue';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const addon = inject('addon');
const configStore = addon.configStore();

const state = reactive({
    dismissed: false,
    visible: {},
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* COMPUTED                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

const config = computed(() => configStore.globals.nyxPipeline);
const variables = computed(() => config.value.environment || []);

const error = computed(() => {

    if(!IDENTIFIER.test(config.value.device))
    {
        return 'Invalid Pipeline device identifier.';
    }

    try
    {
        environmentBindings(variables.value);

        return '';
    }
    catch(exception)
    {
        return exception.message;
    }
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* WATCHERS                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

watch(error, () => {

    state.dismissed = false;
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const variableAppend = () => {

    config.value.environment = [
        ...variables.value,
        {id: createId(), name: '', value: ''},
    ];
};

/*--------------------------------------------------------------------------------------------------------------------*/

const variableRemove = (variable) => {

    config.value.environment = variables.value.filter(item => item.id !== variable.id);

    delete state.visible[variable.id];
};

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div class="nyx-pipeline nyx-flex-content h-100 d-flex flex-column">
        <div class="nyx-flex-content flex-grow-1 overflow-auto">
            <div class="col-12 md:col-9 mx-auto d-flex flex-column gap-5">

                <!-- *********************************************************************************************** -->
                <!-- DEVICE                                                                                          -->
                <!-- *********************************************************************************************** -->

                <div class="card shadow-sm">
                    <div class="card-header d-block">Nyx Pipeline device</div>
                    <div class="card-body">
                        <div class="form-field">
                            <label for="nyx-pipeline-device">Device identifier</label>
                            <input id="nyx-pipeline-device" class="form-control form-control-sm" type="text" v-model.lazy.trim="config.device" />
                        </div>
                    </div>
                </div>

                <!-- *********************************************************************************************** -->
                <!-- GLOBAL VARIABLES                                                                                -->
                <!-- *********************************************************************************************** -->

                <div class="card shadow-sm">
                    <div class="card-header d-block">
                        <i class="bi bi-braces"></i> Global environment variables
                        [
                            <button class="btn-xs btn-solid theme-primary" type="button" @click="variableAppend()">
                                <i class="bi bi-plus-lg"></i>
                                Add
                            </button>
                        ]
                    </div>
                    <div class="card-body">
                        <div class="table-responsive">
                            <table class="table table-sm table-striped mb-0">
                                <thead>
                                    <tr>
                                        <th class="text-center" style="width: 80px;">Tools</th>
                                        <th class="text-center" style="width: 35%;">Name</th>
                                        <th class="text-center">Value</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    <tr v-for="variable in variables" :key="variable.id">
                                        <td class="text-center">
                                            <button class="btn-sm btn-link" type="button" data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Remove variable"
                                                @click="variableRemove(variable)">
                                                <i class="bi bi-trash2 fg-danger"></i>
                                            </button>
                                        </td>
                                        <td>
                                            <input class="form-control form-control-sm" type="text" v-model.trim="variable.name"
                                                autocomplete="off" aria-label="Variable name" />
                                        </td>
                                        <td>
                                            <div class="d-flex gap-2">
                                                <input class="form-control form-control-sm" v-model="variable.value"
                                                    :type="state.visible[variable.id] ? 'text' : 'password'" autocomplete="off"
                                                    aria-label="Variable value" />
                                                <button class="btn-sm btn-link" type="button"
                                                    data-bs-toggle="tooltip" data-bs-placement="bottom" :data-bs-title="state.visible[variable.id] ? 'Hide value' : 'Show value'"
                                                    @click="state.visible[variable.id] = !state.visible[variable.id]">
                                                    <i :class="state.visible[variable.id] ? 'bi bi-eye-slash' : 'bi bi-eye'"></i>
                                                </button>
                                            </div>
                                        </td>
                                    </tr>
                                </tbody>
                            </table>
                        </div>
                    </div>
                </div>

                <!-- *********************************************************************************************** -->

            </div>

        </div>

        <nyx-notice v-if="error && !state.dismissed" :error="error" @dismiss="state.dismissed = true" />
    </div>

</template>
