<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const props = defineProps({entry: {type: Object, required: true}});

const button = ref(null);
let popover = null;
let active = false;

/*--------------------------------------------------------------------------------------------------------------------*/
/* FUNCTIONS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const createPopover = () => {

    const Popover = globalThis.__NYX_BOOTSTRAP__?.Popover;
    const description = props.entry.descriptor.description;

    if(active && !popover && button.value && Popover && description)
    {
        popover = new Popover(button.value, {
            content: description,
            placement: 'right',
            fallbackPlacements: ['left', 'bottom', 'top'],
            trigger: 'hover focus',
            delay: {show: 500, hide: 0},
            container: 'body',
            html: false,
        });
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const disposePopover = () => {

    popover?.dispose();
    popover = null;
};

/*--------------------------------------------------------------------------------------------------------------------*/

const activate = () => {

    active = true;

    createPopover();
};

/*--------------------------------------------------------------------------------------------------------------------*/

const deactivate = () => {

    active = false;

    disposePopover();
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* WATCHERS                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

watch(() => props.entry.descriptor.description, () => {

    disposePopover();
    createPopover();
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* INITIALIZATION                                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

onMounted(activate);
onActivated(activate);
onDeactivated(deactivate);
onBeforeUnmount(deactivate);

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <button ref="button"
        class="nyx-palette-item btn-sm btn-outline theme-secondary w-100 text-start mb-1"
        type="button"
        draggable="true"
        @dragstart="disposePopover"
        @dragend="createPopover">
        {{ entry.descriptor.name }}
        <span class="d-block small text-muted">
            {{ entry.descriptor.version }}
        </span>
    </button>

</template>
