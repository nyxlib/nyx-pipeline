<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {nextTick, reactive, ref, useId} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import {environmentBindings} from '../utilities/environment.js';
import {fieldError} from '../utilities/diagnostics.js';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const props = defineProps({
    modelValue: {type: Object, default: () => ({})},
    title: {type: String, default: 'Environment variables'},
    diagnostics: {type: Array, default: () => []},
});
const emit = defineEmits(['update:modelValue']);

const state = reactive({
    adding: false,
    name: '',
    error: '',

    visible: Object.create(null),
});

const fieldId = useId();
const nameInput = ref(null);

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const begin = () => {

    state.adding = true;

    return nextTick().then(() => {
        nameInput.value?.focus();
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const cancel = () => {

    state.adding = false;
    state.name = '';
    state.error = '';
};

/*--------------------------------------------------------------------------------------------------------------------*/

const add = () => {

    const key = state.name.trim();

    try
    {
        environmentBindings([{name: key, value: ''}]);
    }
    catch(exception)
    {
        state.error = exception.message;

        return;
    }

    if(Object.hasOwn(props.modelValue, key))
    {
        state.error = 'Invalid or duplicate variable name.';

        return;
    }

    update(key, {value: ''});

    cancel();
};

/*--------------------------------------------------------------------------------------------------------------------*/

const update = (key, binding) => {

    emit('update:modelValue', {...props.modelValue, [key]: binding});
};

/*--------------------------------------------------------------------------------------------------------------------*/

const remove = (key) => {

    const environment = {...props.modelValue};

    delete environment[key];
    delete state.visible[key];

    emit('update:modelValue', environment);
};

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div class="card mb-2">
        <div class="card-header nyx-properties-header px-3 py-1">
            <span class="text-truncate">{{ title }}</span>
            <button class="btn-xs btn-link flex-shrink-0 text-nowrap"
                type="button"
                data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Add variable" aria-label="Add variable"
                :disabled="state.adding"
                @click="begin">
                <i class="bi bi-plus-lg fg-primary"></i>
            </button>
        </div>

        <div class="card-body px-3 py-2">
            <!-- ******************************************************************************************************* -->
            <!-- EXISTING VARIABLES                                                                                      -->
            <!-- ******************************************************************************************************* -->

            <div v-for="(binding, key) in modelValue" :key="key" class="input-group input-group-sm mt-1">
                <label class="input-group-text text-break nyx-environment-name" :for="`${fieldId}-${key}`" :title="key">{{ key }}</label>
                <input :id="`${fieldId}-${key}`" class="form-control"
                    :class="{'is-invalid': fieldError(diagnostics, 'environment', key)}"
                    :aria-invalid="!!fieldError(diagnostics, 'environment', key)"
                    :aria-describedby="fieldError(diagnostics, 'environment', key) ? `${fieldId}-${key}-error` : undefined"
                    :type="state.visible[key] ? 'text' : 'password'"
                    :value="binding.value ?? ''"
                    :placeholder="binding.secret ? 'Replace old secret reference' : 'Value'"
                    :aria-label="`${key} value`"
                    autocomplete="off"
                    @input="update(key, {value: $event.target.value})" />
                <button class="btn-sm btn-outline theme-secondary"
                    type="button"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" :data-bs-title="state.visible[key] ? 'Hide value' : 'Show value'"
                    @click="state.visible[key] = !state.visible[key]">
                    <i :class="state.visible[key] ? 'bi bi-eye-slash' : 'bi bi-eye'"></i>
                </button>
                <button class="btn-sm btn-outline theme-danger"
                    type="button"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Remove variable"
                    @click="remove(key)">
                    <i class="bi bi-trash2"></i>
                </button>
                <div v-if="fieldError(diagnostics, 'environment', key)" :id="`${fieldId}-${key}-error`" class="invalid-feedback d-block">
                    {{ fieldError(diagnostics, 'environment', key) }}
                </div>
            </div>

            <!-- ******************************************************************************************************* -->
            <!-- NEW VARIABLE                                                                                            -->
            <!-- ******************************************************************************************************* -->

            <template v-if="state.adding">
                <div class="input-group input-group-sm mt-1">
                    <input ref="nameInput"
                        class="form-control"
                        v-model="state.name"
                        placeholder="Variable name"
                        aria-label="Variable name"
                        autocomplete="off"
                        @keyup.enter="add"
                        @keyup.esc="cancel" />
                    <button class="btn-sm btn-outline theme-primary" type="button" data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Add variable" @click="add">
                        <i class="bi bi-check-lg"></i>
                    </button>
                    <button class="btn-sm btn-outline theme-secondary" type="button" data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Cancel" @click="cancel">
                        <i class="bi bi-x-lg"></i>
                    </button>
                </div>
                <small v-if="state.error" class="text-danger">{{ state.error }}</small>
            </template>
            <small v-if="!Object.keys(modelValue).length && !state.adding" class="text-muted">No variables.</small>
        </div>
    </div>

</template>
