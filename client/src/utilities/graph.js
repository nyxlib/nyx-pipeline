/*--------------------------------------------------------------------------------------------------------------------*/
/* CONSTANTS                                                                                                          */
/*--------------------------------------------------------------------------------------------------------------------*/

export const IDENTIFIER = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/;

/*--------------------------------------------------------------------------------------------------------------------*/

/** Copy JSON graph data without retaining reactive references. */
export function clone(value)
{
    return JSON.parse(JSON.stringify(value));
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Create an empty canonical Pipeline graph. */
export function createGraph(name = 'New pipeline')
{
    return {
        schema_version: 1,
        name,
        description: '',
        environment: {},
        nodes: [],
        connections: [],
        inputs: {},
        outputs: {},
    };
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Instantiate a PF descriptor with its declared parameter defaults. */
export function createNode(record, id, position)
{
    const descriptor = record.descriptor;
    const parameters = {};

    for(const [name, parameter] of Object.entries(descriptor.parameters || {}))
    {
        parameters[name] = clone(parameter.default ?? (parameter.type === 'bool' ? false :
            parameter.type === 'enum' ? parameter.choices[0] : null));
    }

    return {
        id,
        installation_id: record.installation_id,
        pf: descriptor.id,
        parameters,
        environment: {},
        position,
        label: '',
        group: '',
    };
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Compare JSON contracts independently of object key order. */
export function equalJSON(left, right)
{
    if(left === right)
    {
        return true;
    }

    if(!left || !right || typeof left !== 'object' || typeof right !== 'object' ||
       Array.isArray(left) !== Array.isArray(right))
    {
        return false;
    }

    const keys = Object.keys(left);

    return keys.length === Object.keys(right).length &&
        keys.every(key => Object.hasOwn(right, key) && equalJSON(left[key], right[key]));
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Find installations compatible with a pending node. */
export function matchingInstallations(node, records)
{
    return node.pending_descriptor ? records.filter(record => record.installed !== false &&
        (node.installation_id.startsWith('pending.') || record.installation_id === node.installation_id) &&
        equalJSON(record.descriptor, node.pending_descriptor)) : [];
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Resolve a pending node only when its exact contract has one installed match. */
export function resolveNode(node, records)
{
    const matches = matchingInstallations(node, records);

    if(matches.length === 1)
    {
        const result = {...node, installation_id: matches[0].installation_id};

        delete result.pending_descriptor;

        return result;
    }

    return node;
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Resolve the configurable slots of the native PF contracts. */
export function describeNode(record, node)
{
    const descriptor = node.pending_descriptor || record?.descriptor;
    const id = node.installation_id;

    if(!descriptor || !id.startsWith('nyx.builtin.') || ['nyx.builtin.glob.v1', 'nyx.builtin.end.v1'].includes(id))
    {
        return descriptor || null;
    }

    /*----------------------------------------------------------------------------------------------------------------*/
    /* RESOLVE THE PARAMETER DEFAULTS                                                                                 */
    /*----------------------------------------------------------------------------------------------------------------*/

    const values = Object.fromEntries(Object.entries(descriptor.parameters || {}).map(([name, parameter]) => [
        name, node.parameters?.[name] ?? parameter.default,
    ]));

    const product = {
        type: 'files',
        extensions: values.extension ? [values.extension] : [],
        required: true,
        min_items: 0,
        max_items: null,
    };

    const controls = ['nyx.builtin.delay.v1', 'nyx.builtin.barrier.v1', 'nyx.builtin.pass_through.v1'];
    const inputs = {source: {...product, label: 'Source'}};
    const outputs = {files: {...product, label: 'Files'}};

    /*----------------------------------------------------------------------------------------------------------------*/
    /* RESOLVE DYNAMIC PORTS                                                                                          */
    /*----------------------------------------------------------------------------------------------------------------*/

    if(controls.includes(id) || id === 'nyx.builtin.merge.v1')
    {
        const count = Number.isInteger(values.slots) && values.slots >= 1 && values.slots <= 64 ? values.slots : 1;
        const slots = (key, label) => Object.fromEntries(Array.from({length: count}, (_, index) => [
            `${key}_${index + 1}`, {...product, label: `${label} ${index + 1}`},
        ]));

        return {...descriptor, inputs: slots('input', 'Input'),
            outputs: id === 'nyx.builtin.merge.v1' ? outputs : slots('output', 'Output')};
    }

    if(id === 'nyx.builtin.archive_create.v1')
    {
        const extensions = {zip: '.zip', tar: '.tar', 'tar.gz': '.tar.gz'};
        return {...descriptor, inputs, outputs: {archive: {...product, min_items: 1, max_items: 1, label: 'Archive', extensions: [extensions[values.format] || '.zip']}}};
    }

    if(id === 'nyx.builtin.archive_extract.v1')
    {
        return {...descriptor, outputs};
    }

    if(id === 'nyx.builtin.checksum.v1')
    {
        return {...descriptor, inputs, outputs: {checksums: {...product, min_items: 1, max_items: 1, label: 'Checksums', extensions: ['.sha256']}}};
    }

    return {...descriptor, inputs, outputs};
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Convert canonical graph data to Vue Flow nodes and edges. */
export function toFlow(graph, records)
{
    const descriptors = new Map(records.map(record => [record.installation_id, record]));

    const nodes = graph.nodes.map((value, index) => {
        const node = resolveNode(clone(value), records);

        if(node.installation_id.startsWith('nyx.builtin.') && node.parameters &&
            'slot_type' in node.parameters)
        {
            delete node.parameters.slot_type;
        }

        const descriptor = describeNode(descriptors.get(node.installation_id), node);

        for(const [name, parameter] of Object.entries(descriptor?.parameters || {}))
        {
            if(node.parameters?.[name] == null && ['bool', 'enum'].includes(parameter.type))
            {
                node.parameters ||= {};
                node.parameters[name] = clone(parameter.default ?? (parameter.type === 'bool' ? false : parameter.choices[0]));
            }
        }

        return {
            id: node.id,
            type: 'pf',
            position: {x: node.position?.x ?? index * 260, y: node.position?.y ?? 80},
            data: {node, descriptor, installed: !node.pending_descriptor && descriptors.has(node.installation_id) && descriptors.get(node.installation_id).installed !== false},
        };
    });

    const edges = graph.connections.map((connection, index) => ({
        id: `edge_${index}`,
        source: connection.source.node,
        sourceHandle: connection.source.slot,
        target: connection.target.node,
        targetHandle: connection.target.slot,
    }));

    return {nodes, edges};
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Serialize the editor state back into the canonical graph schema. */
export function toGraph(graph, nodes, edges)
{
    const result = clone(graph);
    const ids = new Set(nodes.map(node => node.id));

    if(result.input_bindings && !Object.keys(result.input_bindings).length)
    {
        delete result.input_bindings;
    }

    if(result.output_bindings && !Object.keys(result.output_bindings).length)
    {
        delete result.output_bindings;
    }

    result.nodes = nodes.map(node => {
        const model = {...clone(node.data.node), position: {x: node.position.x, y: node.position.y}};

        if(model.dependency === null)
        {
            delete model.dependency;
        }

        if(model.pending_descriptor === null)
        {
            delete model.pending_descriptor;
        }

        return model;
    });

    result.connections = edges.filter(edge => ids.has(edge.source) && ids.has(edge.target)).map(edge => ({
        source: {node: edge.source, slot: edge.sourceHandle},
        target: {node: edge.target, slot: edge.targetHandle},
    }));

    /*----------------------------------------------------------------------------------------------------------------*/
    /* PRUNE BINDINGS OF DELETED NODES                                                                                */
    /*----------------------------------------------------------------------------------------------------------------*/

    for(const [name, endpoints] of Object.entries(result.inputs))
    {
        result.inputs[name] = endpoints.filter(endpoint => ids.has(endpoint.node));

        if(!result.inputs[name].length)
        {
            delete result.inputs[name];
        }
    }

    for(const [name, endpoint] of Object.entries(result.outputs))
    {
        if(!ids.has(endpoint.node))
        {
            delete result.outputs[name];
        }
    }

    return result;
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Reject incompatible or cyclic connections before server validation. */
export function checkConnection(connection, nodes, edges, inputs)
{
    const producer = nodes.find(node => node.id === connection.source)?.data;
    const consumer = nodes.find(node => node.id === connection.target)?.data;
    const source = producer?.descriptor?.outputs?.[connection.sourceHandle];
    const target = consumer?.descriptor?.inputs?.[connection.targetHandle];
    const terminal = consumer?.node?.installation_id === 'nyx.builtin.end.v1';

    if(producer?.node?.installation_id === 'nyx.builtin.end.v1')
    {
        return 'Pipeline End cannot have outgoing connections.';
    }

    const glob = producer?.node?.installation_id === 'nyx.builtin.glob.v1';

    if(!source || !target || (!terminal && source.type !== target.type))
    {
        return 'Incompatible or unavailable slots.';
    }

    if(!terminal && !glob)
    {
        if(source.product && target.product && source.product !== target.product)
        {
            return 'Incompatible scientific products.';
        }

        const genericCollection = producer.node.installation_id.startsWith('nyx.builtin.') &&
            source.type === 'files' && !source.extensions?.length;

        if(!genericCollection && target.extensions?.length &&
           (!source.extensions?.length || source.extensions.some(ext => !target.extensions.includes(ext))))
        {
            return 'Incompatible file extensions.';
        }

        if(!source.required && target.required)
        {
            return 'An optional product cannot supply a required input.';
        }

        if((source.max_items != null && source.max_items < (target.min_items ?? 0)) ||
           (target.max_items != null && (source.min_items ?? 0) > target.max_items))
        {
            return 'Incompatible collection cardinality.';
        }

    }

    /*----------------------------------------------------------------------------------------------------------------*/
    /* REJECT DUPLICATE PRODUCERS AND CYCLES                                                                          */
    /*----------------------------------------------------------------------------------------------------------------*/

    const occupied = edges.some(edge =>
        edge.target === connection.target && edge.targetHandle === connection.targetHandle &&
        (!terminal || (edge.source === connection.source && edge.sourceHandle === connection.sourceHandle))
    );

    const exposed = Object.values(inputs).flat().some(endpoint =>
        endpoint.node === connection.target && endpoint.slot === connection.targetHandle
    );

    if(occupied || exposed)
    {
        return 'Input already connected or exposed.';
    }

    const pending = [connection.target];
    const visited = new Set();

    while(pending.length)
    {
        const id = pending.pop();

        if(id === connection.source)
        {
            return 'Connections must not create cycles.';
        }

        if(!visited.has(id))
        {
            visited.add(id);
            pending.push(...edges.filter(edge => edge.source === id).map(edge => edge.target));
        }
    }

    return '';
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Replace the public input or output binding of a graph endpoint. */
export function setBinding(graph, direction, node, slot, alias)
{
    if(alias && !IDENTIFIER.test(alias))
    {
        throw new Error('Invalid public slot name.');
    }

    const bindings = graph[direction];
    const endpoint = {node, slot};
    const matches = item => item.node === node && item.slot === slot;

    if(direction === 'outputs' && alias && Object.hasOwn(bindings, alias) && !matches(bindings[alias]))
    {
        throw new Error('Output alias already used.');
    }

    /*----------------------------------------------------------------------------------------------------------------*/
    /* REPLACE THE EXISTING PUBLIC BINDING                                                                            */
    /*----------------------------------------------------------------------------------------------------------------*/

    for(const [name, value] of Object.entries(bindings))
    {
        if(direction === 'inputs')
        {
            bindings[name] = value.filter(item => !matches(item));

            if(!bindings[name].length)
            {
                delete bindings[name];
            }
        }
        else if(matches(value))
        {
            delete bindings[name];
        }
    }

    if(alias)
    {
        if(direction === 'inputs')
        {
            bindings[alias] = [...(Object.hasOwn(bindings, alias) ? bindings[alias] : []), endpoint];
        }
        else
        {
            bindings[alias] = endpoint;
        }
    }
}

/*--------------------------------------------------------------------------------------------------------------------*/
