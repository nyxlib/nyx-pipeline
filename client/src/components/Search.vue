<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const props = defineProps({
    modelValue: {type: String, default: ''},
    label: {type: String, required: true},
    placeholder: {type: String, required: true},
});

const emit = defineEmits(['update:modelValue']);

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <label class="form-control form-control-sm form-adorn">
        <span class="form-adorn-icon" aria-hidden="true">
            <i class="bi bi-search"></i>
        </span>
        <input class="form-ghost"
            type="search"
            :aria-label="props.label"
            :placeholder="props.placeholder"
            :value="props.modelValue"
            @input="emit('update:modelValue', $event.target.value)" />
    </label>

</template>
