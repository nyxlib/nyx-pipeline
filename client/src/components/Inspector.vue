<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, useId} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import NyxEnvironment from './Environment.vue';
import NyxParameter from './Parameter.vue';

import {matchingInstallations} from '../utilities/graph.js';
import {fieldError} from '../utilities/diagnostics.js';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const props = defineProps({node: Object, graph: Object, edges: Array, installations: {type: Array, default: () => []},
                           diagnostics: {type: Array, default: () => []}});
const emit = defineEmits(['update-node', 'binding']);

const fieldId = useId();

const descriptor = computed(() => props.node.data.descriptor);
const matches = computed(() => matchingInstallations(props.node.data.node, props.installations));
const terminal = computed(() => props.node.data.node.installation_id === 'nyx.builtin.end.v1');

const inputs = computed(() => terminal.value ? {} : descriptor.value?.inputs || {});
const outputs = computed(() => terminal.value ? {} : descriptor.value?.outputs || {});

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const selectInstallation = (record) => {

    const model = {...props.node.data.node, installation_id: record.installation_id};

    delete model.pending_descriptor;

    emit('update-node', props.node.id, model);
};

/*--------------------------------------------------------------------------------------------------------------------*/

const updateLabel = (label) => {

    const model = props.node.data.node;

    emit('update-node', props.node.id, {...model, label});
};

/*--------------------------------------------------------------------------------------------------------------------*/

const updateParameter = (name, value) => {

    const model = props.node.data.node;
    const parameters = {...model.parameters, [name]: value};

    emit('update-node', props.node.id, {...model, parameters});
};

/*--------------------------------------------------------------------------------------------------------------------*/

const updateEnvironment = (environment) => {

    const model = props.node.data.node;

    emit('update-node', props.node.id, {...model, environment});
};

/*--------------------------------------------------------------------------------------------------------------------*/

const alias = (direction, slot) => {

    const matches = endpoint => endpoint.node === props.node.id && endpoint.slot === slot;

    return Object.entries(props.graph[direction]).find(([, value]) => direction === 'inputs' ? value.some(matches) : matches(value))?.[0] || '';
};

/*--------------------------------------------------------------------------------------------------------------------*/

