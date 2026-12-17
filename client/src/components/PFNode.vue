<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {Handle} from '@xyflow/vue';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

defineOptions({inheritAttrs: false});

const props = defineProps({
    data: {type: Object, required: true},
    selected: {type: Boolean, default: false},
});

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div class="nyx-pf-node card shadow-sm"
        :class="{'border-danger': data.installed === false || !data.descriptor, 'nyx-pf-selected': selected}">
        <div class="card-header px-2 py-1 small">
            <strong>{{ data.node.label || data.descriptor?.name || data.node.pf }}</strong>
        </div>
        <div class="card-body px-2 py-0">
            <div v-for="(slot, name) in data.descriptor?.inputs || {}"
                :key="`in_${name}`"
                class="nyx-pf-slot position-relative text-start px-1 py-0 small"
                :title="`${slot.type} · ${slot.product || ''} · ${(slot.extensions || []).join(', ')}`">
                <handle :id="name" type="target" position="left" />
                {{ slot.label || name }}<span v-if="slot.required" class="text-danger"> *</span>
            </div>
            <div v-for="(slot, name) in data.node.installation_id === 'nyx.builtin.end.v1' ? {} : data.descriptor?.outputs || {}"
                :key="`out_${name}`"
                class="nyx-pf-slot position-relative text-end px-1 py-0 small"
                :title="`${slot.type} · ${slot.product || ''} · ${(slot.extensions || []).join(', ')}`">
                {{ slot.label || name }}
                <handle :id="name" type="source" position="right" />
            </div>
        </div>
    </div>

</template>
