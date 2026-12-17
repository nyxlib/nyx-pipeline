<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, ref, useId, watch} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const props = defineProps({parameter: Object, modelValue: {}, name: String, validationError: {type: String, default: ''}});
const emit = defineEmits(['update:modelValue']);
const fieldId = useId();
const text = ref('');
const error = ref('');
const feedback = computed(() => error.value || props.validationError);

const selected = computed(() => {

    const value = props.modelValue === undefined ? props.parameter.default : props.modelValue;

    if(props.parameter.type === 'bool')
    {
        return typeof value === 'boolean' ? value : null;
    }

    return value;
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* WATCHERS                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

watch(() => props.modelValue, value => {
    text.value = JSON.stringify(value ?? null);
    error.value = '';
}, {immediate: true});

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const updateNumber = (event) => {

    if(event.target.checkValidity())
    {
        error.value = '';
        emit('update:modelValue', event.target.value === '' ? null : event.target.valueAsNumber);
    }
    else
    {
        error.value = event.target.validationMessage;
        event.target.value = props.modelValue ?? '';
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const updateArray = () => {

    try
    {
        const value = JSON.parse(text.value);

        if(value !== null && !Array.isArray(value))
        {
            throw new Error('Expected a JSON array.');
        }

        emit('update:modelValue', value);
        error.value = '';
    }
    catch(exception)
    {
        error.value = exception.message;
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div class="form-field mb-1 gap-1" :title="parameter.description">
        <label :for="fieldId">{{ parameter.label || name }}<span v-if="parameter.unit"> [{{ parameter.unit }}]</span></label>
        <select v-if="parameter.type === 'bool'"
            :id="fieldId"
            class="form-control form-control-sm"
            :class="{'is-invalid': feedback}"
            :aria-invalid="!!feedback"
            :aria-describedby="feedback ? `${fieldId}-error` : undefined"
            :value="String(selected)"
            @change="emit('update:modelValue', $event.target.value === 'true')">
            <option value="true">True</option>
            <option value="false">False</option>
        </select>
        <select v-else-if="parameter.type === 'enum'"
            :id="fieldId"
            class="form-control form-control-sm"
            :class="{'is-invalid': feedback}"
            :aria-invalid="!!feedback"
            :aria-describedby="feedback ? `${fieldId}-error` : undefined"
            :value="JSON.stringify(selected)"
            @change="emit('update:modelValue', JSON.parse($event.target.value))">
            <option v-for="(choice, index) in parameter.choices"
                :key="index"
                :value="JSON.stringify(choice)">{{ choice }}</option>
        </select>
        <input v-else-if="['int', 'float'].includes(parameter.type)"
            :id="fieldId"
            type="number"
            class="form-control form-control-sm"
            :class="{'is-invalid': feedback}"
            :aria-invalid="!!feedback"
            :aria-describedby="feedback ? `${fieldId}-error` : undefined"
            :value="modelValue"
            :placeholder="parameter.required === false ? 'Optional' : undefined"
            :min="parameter.min"
            :max="parameter.max"
            :step="parameter.step || (parameter.type === 'int' ? 1 : 'any')"
            @change="updateNumber" />
        <template v-else-if="parameter.type === 'array'">
            <input :id="fieldId" class="form-control form-control-sm font-monospace"
                type="text"
                :class="{'is-invalid': feedback}"
                :aria-invalid="!!feedback"
                :aria-describedby="feedback ? `${fieldId}-error` : undefined"
                v-model="text"
                @change="updateArray"
                placeholder="[1, 2, 3]" />
        </template>
        <input v-else
            :id="fieldId"
            type="text"
            class="form-control form-control-sm"
            :class="{'is-invalid': feedback}"
            :aria-invalid="!!feedback"
            :aria-describedby="feedback ? `${fieldId}-error` : undefined"
            :value="modelValue"
            @input="emit('update:modelValue', $event.target.value)" />
        <div v-if="feedback" :id="`${fieldId}-error`" class="invalid-feedback d-block">
            {{ feedback }}<template v-if="error"> (previous value retained)</template>
        </div>
    </div>

</template>
