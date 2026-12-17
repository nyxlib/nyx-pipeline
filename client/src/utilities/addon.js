/*--------------------------------------------------------------------------------------------------------------------*/

import {createVNode, inject, render} from 'vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import AddPF from '../components/AddPF.vue';

import {clone} from './graph.js';

/*--------------------------------------------------------------------------------------------------------------------*/

let opened = false;

/*--------------------------------------------------------------------------------------------------------------------*/

/** Open the workflow chooser from any Nyx Lab addon. */
export function addPF(addon, value)
{
    return Promise.resolve().then(() => {
        const request = clone(typeof value === 'string' ? JSON.parse(value) : value);
        const body = request?.descriptor ? request : {descriptor: request};

        if(!body.descriptor || typeof body.descriptor !== 'object' || Array.isArray(body.descriptor) ||
           typeof body.descriptor.id !== 'string' || typeof body.descriptor.name !== 'string' ||
           typeof body.descriptor.version !== 'string')
        {
            throw new TypeError('Expected a PF descriptor JSON object.');
        }

        if(opened)
        {
            throw new Error('The Add PF dialog is already open.');
        }

        /*------------------------------------------------------------------------------------------------------------*/
        /* CREATE AN INDEPENDENT MODAL USING THE HOST MQTT CONNECTION                                                 */
        /*------------------------------------------------------------------------------------------------------------*/

        const config = addon.configStore().globals.nyxPipeline;
        const mqtt = addon.app.runWithContext(() => inject('mqtt', null));
        const container = document.createElement('div');

        document.body.appendChild(container);
        opened = true;

        return new Promise((resolve, reject) => {
            const finish = (result, error = null) => {
                queueMicrotask(() => {
                    try
                    {
                        render(null, container);
                    }
                    finally
                    {
                        container.remove();
                        opened = false;

                        if(error)
                        {
                            reject(error);
                        }
                        else
                        {
                            resolve(result);
                        }
                    }
                });
            };

            try
            {
                render(createVNode(AddPF, {
                    body,
                    mqtt,
                    device: config?.device || 'PIPELINE_SERVER',
                    onClose: finish,
                }), container);
            }
            catch(error)
            {
                finish(null, error);
            }
        });
    });
}

/*--------------------------------------------------------------------------------------------------------------------*/
