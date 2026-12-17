<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const props = defineProps({
    error: {type: String, default: ''},
    message: {type: String, default: ''},
});

const emit = defineEmits(['dismiss']);

/*--------------------------------------------------------------------------------------------------------------------*/
/* COMPUTED                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

const text = computed(() => props.error || props.message);
const failed = computed(() => Boolean(props.error));

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div v-if="text"
        class="nyx-notice alert d-flex align-items-start gap-2 flex-shrink-0 m-2 px-3 py-2 small overflow-auto"
        :class="failed ? 'theme-danger' : 'theme-info'"
        :role="failed ? 'alert' : 'status'">
        <i class="bi flex-shrink-0"
            :class="failed ? 'bi-exclamation-circle' : 'bi-info-circle'"
            aria-hidden="true"></i>

        <div class="nyx-flex-content nyx-pre-wrap flex-grow-1 text-break">
            {{ text }}
        </div>

        <button class="btn-xs btn-link flex-shrink-0" type="button" aria-label="Dismiss message" @click="emit('dismiss')">
            <i class="bi bi-x-lg" aria-hidden="true"></i>
        </button>
    </div>

</template>
