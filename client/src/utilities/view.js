/*--------------------------------------------------------------------------------------------------------------------*/

import {ref, onMounted, onActivated, onDeactivated, onBeforeUnmount} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

/** Share action state and error handling across Pipeline panels. */
export function useActions()
{
    const busy = ref(false);
    const error = ref('');
    const message = ref('');
    let polling = false;
    let revision = 0;

    /*----------------------------------------------------------------------------------------------------------------*/

    function action(callback)
    {
        if(busy.value)
        {
            return;
        }

        revision++;
        busy.value = true;
        error.value = '';
        message.value = '';

        return Promise.resolve().then(callback).catch(exception => {
            error.value = exception.message;
        }).finally(() => {
            busy.value = false;
        });
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    /** Refresh read-only data without disabling controls or clearing notifications. */
    function background(callback)
    {
        if(busy.value || polling)
        {
            return;
        }

        polling = true;

        const id = revision;
        const current = () => id === revision;

        /*------------------------------------------------------------------------------------------------------------*/

        return Promise.resolve().then(() => callback(current)).catch(exception => {
            if(current())
            {
                error.value = exception.message;
            }
        }).finally(() => {
            polling = false;
        });
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    return {busy, error, message, action, background};
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Refresh active cached panels without accumulating timers. */
export function useRefresh(callback, delay = 2000)
{
    let timer = null;
    let active = false;
    let generation = 0;

    /*----------------------------------------------------------------------------------------------------------------*/

    function tick(id)
    {
        return Promise.resolve().then(callback).finally(() => {
            if(active && id === generation)
            {
                timer = setTimeout(() => tick(id), delay);
            }
        });
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    function stop()
    {
        active = false;
        generation++;
        clearTimeout(timer);
    }

    /*----------------------------------------------------------------------------------------------------------------*/

    onActivated(() => {
        stop();
        active = true;
        tick(generation);
    });

    onDeactivated(stop);
    onBeforeUnmount(stop);
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Display toolbar actions only while their owning panel is active. */
export function useToolbar()
{
    const active = ref(false);

    /*----------------------------------------------------------------------------------------------------------------*/

    const show = () => {
        active.value = true;
    };

    const hide = () => {
        active.value = false;
    };

    /*----------------------------------------------------------------------------------------------------------------*/

    onMounted(show);
    onActivated(show);
    onDeactivated(hide);
    onBeforeUnmount(hide);

    return active;
}

/*--------------------------------------------------------------------------------------------------------------------*/
