<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, useId} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

const props = defineProps({
    id: String,
    modelValue: {type: String, default: ''},
    workflows: {type: Array, required: true},
    disabled: Boolean,
    placeholder: {type: String, default: 'Open workflow…'},
});

const emit = defineEmits(['update:modelValue']);

const menuId = useId();

const selected = computed(() => props.workflows.find(item => item.id === props.modelValue));

/*--------------------------------------------------------------------------------------------------------------------*/

const select = (event) => {

    if(!props.disabled && props.workflows.some(item => item.id === event.value))
    {
        emit('update:modelValue', event.value);
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div class="input-group input-group-sm flex-nowrap">
        <button :id="id"
            class="form-control form-control-sm combobox-toggle"
            type="button"
            data-bs-toggle="combobox"
            data-bs-search="true"
            data-bs-strategy="fixed"
            :data-bs-placeholder="placeholder"
            :aria-label="placeholder"
            aria-haspopup="listbox"
            aria-expanded="false"
            :aria-controls="menuId"
            :disabled="disabled || !workflows.length"
            v-on="{'change.bs.combobox': select}">
            <span class="combobox-value text-truncate">{{ selected?.name || placeholder }}</span>
            <i class="bi bi-chevron-expand combobox-caret" aria-hidden="true"></i>
        </button>
        <div :id="menuId" class="menu" role="listbox" aria-label="Workflows">
            <div class="combobox-search">
                <input type="text" class="form-control form-control-sm combobox-search-input"
                    placeholder="Search…" autocomplete="off" aria-label="Search workflows" />
            </div>
            <button v-for="item in workflows"
                :key="item.id"
                class="menu-item"
                :class="{selected: item.id === modelValue}"
                type="button"
                role="option"
                :aria-selected="item.id === modelValue"
                :data-bs-value="item.id">{{ item.name }}</button>
            <div class="combobox-no-results d-none">No matching workflows.</div>
        </div>
        <slot></slot>
    </div>

</template>
