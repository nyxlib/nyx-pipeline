/*--------------------------------------------------------------------------------------------------------------------*/

import {equalJSON} from './graph.js';

/*--------------------------------------------------------------------------------------------------------------------*/

/** Find the messages associated with one editable field. */
export function fieldError(diagnostics, section, field)
{
    return diagnostics.filter(item => item.severity === 'error' && item.section === section && item.field === field)
        .map(item => item.message).join('; ');
}

/*--------------------------------------------------------------------------------------------------------------------*/

/** Keep unrelated field diagnostics when a draft is edited, ignoring layout changes. */
export function retainDiagnostics(diagnostics, previous, current)
{
    const semantic = graph => ({...graph, nodes: graph.nodes.map(({position, ...node}) => node)});

    if(equalJSON(semantic(previous), semantic(current)))
    {
        return diagnostics;
    }

    return diagnostics.filter(item => {

        const before = item.node ? previous.nodes.find(node => node.id === item.node) : previous;
        const after = item.node ? current.nodes.find(node => node.id === item.node) : current;

        if(!before || !after || before.installation_id !== after.installation_id || before.pf !== after.pf)
        {
            return false;
        }

        if(['parameters', 'environment'].includes(item.section) && item.field)
        {
            return equalJSON(before[item.section]?.[item.field], after[item.section]?.[item.field]);
        }

        if(['label', 'name', 'description'].includes(item.section))
        {
            return equalJSON(before[item.section], after[item.section]);
        }

        if(item.section === 'inputs' && item.node)
        {
            const bindings = graph => [
                ...graph.connections.filter(connection => connection.target.node === item.node && connection.target.slot === item.field),
                ...Object.entries(graph.inputs).filter(([, endpoints]) => endpoints.some(endpoint => endpoint.node === item.node && endpoint.slot === item.field)),
            ];

            return equalJSON(bindings(previous), bindings(current)) && equalJSON(before.parameters, after.parameters);
        }

        return false;
    });
}

/*--------------------------------------------------------------------------------------------------------------------*/