const connected = (slot) => {

    return props.edges.some(edge => edge.target === props.node.id && edge.targetHandle === slot);
};

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div>
        <div class="card mb-2">
            <div class="card-header nyx-properties-header px-3 py-1">
                <span class="text-truncate">Properties</span>
            </div>
            <div class="card-body px-3 py-2">
                <div class="alert theme-info small px-3 py-2 mb-2 d-block text-start" role="note">
                    <div class="text-start">
                        <strong>{{ descriptor?.name || node.data.node.pf }}</strong> <span v-if="descriptor" class="text-muted">{{ descriptor.version }}</span>
                        <template v-if="descriptor?.description">
                            <br />
                            {{ descriptor.description }}
                        </template>
                    </div>
                </div>
                <div v-if="node.data.installed === false" class="alert theme-danger small px-3 py-1 mt-2 mb-2">
                    <template v-if="matches.length > 1">
                        Select the exact installation before publishing this workflow.
                        <button v-for="record in matches" :key="record.installation_id" type="button"
                            class="btn-sm btn-outline theme-secondary d-block mt-2 text-break"
                            data-bs-toggle="tooltip" data-bs-placement="bottom" :data-bs-title="record.installation_id" @click="selectInstallation(record)">
                            {{ record.repository_id }} · {{ record.commit.slice(0, 12) }}
                        </button>
                    </template>
                    <template v-else>Not installed. Install the matching PF before publishing this workflow.</template>
                </div>
                <div class="form-field mb-1 gap-1">
                    <label :for="`${fieldId}-label`">Label</label>
                    <input :id="`${fieldId}-label`" class="form-control form-control-sm"
                        :value="node.data.node.label"
                        :class="{'is-invalid': fieldError(diagnostics, 'label', 'label')}"
                        :aria-invalid="!!fieldError(diagnostics, 'label', 'label')"
                        @input="updateLabel($event.target.value)" />
                    <div v-if="fieldError(diagnostics, 'label', 'label')" class="invalid-feedback d-block">
                        {{ fieldError(diagnostics, 'label', 'label') }}
                    </div>
                </div>

                <!-- ******************************************************************************************************* -->
                <!-- PF CONTRACT                                                                                             -->
                <!-- ******************************************************************************************************* -->

                <template v-if="descriptor">
                    <nyx-parameter v-for="(parameter, name) in descriptor.parameters"
                        :key="`${node.id}_${name}`"
                        :name="name"
                        :parameter="parameter"
                        :model-value="node.data.node.parameters[name]"
                        :validation-error="fieldError(diagnostics, 'parameters', name)"
                        @update:model-value="updateParameter(name, $event)" />
                </template>
            </div>
        </div>

        <template v-if="descriptor">
            <nyx-environment title="Environment overrides"
                :model-value="node.data.node.environment || {}"
                :diagnostics="diagnostics"
                @update:model-value="updateEnvironment" />

            <div v-if="Object.keys(inputs).length" class="card mb-2">
                <div class="card-header nyx-properties-header px-3 py-1">
                    <span class="text-truncate">Public inputs</span>
                </div>
                <div class="card-body px-3 py-2">
                    <div v-for="(slot, name) in inputs" :key="name" class="form-field mb-1 gap-1">
                        <label :for="`${fieldId}-input-${name}`">{{ slot.label || name }} · {{ slot.type }}</label>
                        <input :id="`${fieldId}-input-${name}`" class="form-control form-control-sm"
                            :value="alias('inputs', name)"
                            :class="{'is-invalid': fieldError(diagnostics, 'inputs', name)}"
                            :aria-invalid="!!fieldError(diagnostics, 'inputs', name)"
                            :aria-describedby="fieldError(diagnostics, 'inputs', name) ? `${fieldId}-inputs-${name}-error` : undefined"
                            :disabled="connected(name)"
                            :placeholder="connected(name) ? 'Connected' : 'Public input name'"
                            @change="emit('binding', 'inputs', name, $event.target.value.trim(), $event.target)" />
                        <div v-if="fieldError(diagnostics, 'inputs', name)" :id="`${fieldId}-inputs-${name}-error`" class="invalid-feedback d-block">
                            {{ fieldError(diagnostics, 'inputs', name) }}
                        </div>
                    </div>
                </div>
            </div>

            <div v-if="Object.keys(outputs).length" class="card mb-2">
                <div class="card-header nyx-properties-header px-3 py-1">
                    <span class="text-truncate">Public outputs</span>
                </div>
                <div class="card-body px-3 py-2">
                    <div v-for="(slot, name) in outputs" :key="name" class="form-field mb-1 gap-1">
                        <label :for="`${fieldId}-output-${name}`">{{ slot.label || name }} · {{ slot.type }}</label>
                        <input :id="`${fieldId}-output-${name}`" class="form-control form-control-sm"
                            :value="alias('outputs', name)"
                            :class="{'is-invalid': fieldError(diagnostics, 'outputs', name)}"
                            :aria-invalid="!!fieldError(diagnostics, 'outputs', name)"
                            :aria-describedby="fieldError(diagnostics, 'outputs', name) ? `${fieldId}-outputs-${name}-error` : undefined"
                            placeholder="Public output name"
                            @change="emit('binding', 'outputs', name, $event.target.value.trim(), $event.target)" />
                        <div v-if="fieldError(diagnostics, 'outputs', name)" :id="`${fieldId}-outputs-${name}-error`" class="invalid-feedback d-block">
                            {{ fieldError(diagnostics, 'outputs', name) }}
                        </div>
                    </div>
                </div>
            </div>
        </template>
        <p v-else class="text-danger small">The exact PF installation is missing. Restore it or remove this node.</p>
    </div>

</template>
