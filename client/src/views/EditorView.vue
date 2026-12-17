<script setup>
/*--------------------------------------------------------------------------------------------------------------------*/

import {computed, inject, markRaw, reactive, ref, watch, nextTick, onDeactivated, onBeforeUnmount, useId} from 'vue';

import {VueFlow, Controls, setupVueFlow, addEdge} from '@xyflow/vue';

/*--------------------------------------------------------------------------------------------------------------------*/

import NyxSearch from '../components/Search.vue';
import PFNode from '../components/PFNode.vue';
import NyxPaletteItem from '../components/PaletteItem.vue';
import NyxInspector from '../components/Inspector.vue';
import NyxEnvironment from '../components/Environment.vue';
import NyxLaunch from '../components/Launch.vue';
import NyxNotice from '../components/Notice.vue';
import WorkflowSelect from '../components/WorkflowSelect.vue';

import {clone, createGraph, createNode, describeNode, resolveNode, equalJSON, toFlow, toGraph, checkConnection, setBinding} from '../utilities/graph.js';
import {useActions, useRefresh, useToolbar} from '../utilities/view.js';
import {fieldError, retainDiagnostics} from '../utilities/diagnostics.js';
import {downloadFile} from '../utilities/transfer.js';

/*--------------------------------------------------------------------------------------------------------------------*/
/* VARIABLES                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const dialog = inject('dialog');
const addon = inject('addon');

const configStore = addon.configStore();

const props = defineProps({rpc: Object});
const emit = defineEmits(['show-run']);

const flow = setupVueFlow();
const nodeTypes = markRaw({pf: PFNode});

const nodes = flow.getNodes;
const edges = flow.getEdges;

const state = reactive({
    workflow: {
        graph: createGraph(),
        pipelines: [],
        versions: [],
        record: null,
        opened: '',
        archived: '',
        deleting: false,
        version: null,
        saved: '',
    },

    palette: {
        records: [],
        filter: '',
    },

    inspector: {
        selected: '',
        details: null,
        showDetails: false,
    },

    actions: {
        launch: null,
    },
});

const {busy, error, message, action, background} = useActions();

const toolbar = useToolbar();

const fileInput = ref(null);
const canvas = ref(null);
const archivedModal = ref(null);
const archivedId = useId();
const workflowSelection = ref(0);

let counter = 0;
let dragged = null;
let framing = 0;

/*--------------------------------------------------------------------------------------------------------------------*/
/* COMPUTED                                                                                                           */
/*--------------------------------------------------------------------------------------------------------------------*/

const activeWorkflows = computed(() => state.workflow.pipelines.filter(item => !item.archived));
const archivedWorkflows = computed(() => state.workflow.pipelines.filter(item => item.archived));

/*--------------------------------------------------------------------------------------------------------------------*/

const selectedVersion = computed(() => state.workflow.versions.find(item =>
    item.pipeline_id === state.workflow.record?.id && item.version === state.workflow.version));

/*--------------------------------------------------------------------------------------------------------------------*/

const theme = computed(() => configStore.globals.windowTheme === 'dark' ? 'dark' : 'light');

const node = computed(() => nodes.value.find(item => item.id === state.inspector.selected));
const current = computed(() => toGraph(state.workflow.graph, nodes.value, edges.value));
const nodeDiagnostics = computed(() => (state.inspector.details || []).filter(item => item.node === node.value?.id));
const workflowDiagnostics = computed(() => (state.inspector.details || []).filter(item => !item.node));
const dirty = computed(() => JSON.stringify(current.value) !== state.workflow.saved ||
    (state.workflow.record?.draft.nodes || []).some(model => model.pending_descriptor &&
        current.value.nodes.some(item => item.id === model.id && !item.pending_descriptor)));

const categories = computed(() => {

    const result = new Map();
    const query = state.palette.filter.toLowerCase();

    for(const entry of state.palette.records)
    {
        if(entry.installed === false)
        {
            continue;
        }

        const descriptor = entry.descriptor;

        const text = [
            descriptor.name,
            descriptor.id,
            descriptor.category,
            descriptor.description,
            ...(descriptor.keywords || []),
        ].join(' ').toLowerCase();

        if(text.includes(query))
        {
            const category = descriptor.category;

            if(!result.has(category))
            {
                result.set(category, []);
            }

            result.get(category).push(entry);
        }
    }

    for(const entries of result.values())
    {
        entries.sort((a, b) => a.descriptor.name.localeCompare(b.descriptor.name, undefined, {sensitivity: 'base'}));
    }

    return [...result.entries()].sort(([a], [b]) => a.localeCompare(b, undefined, {sensitivity: 'base'}));
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* VALIDATION DIAGNOSTICS                                                                                             */
/*--------------------------------------------------------------------------------------------------------------------*/

watch(current, (value, previous) => {

    if(state.inspector.details !== null)
    {
        state.inspector.details = retainDiagnostics(state.inspector.details, previous, value);
    }
});

/*--------------------------------------------------------------------------------------------------------------------*/
/* EDITOR LIFECYCLE                                                                                                   */
/*--------------------------------------------------------------------------------------------------------------------*/

const refresh = (current = () => true) => {

    const limit = 100;

    const fetchPFs = (offset = 0, records = []) => {

        return props.rpc.call('pfs.list_pfs', {offset, limit, include_uninstalled: true}).then(page => {

            records.push(...page);

            return page.length === limit ? fetchPFs(offset + limit, records) : records;
        });
    };

    const fetchWorkflows = (offset = 0, records = []) => {

        return props.rpc.call('pipelines.list_pipelines', {offset, limit, summary: true}).then(page => {

            records.push(...page);

            return page.length === limit ? fetchWorkflows(offset + limit, records) : records;
        });
    };

    const id = state.workflow.record?.id;

    return Promise.all([
        fetchPFs(),
        fetchWorkflows(),
    ]).then(([available, workflows]) => {

        const selected = workflows.find(item => item.id === id && !item.archived);

        const request = selected ? props.rpc.call('pipelines.get_pipeline', {pipeline_id: id}) : Promise.resolve(null);

        return request.then(latest => [available, workflows, latest]);

    }).then(([available, workflows, latest]) => {
        if(!current() || id !== state.workflow.record?.id)
        {
            return;
        }

        /*------------------------------------------------------------------------------------------------------------*/
        /* UPDATE THE REGISTRY ONLY WHEN ITS CONTENT CHANGES                                                          */
        /*------------------------------------------------------------------------------------------------------------*/

        if(JSON.stringify(workflows) !== JSON.stringify(state.workflow.pipelines))
        {
            state.workflow.pipelines = workflows;

            if(state.workflow.archived && !archivedWorkflows.value.some(item => item.id === state.workflow.archived))
            {
                state.workflow.archived = '';
                state.workflow.deleting = false;
            }
        }

        if(JSON.stringify(available) !== JSON.stringify(state.palette.records))
        {
            state.palette.records = available;

            const descriptors = new Map(available.map(entry => [entry.installation_id, entry]));

            flow.setNodes(nodes.value.map(item => {
                const model = resolveNode(item.data.node, available);
                const entry = descriptors.get(model.installation_id);
                const descriptor = describeNode(entry, model);
                const installed = !model.pending_descriptor && !!entry && entry.installed !== false;

                if(equalJSON(descriptor, item.data.descriptor) && model === item.data.node &&
                   installed === item.data.installed)
                {
                    return item;
                }

                return {...item, data: {...item.data, node: model, descriptor, installed}};
            }));
        }

        /*------------------------------------------------------------------------------------------------------------*/
        /* SYNCHRONIZE EXTERNALLY UPDATED DRAFTS                                                                      */
        /*------------------------------------------------------------------------------------------------------------*/

        const previous = state.workflow.record;

        if(previous && (!latest || latest.archived))
        {
            if(!dirty.value)
            {
                load(createGraph());
                setVersions([]);
            }
            else
            {
                error.value = 'This workflow is no longer active. Unsaved changes are preserved; export them before opening another workflow.';
            }

            return;
        }

        if(latest && latest.draft_revision !== previous.draft_revision)
        {
            if(!dirty.value)
            {
                load({...latest.draft, name: latest.name, description: latest.description}, latest);
            }
            else
            {
                const oldGraph = {...createGraph(), ...clone(previous.draft)};
                const newGraph = {...createGraph(), ...clone(latest.draft)};
                const added = newGraph.nodes.slice(oldGraph.nodes.length);
                const prefix = {...newGraph, nodes: newGraph.nodes.slice(0, oldGraph.nodes.length)};

                if(added.length && equalJSON(oldGraph, prefix) && previous.name === latest.name &&
                   previous.description === latest.description && added.every(model => !nodes.value.some(item => item.id === model.id)))
                {
                    const result = toFlow({...newGraph, nodes: added, connections: []}, available);

                    flow.setNodes([...nodes.value, ...result.nodes]);
                    state.workflow.record = latest;
                    const baseline = {...newGraph, name: latest.name, description: latest.description};
                    const saved = toFlow(baseline, available);

                    state.workflow.saved = JSON.stringify(toGraph(baseline, saved.nodes, saved.edges));
                }
                else
                {
                    error.value = 'This workflow was updated externally. Unsaved changes are preserved; reopen the workflow before saving.';
                }
            }
        }

        if(current() && state.workflow.record?.id === id && latest && !latest.archived)
        {
            return props.rpc.call('pipelines.list_versions', {pipeline_id: id}).then(versions => {
                if(current() && state.workflow.record?.id === id && !equalJSON([...versions].sort((a, b) => b.version - a.version), state.workflow.versions))
                {
                    setVersions(versions);
                }
            });
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const setVersions = (versions, preferred = state.workflow.version) => {

    state.workflow.versions = [...versions].sort((a, b) => b.version - a.version);

    state.workflow.version = state.workflow.versions.some(item => item.version === preferred) ?
        preferred : (state.workflow.versions[0]?.version ?? null);
};

/*--------------------------------------------------------------------------------------------------------------------*/

const fitWorkflow = () => {

    const id = framing;

    nextTick(() => {

        requestAnimationFrame(() => {

            requestAnimationFrame(() => {

                if(id === framing && canvas.value?.clientWidth && canvas.value?.clientHeight && nodes.value.length)
                {
                    flow.fitView({padding: 0.1, maxZoom: 1.5});
                }
            });
        });
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const load = (value, pipeline = null, fit = false) => {

    framing++;

    if(pipeline?.id !== state.workflow.record?.id)
    {
        setVersions([]);
    }

    state.workflow.graph = {...createGraph(), ...clone(value)};
    state.workflow.record = pipeline;
    state.workflow.opened = pipeline?.id || '';
    state.inspector.selected = '';
    state.inspector.details = null;
    state.inspector.showDetails = false;
    state.actions.launch = null;

    const result = toFlow(state.workflow.graph, state.palette.records);
    flow.setEdges([]);
    flow.setNodes(result.nodes);
    flow.setEdges(result.edges);
    state.workflow.saved = JSON.stringify(toGraph(state.workflow.graph, nodes.value, edges.value));

    if(fit)
    {
        fitWorkflow();
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const canDiscard = () => {

    return dirty.value ? Promise.resolve(dialog.confirm('Discard unsaved workflow changes?', 'Unsaved changes', {icon: 'warning'})) : Promise.resolve(true);
};

/*--------------------------------------------------------------------------------------------------------------------*/

const newPipeline = () => {

    return canDiscard().then(confirmed => {
        if(confirmed)
        {
            load(createGraph());
            setVersions([]);
        }
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const selectWorkflow = (id) => {

    return Promise.resolve(action(() => openPipeline(id))).finally(() => {
        workflowSelection.value++;
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const showArchived = () => {

    state.workflow.archived = '';
    state.workflow.deleting = false;
    archivedModal.value.showModal();

    return action(refresh);
};

/*--------------------------------------------------------------------------------------------------------------------*/

const openPipeline = (id) => {

    return (id ? canDiscard() : Promise.resolve(false)).then(confirmed => {
        if(!confirmed)
        {
            state.workflow.opened = state.workflow.record?.id || '';
            return;
        }

        return props.rpc.call('pipelines.get_pipeline', {pipeline_id: id}).then(pipeline => {
            if(pipeline.archived)
            {
                throw new Error('This workflow is archived. Restore it before opening it.');
            }

            return props.rpc.call('pipelines.list_versions', {pipeline_id: id}).then(published => {
                load({...pipeline.draft, name: pipeline.name, description: pipeline.description}, pipeline, true);
                setVersions(published);
            });
        });
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const saveDraft = () => {

    const draft = clone(current.value);
    const body = {name: draft.name, description: draft.description, draft};

    /*----------------------------------------------------------------------------------------------------------------*/
    /* OPTIMISTIC CONCURRENCY                                                                                         */
    /*----------------------------------------------------------------------------------------------------------------*/

    const request = state.workflow.record ? props.rpc.call('pipelines.update_pipeline', {
        pipeline_id: state.workflow.record.id,
        body: {...body, draft_revision: state.workflow.record.draft_revision},
    }) : props.rpc.call('pipelines.create_pipeline', {body});

    return request.then(record => {
        state.workflow.record = record;
        state.workflow.saved = JSON.stringify(draft);
        state.workflow.opened = record.id;

        return refresh();
    }).then(() => {
        message.value = 'Draft saved.';
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const validate = () => {

    const draft = clone(current.value);
    const workflow = state.workflow.record?.id;

    return props.rpc.call('pipelines.validate_pipeline', {body: draft}).then(result => {

        if(workflow !== state.workflow.record?.id || !equalJSON(draft, current.value))
        {
            return false;
        }

        state.inspector.details = result.diagnostics;
        state.inspector.showDetails = true;
        message.value = result.valid ? 'Workflow is valid.' : 'Workflow is invalid.';

        const first = result.diagnostics.find(item => item.severity === 'error' && item.node);

        if(first)
        {
            selectDiagnostic(first);
        }

        return result.valid;
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const selectDiagnostic = (diagnostic) => {

    const id = diagnostic.node;

    if(id && nodes.value.some(item => item.id === id))
    {
        flow.setNodes(nodes.value.map(item => ({...item, selected: item.id === id})));
        flow.setEdges(edges.value.map(item => ({...item, selected: false})));
        state.inspector.selected = id;
    }
    else
    {
        state.inspector.selected = '';
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const publish = () => {

    return Promise.resolve(!state.workflow.record || dirty.value ? saveDraft() : null).then(() => {

        return props.rpc.call('pipelines.list_versions', {pipeline_id: state.workflow.record.id});

    }).then(previous => {

        return props.rpc.call('pipelines.create_version', {
            pipeline_id: state.workflow.record.id,
            body: {draft_revision: state.workflow.record.draft_revision},
        }).then(version => {

            const unchanged = previous.some(item => item.version === version.version);

            if(unchanged)
            {
                setVersions(previous);
                message.value = '';

                return;
            }

            setVersions([...previous, version], version.version);

            return props.rpc.call('pipelines.list_versions', {pipeline_id: state.workflow.record.id}).then(versions => {

                setVersions(versions, version.version);
                message.value = `Published version ${version.version}.`;
            });
        });
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const refreshVersions = () => {

    const id = state.workflow.record?.id;

    if(id)
    {
        return props.rpc.call('pipelines.list_versions', {pipeline_id: id}).then(versions => {
            if(state.workflow.record?.id === id && !equalJSON([...versions].sort((a, b) => b.version - a.version), state.workflow.versions))
            {
                setVersions(versions);
            }
        });
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const deleteVersion = (item) => {

    const id = state.workflow.record?.id;

    if(id && item.run_count === 0)
    {
        return Promise.resolve(dialog.confirm(`Delete version ${item.version}? This cannot be undone.`,
                                              'Delete version', {icon: 'warning'})).then(confirmed => {
            if(confirmed && state.workflow.record?.id === id)
            {
                return props.rpc.call('pipelines.delete_version', {pipeline_id: id, version: item.version}).then(() => {
                    return refreshVersions();
                });
            }
        });
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const archive = () => {

    if(state.workflow.record)
    {
        return Promise.resolve(dialog.confirm('Archive this workflow? Unsaved changes will be discarded. Published versions will be retained.',
                                              'Archive workflow', {icon: 'warning'})).then(confirmed => {
            if(confirmed)
            {
                return props.rpc.call('pipelines.archive_pipeline', {pipeline_id: state.workflow.record.id}).then(() => {
                    load(createGraph());
                    setVersions([]);

                    return refresh();
                });
            }
        });
    }

    return Promise.resolve();
};

/*--------------------------------------------------------------------------------------------------------------------*/

const closeArchived = () => {

    if(!busy.value)
    {
        archivedModal.value.close();
        state.workflow.deleting = false;
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const manageArchived = (remove) => {

    const id = state.workflow.archived;

    if(id && archivedWorkflows.value.some(item => item.id === id))
    {
        const operation = remove ? 'pipelines.purge_pipeline' : 'pipelines.restore_pipeline';

        return props.rpc.call(operation, {pipeline_id: id}).then(() => {
            state.workflow.archived = '';
            state.workflow.deleting = false;

            return refresh();
        }).then(() => {
            message.value = remove ? 'Workflow deleted.' : 'Workflow restored.';
        });
    }

    return Promise.reject(new Error('Select an archived workflow.'));
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* GRAPH EDITING                                                                                                      */
/*--------------------------------------------------------------------------------------------------------------------*/

const addNode = (entry, point = null) => {

    try
    {
        /*------------------------------------------------------------------------------------------------------------*/
        /* DETERMINE THE NODE POSITION                                                                                */
        /*------------------------------------------------------------------------------------------------------------*/

        if(!point)
        {
            const rect = canvas.value.getBoundingClientRect();

            const offset = (nodes.value.length % 6) * 24;

            point = {x: rect.left + rect.width / 3 + offset, y: rect.top + rect.height / 3 + offset};
        }

        const position = flow.screenToFlowPosition(point);

        if(!Number.isFinite(position.x) || !Number.isFinite(position.y))
        {
            throw new Error('Invalid graph position.');
        }

        /*------------------------------------------------------------------------------------------------------------*/
        /* INSERT THE PF INTO THE FLOW STORE                                                                          */
        /*------------------------------------------------------------------------------------------------------------*/

        let id;

        do
        {
            id = `node_${++counter}`;
        }
        while(nodes.value.some(item => item.id === id));

        const model = createNode(entry, id, position);

        flow.addNodes([{
            id,
            type: 'pf',
            position,
            data: {node: model, descriptor: describeNode(entry, model), installed: true},
        }]);

        state.inspector.selected = id;
        error.value = '';

        /*------------------------------------------------------------------------------------------------------------*/
    }
    catch(exception)
    {
        error.value = exception.message || String(exception);
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const dragStart = (event, entry) => {

    dragged = entry.installation_id;

    if(event.dataTransfer)
    {
        event.dataTransfer.effectAllowed = 'copy';
        event.dataTransfer.setData('application/nyx-pf', dragged);
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const dragEnd = () => {

    dragged = null;
};

/*--------------------------------------------------------------------------------------------------------------------*/

const dragOver = (event) => {

    if(event.dataTransfer && dragged !== null)
    {
        event.dataTransfer.dropEffect = 'copy';
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const drop = (event) => {

    const id = event.dataTransfer?.getData('application/nyx-pf') || dragged;

    dragEnd();

    if(id)
    {
        const entry = state.palette.records.find(item => item.installation_id === id);

        if(entry && entry.installed !== false)
        {
            addNode(entry, {x: event.clientX, y: event.clientY});
        }
        else
        {
            error.value = 'Processing function is no longer available.';
        }
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const connect = (connection) => {

    error.value = checkConnection(connection, nodes.value, edges.value, current.value.inputs);

    if(!error.value)
    {
        flow.setEdges(addEdge(connection, edges.value));
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const updateNode = (id, model) => {

    const item = nodes.value.find(item => item.id === id);
    const entry = state.palette.records.find(entry => entry.installation_id === model.installation_id);
    const descriptor = describeNode(entry, model);

    /*----------------------------------------------------------------------------------------------------------------*/
    /* PROTECT EXISTING CONNECTIONS AND PUBLIC BINDINGS                                                              */
    /*----------------------------------------------------------------------------------------------------------------*/

    if(descriptor)
    {
        const missing = (direction, slot) => !Object.hasOwn(descriptor[direction], slot);
        const connected = edges.value.some(edge =>
            (edge.source === id && missing('outputs', edge.sourceHandle)) ||
            (edge.target === id && missing('inputs', edge.targetHandle)));
        const exposed = Object.values(current.value.inputs).flat().some(endpoint =>
            endpoint.node === id && missing('inputs', endpoint.slot)) ||
            Object.values(current.value.outputs).some(endpoint => endpoint.node === id && missing('outputs', endpoint.slot));

        if(connected || exposed)
        {
            error.value = 'Remove the connections or public bindings of the affected slots first.';
            return;
        }
    }

    /*----------------------------------------------------------------------------------------------------------------*/
    /* UPDATE THE NODE AND ITS HANDLES                                                                               */
    /*----------------------------------------------------------------------------------------------------------------*/

    flow.setNodes(nodes.value.map(value => value.id === id ? {...value, data: {...item.data, node: model, descriptor, installed: !model.pending_descriptor && !!entry && entry.installed !== false}} : value));

    nextTick(() => flow.updateNodeInternals?.([id]));
};

/*--------------------------------------------------------------------------------------------------------------------*/

const beforeDelete = ({nodes, edges}) => {

    if(nodes.length === 0)
    {
        return true;
    }

    const title = nodes.length === 1 ? 'Remove PF' : 'Remove PFs';
    const message = nodes.length === 1 ? 'Remove the selected PF and its connections?' : `Remove the ${nodes.length} selected PFs and their connections?`;

    return Promise.resolve(dialog.confirm(message, title, {icon: 'warning'})).then(confirmed => {
        if(confirmed && nodes.some(item => item.id === state.inspector.selected))
        {
            state.inspector.selected = '';
        }

        return !!confirmed;

    }).catch(exception => {
        error.value = exception.message || String(exception);

        return false;
    });
};

/*--------------------------------------------------------------------------------------------------------------------*/

const bind = (direction, slot, alias, element) => {

    try
    {
        const value = current.value;
        setBinding(value, direction, state.inspector.selected, slot, alias);
        state.workflow.graph = value;
        error.value = '';
    }
    catch(exception)
    {
        error.value = exception.message;
        element.value = Object.entries(current.value[direction]).find(([, endpoints]) =>
            (direction === 'inputs' ? endpoints : [endpoints]).some(item => item.node === state.inspector.selected && item.slot === slot))?.[0] || '';
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

/*--------------------------------------------------------------------------------------------------------------------*/
/* WORKFLOW IMPORT AND EXPORT                                                                                         */
/*--------------------------------------------------------------------------------------------------------------------*/

const importGraph = (event) => {

    const file = event.target.files[0];
    event.target.value = '';

    if(file)
    {
        return canDiscard().then(confirmed => {
            if(confirmed)
            {
                return file.text().then(text => {
                    const value = JSON.parse(text);
                    const graph = value.graph || value;

                    if(!Array.isArray(graph.nodes) || !Array.isArray(graph.connections || []))
                    {
                        throw new Error('Invalid workflow JSON.');
                    }

                    load({...createGraph(), ...graph}, null, true);
                    state.workflow.saved = '';
                    setVersions([]);
                });
            }
        });
    }

    return Promise.resolve();
};

/*--------------------------------------------------------------------------------------------------------------------*/

const exportWorkflow = () => {

    downloadFile(current.value, 'workflow.json');
};

/*--------------------------------------------------------------------------------------------------------------------*/
/* EXECUTION                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

const start = () => {

    if(selectedVersion.value)
    {
        state.actions.launch = clone(selectedVersion.value);
    }
};

/*--------------------------------------------------------------------------------------------------------------------*/

const started = (id) => {

    state.actions.launch = null;
    emit('show-run', id);
};

/*--------------------------------------------------------------------------------------------------------------------*/

/*--------------------------------------------------------------------------------------------------------------------*/
/* INITIALIZATION                                                                                                     */
/*--------------------------------------------------------------------------------------------------------------------*/

state.workflow.saved = JSON.stringify(current.value);
useRefresh(() => background(refresh), 5000);

/*--------------------------------------------------------------------------------------------------------------------*/

const hideDialogs = () => {

    state.actions.launch = null;
    archivedModal.value?.close();
    state.workflow.deleting = false;
};

onDeactivated(hideDialogs);
onBeforeUnmount(hideDialogs);

/*--------------------------------------------------------------------------------------------------------------------*/
</script>

<template>

    <div class="nyx-flex-content h-100 d-flex flex-column">
        <!-- ******************************************************************************************************* -->
        <!-- WORKFLOW CONTENT                                                                                        -->
        <!-- ******************************************************************************************************* -->

        <div class="nyx-editor-layout nyx-flex-content d-flex flex-grow-1">

            <!-- *************************************************************************************************** -->
            <!-- PROCESSING FUNCTIONS                                                                                -->
            <!-- *************************************************************************************************** -->

            <aside class="nyx-flex-content nyx-palette overflow-auto p-2 border-end">
                <nyx-search v-model="state.palette.filter"
                    class="mb-3"
                    label="Filter processing functions"
                    placeholder="Filter processing functions..." />
                <div v-for="[category, entries] in categories" :key="category" class="mb-3">
                    <div class="small text-muted border-bottom mb-2">{{ category }}</div>
                    <nyx-palette-item v-for="entry in entries"
                        :key="entry.installation_id"
                        :entry="entry"
                        @dragstart="dragStart($event, entry)"
                        @dragend="dragEnd" />
                </div>
            </aside>

            <!-- *************************************************************************************************** -->
            <!-- GRAPH AND INSPECTOR                                                                                 -->
            <!-- *************************************************************************************************** -->

            <div class="nyx-editor-workspace nyx-flex-content flex-grow-1">
                <splitter :sizes="[76, 24]" :gutter-size="5">
                    <template #left>
                        <div ref="canvas"
                            class="nyx-canvas nyx-flex-content position-relative h-100"
                            :style="{colorScheme: theme}"
                            @dragover.capture.prevent.stop="dragOver"
                            @drop.capture.prevent.stop="drop">
                            <vue-flow :node-types="nodeTypes"
                                :force-color-mode="theme"
                                :pro-options="{hideAttribution: true}"
                                :only-render-visible-elements="false"
                                :min-zoom="0.2"
                                :max-zoom="3"
                                delete-key-code="Delete"
                                :on-before-delete="beforeDelete"
                                :edges-reconnectable="false"
                                @connect="connect"
                                @node-click="state.inspector.selected = $event.node.id"
                                @pane-click="state.inspector.selected = ''"
                                @edge-click="state.inspector.selected = ''">
                                <controls position="bottom-left" />
                            </vue-flow>
                        </div>
                    </template>
                    <template #right>
                        <aside class="nyx-property-forms nyx-flex-content overflow-auto p-2">
                            <nyx-inspector v-if="node"
                                :key="node.id"
                                :node="node"
                                :graph="current"
                                :edges="edges"
                                :installations="state.palette.records"
                                :diagnostics="nodeDiagnostics"
                                @update-node="updateNode"
                                @binding="bind" />
                            <template v-else>
                                <nav-tabs content-class="nyx-flex-content">
                                    <tab-pane title="Properties" :rank="0">
                                        <div class="card mb-2">
                                            <div class="card-header nyx-properties-header px-3 py-1">
                                                <span class="text-truncate">Workflow properties</span>
                                                <button class="btn-xs btn-link flex-shrink-0 text-nowrap" type="button"
                                                    :disabled="busy || !state.workflow.record"
                                                    @click="action(archive)"
                                                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Archive workflow" aria-label="Archive workflow">
                                                    <i class="bi bi-archive fg-danger"></i>
                                                </button>
                                            </div>
                                            <div class="card-body px-3 py-2">
                                                <div class="form-field mb-1 gap-1">
                                                    <label for="nyx-workflow-name">Name</label>
                                                    <input id="nyx-workflow-name" class="form-control form-control-sm"
                                                        :class="{'is-invalid': fieldError(workflowDiagnostics, 'name', 'name')}"
                                                        :aria-invalid="!!fieldError(workflowDiagnostics, 'name', 'name')"
                                                        v-model="state.workflow.graph.name" />
                                                    <div v-if="fieldError(workflowDiagnostics, 'name', 'name')" class="invalid-feedback d-block">
                                                        {{ fieldError(workflowDiagnostics, 'name', 'name') }}
                                                    </div>
                                                </div>
                                                <div class="form-field mb-1 gap-1">
                                                    <label for="nyx-workflow-description">Description</label>
                                                    <textarea id="nyx-workflow-description" class="form-control form-control-sm"
                                                        :class="{'is-invalid': fieldError(workflowDiagnostics, 'description', 'description')}"
                                                        :aria-invalid="!!fieldError(workflowDiagnostics, 'description', 'description')"
                                                        v-model="state.workflow.graph.description" rows="3" />
                                                    <div v-if="fieldError(workflowDiagnostics, 'description', 'description')" class="invalid-feedback d-block">
                                                        {{ fieldError(workflowDiagnostics, 'description', 'description') }}
                                                    </div>
                                                </div>
                                            </div>
                                        </div>

                                        <nyx-environment v-model="state.workflow.graph.environment" :diagnostics="workflowDiagnostics" />

                                        <div v-if="Object.keys(current.inputs).length" class="card mb-2">
                                            <div class="card-header nyx-properties-header px-3 py-1">
                                                <span class="text-truncate">Public inputs</span>
                                            </div>
                                            <div class="card-body px-3 py-2">
                                                <div v-for="(endpoints, name) in current.inputs"
                                                    :key="name"
                                                    class="small mb-1">{{ name }} → {{ endpoints.map(item => `${item.node}.${item.slot}`).join(', ') }}</div>
                                            </div>
                                        </div>

                                        <div v-if="Object.keys(current.outputs).length" class="card mb-2">
                                            <div class="card-header nyx-properties-header px-3 py-1">
                                                <span class="text-truncate">Public outputs</span>
                                            </div>
                                            <div class="card-body px-3 py-2">
                                                <div v-for="(endpoint, name) in current.outputs"
                                                    :key="name"
                                                    class="small mb-1">{{ name }} ← {{ endpoint.node }}.{{ endpoint.slot }}</div>
                                            </div>
                                        </div>
                                    </tab-pane>
                                    <tab-pane title="Versions" :rank="1" @shown="action(refreshVersions)">
                                        <div v-if="!state.workflow.versions.length" class="small text-muted p-2">No published versions.</div>
                                        <table v-else class="table table-sm align-middle">
                                            <thead>
                                                <tr>
                                                    <th>Version</th>
                                                    <th>Runs</th>
                                                    <th></th>
                                                </tr>
                                            </thead>
                                            <tbody>
                                                <tr v-for="item in state.workflow.versions" :key="item.version">
                                                    <td>v{{ item.version }}</td>
                                                    <td>{{ item.run_count ?? '—' }}</td>
                                                    <td class="text-end">
                                                        <button v-if="item.run_count === 0" class="btn-sm btn-outline theme-danger"
                                                            type="button"
                                                            :disabled="busy"
                                                            data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Delete version"
                                                            aria-label="Delete version"
                                                            @click="action(() => deleteVersion(item))">
                                                            <i class="bi bi-trash2"></i>
                                                        </button>
                                                    </td>
                                                </tr>
                                            </tbody>
                                        </table>
                                    </tab-pane>
                                </nav-tabs>
                            </template>
                            <template v-if="state.inspector.showDetails && state.inspector.details !== null">
                                <div class="card mb-2">
                                    <div class="card-header nyx-properties-header px-3 py-1">
                                        <span class="text-truncate">Diagnostics</span>
                                        <button class="btn-xs btn-link flex-shrink-0 text-nowrap" type="button" @click="state.inspector.showDetails = false" aria-label="Close diagnostics">
                                            <i class="bi bi-x-lg"></i>
                                        </button>
                                    </div>
                                    <div class="card-body px-3 py-2">
                                        <div v-if="!state.inspector.details.length" class="small text-muted">No diagnostics.</div>
                                        <div v-for="(item, index) in state.inspector.details" :key="index" class="small text-break mb-2">
                                            <div :class="item.severity === 'error' ? 'text-danger' : 'text-warning'">
                                                <button v-if="item.node" class="btn-xs btn-link p-0 text-start" type="button"
                                                    :title="item.node" @click="selectDiagnostic(item)">{{ item.node_name || nodes.find(node => node.id === item.node)?.data.descriptor?.name || item.node }}</button>
                                                <span v-if="item.field_label">{{ item.node ? ' · ' : '' }}{{ item.field_label }}</span>
                                                <span v-if="!item.node && !item.field_label">{{ item.code }}</span>
                                            </div>
                                            <div>{{ item.message }}</div>
                                            <div v-if="item.path && !item.node" class="text-muted">{{ item.path.join('.') }}</div>
                                        </div>
                                    </div>
                                </div>
                            </template>
                        </aside>
                    </template>
                </splitter>
            </div>
        </div>

        <nyx-notice v-if="error || message"
            :error="error"
            :message="message"
            @dismiss="error = ''; message = ''" />
    </div>

    <!-- *********************************************************************************************************** -->
    <!-- RUN WORKFLOW                                                                                                -->
    <!-- *********************************************************************************************************** -->

    <nyx-launch v-if="state.actions.launch"
        :rpc="rpc"
        :version="state.actions.launch"
        @close="state.actions.launch = null"
        @started="started" />

    <!-- *********************************************************************************************************** -->
    <!-- ARCHIVED WORKFLOWS                                                                                          -->
    <!-- *********************************************************************************************************** -->

    <dialog ref="archivedModal" class="dialog" :aria-labelledby="`${archivedId}-title`" @cancel.prevent="closeArchived">
        <div class="dialog-header">
            <h1 class="dialog-title" :id="`${archivedId}-title`">Archived workflows</h1>
            <button type="button" class="btn-close" aria-label="Close" :disabled="busy" @click="closeArchived"></button>
        </div>
        <div class="dialog-body">
            <div v-if="archivedWorkflows.length" class="form-field">
                <label :for="archivedId">Workflow</label>
                <workflow-select :key="JSON.stringify([state.workflow.archived, archivedWorkflows.map(item => [item.id, item.name])])"
                    :id="archivedId"
                    v-model="state.workflow.archived"
                    :workflows="archivedWorkflows"
                    placeholder="Select a workflow…"
                    :disabled="busy || state.workflow.deleting" />
            </div>
            <div v-else class="text-muted">No archived workflows.</div>
            <div v-if="state.workflow.deleting" class="alert theme-warning mt-3 small" role="alert">
                Permanently delete this workflow? This cannot be undone. Workflows with published versions or execution history cannot be deleted.
            </div>
            <div v-if="error" class="alert theme-danger mt-3" role="alert">{{ error }}</div>
            <div v-if="message" class="alert theme-info mt-3" role="status">{{ message }}</div>
        </div>
        <div class="dialog-footer">
            <template v-if="state.workflow.deleting">
                <button type="button" class="btn-sm btn-outline theme-secondary" :disabled="busy" @click="state.workflow.deleting = false">Cancel</button>
                <button type="button" class="btn-sm btn-solid theme-danger" :disabled="busy || !state.workflow.archived" @click="action(() => manageArchived(true))">Delete permanently</button>
            </template>
            <template v-else>
                <button type="button" class="btn-sm btn-outline theme-secondary" :disabled="busy" @click="closeArchived">Close</button>
                <button type="button" class="btn-sm btn-outline theme-danger" :disabled="busy || !state.workflow.archived" @click="state.workflow.deleting = true">Delete</button>
                <button type="button" class="btn-sm btn-solid theme-primary" :disabled="busy || !state.workflow.archived" @click="action(() => manageArchived(false))">Restore</button>
            </template>
        </div>
    </dialog>

    <!-- *********************************************************************************************************** -->
    <!-- BUTTONS                                                                                                     -->
    <!-- *********************************************************************************************************** -->

    <teleport to="#nyx_toolbar" v-if="toolbar">

        <div class="d-flex flex-nowrap align-items-center gap-2 mw-100 overflow-x-auto">
            <div class="d-flex flex-nowrap align-items-center gap-1 flex-shrink-0 text-nowrap">
                <button class="btn-sm btn-outline theme-primary"
                    type="button"
                    :disabled="busy"
                    @click="action(newPipeline)"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="New workflow"
                    aria-label="New workflow">
                    <i class="bi bi-plus-lg" aria-hidden="true"></i>
                    <span class="d-none d-lg-inline"> New</span>
                </button>

                <workflow-select :key="JSON.stringify([workflowSelection, state.workflow.opened, activeWorkflows.map(item => [item.id, item.name])])"
                    style="width: 12rem;"
                    :workflows="activeWorkflows"
                    :model-value="state.workflow.opened"
                    :disabled="busy"
                    @update:model-value="selectWorkflow">
                    <button class="btn-sm btn-outline theme-secondary"
                        type="button"
                        :disabled="busy"
                        @click="showArchived"
                        data-bs-toggle="tooltip" data-bs-placement="bottom"
                        data-bs-title="Archived workflows"
                        aria-label="Archived workflows">
                        <i class="bi bi-archive" aria-hidden="true"></i>
                    </button>
                </workflow-select>

                <button class="btn-sm btn-outline theme-secondary"
                    type="button"
                    :disabled="busy"
                    @click="action(refresh)"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Refresh workflows and PFs"
                    aria-label="Refresh workflows and PFs">
                    <i class="bi bi-arrow-clockwise"></i>
                </button>
            </div>

            <div class="d-flex flex-nowrap align-items-center gap-1 flex-shrink-0 text-nowrap">
                <button class="btn-sm btn-outline theme-primary"
                    type="button"
                    :disabled="busy"
                    @click="action(saveDraft)"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Save workflow"
                    aria-label="Save workflow">
                    <i class="bi bi-floppy" aria-hidden="true"></i>
                    <span class="d-none d-lg-inline"> Save</span>{{ dirty ? ' *' : '' }}
                </button>
                <button class="btn-sm btn-outline theme-primary"
                    type="button"
                    :disabled="busy"
                    @click="action(validate)"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Validate workflow"
                    aria-label="Validate workflow">
                    <i class="bi bi-check2-circle" aria-hidden="true"></i>
                    <span class="d-none d-lg-inline"> Validate</span>
                </button>
                <button class="btn-sm btn-solid theme-primary"
                    type="button"
                    :disabled="busy"
                    @click="action(publish)"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Publish workflow"
                    aria-label="Publish workflow">
                    <i class="bi bi-upload" aria-hidden="true"></i>
                    <span> Publish</span>
                </button>
            </div>

            <div class="input-group input-group-sm flex-nowrap w-auto flex-shrink-0 text-nowrap">
                <select class="form-control form-control-sm w-auto mw-100"
                    style="min-width: 6.5rem;"
                    aria-label="Workflow version"
                    v-model.number="state.workflow.version"
                    :disabled="busy || !state.workflow.versions.length">
                    <option v-for="item in state.workflow.versions"
                        :key="item.version"
                        :value="item.version">v{{ item.version }}</option>
                </select>

                <button class="btn-sm btn-solid theme-success"
                    type="button"
                    :disabled="busy || !selectedVersion"
                    @click="start"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Run selected version"
                    aria-label="Run selected version">
                    <i class="bi bi-play-fill" aria-hidden="true"></i>
                    <span> Run</span>
                </button>
            </div>

            <div class="d-flex flex-nowrap align-items-center gap-1 flex-shrink-0 text-nowrap">
                <button class="btn-sm btn-outline theme-secondary"
                    type="button"
                    :disabled="busy"
                    @click="fileInput.click()"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Import JSON"
                    aria-label="Import JSON">
                    <i class="bi bi-file-earmark-arrow-up" aria-hidden="true"></i>
                    <span class="d-none d-lg-inline"> Import JSON</span>
                </button>
                <input ref="fileInput"
                    type="file"
                    accept=".json,application/json"
                    class="d-none"
                    @change="action(() => importGraph($event))" />
                <button class="btn-sm btn-outline theme-secondary"
                    type="button"
                    :disabled="busy"
                    @click="exportWorkflow"
                    data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-title="Export JSON"
                    aria-label="Export JSON">
                    <i class="bi bi-file-earmark-arrow-down" aria-hidden="true"></i>
                    <span class="d-none d-lg-inline"> Export JSON</span>
                </button>
            </div>
        </div>

    </teleport>

    <!-- *********************************************************************************************************** -->

</template>
