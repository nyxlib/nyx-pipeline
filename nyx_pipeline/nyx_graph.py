# -*- coding: utf-8 -*-
########################################################################################################################

import graphlib

########################################################################################################################

import nyx_pipeline.nyx_builtin as builtin
import nyx_pipeline.nyx_common as common
import nyx_pipeline_pf as pf

########################################################################################################################

def check_slots(source: pf.Slot, target: pf.Slot) -> None:
    """Check declared compatibility; validate concrete cardinality at execution."""

    if source.product and target.product and source.product != target.product:
        raise ValueError(f'Incompatible products: {source.product} -> {target.product}')

    if target.extensions and (not source.extensions or not set(source.extensions) <= set(target.extensions)):
        raise ValueError('Incompatible file extensions')

    if not source.required and target.required:
        raise ValueError('Optional input cannot supply a mandatory input')

    if source.max_items is not None and source.max_items < target.min_items:
        raise ValueError('Collection maximum is incompatible')

    if target.max_items is not None and source.min_items > target.max_items:
        raise ValueError('Collection minimum is incompatible')

########################################################################################################################

def parent_tasks(task: dict) -> set[str]:
    """Return all direct data and completion dependencies of an task."""

    return set(task.get('parents', ())) | {
        binding[1] for binding in task['inputs'].values() if binding is not None and binding[0] == 'task'
    }

########################################################################################################################

def reachable_tasks(tasks: dict, bindings) -> set[str]:
    """Return the tasks contributing to the selected symbolic outputs.

    Parameters
    ----------
    tasks : dict
        Task descriptions, indexed by task ID.
    bindings : iterable
        Selected output bindings; external and absent bindings are ignored.

    Returns
    -------
    set[str]
        IDs of all tasks required to produce the selected outputs.
    """

    reachable = set()
    pending = list(bindings)

    ####################################################################################################################
    # WALK THE DEPENDENCIES WITHOUT RECURSION                                                                          #
    ####################################################################################################################

    while pending:

        binding = pending.pop()

        if binding is not None and binding[0] == 'task':

            task_id = binding[1]

            if task_id not in reachable:

                reachable.add(task_id)

                pending.extend(('task', parent, None) for parent in parent_tasks(tasks[task_id]))

    return reachable

########################################################################################################################

def check_version(version: dict) -> None:
    """Reject execution of historical versions using removed composite PFs."""

    if (version.get('expanded', {}).get('composites') or
            any(item.get('descriptor', {}).get('kind') == 'composite' for item in version.get('lock', []))):
        raise ValueError('This workflow uses unsupported composite PFs; publish an executable-only version')

    for task in version.get('expanded', {}).get('tasks', {}).values():

        declarations = [*task.get('input_slots', {}).values(), *task.get('outputs', {}).values()]

        if any(slot.get('type') not in ('files', 'collection') for slot in declarations) or 'slot_type' in task.get('parameters', {}):
            raise ValueError('This workflow uses obsolete slot contracts; republish with the Files SDK')

    if any(item.get('sdk_version') not in (None, pf.__version__) for item in version.get('lock', [])):
        raise ValueError('This workflow uses an obsolete PF SDK; reinstall and republish')

########################################################################################################################

class GraphValidationError(ValueError):
    """Carry structured diagnostics while retaining ordinary ValueError semantics."""

    ####################################################################################################################

    def __init__(self, diagnostics: list[dict]):
        """Keep the field locations and a readable summary for publication errors."""

        self.diagnostics = diagnostics

        super().__init__('; '.join(': '.join(filter(None, (item.get('node_name'), item.get('field_label'),
                                                           item['message']))) for item in diagnostics))

########################################################################################################################

def node_diagnostic(node, message: str, code: str, descriptor = None, field: str | None = None,
                    field_label: str | None = None, section: str | None = None) -> dict:
    """Identify a node and, when available, an editable property or slot."""

    result = dict(code = code, severity = 'error', message = message, node = node.id,
                  node_name = node.label or (descriptor.name if descriptor is not None else node.pf))

    if field is not None:
        result.update(section = section, field = field, field_label = field_label or field)

    return result

########################################################################################################################

class GraphCompiler:
    """Validate an immutable graph of executable PFs."""

    ####################################################################################################################

    def __init__(self, get_installation):
        """Accept a registry lookup callable without coupling to SQLite."""

        self.get_installation = get_installation
        self.tasks = {}
        self.installations = set()
        self.inputs = {}
        self.warnings = []

    ####################################################################################################################

    def get_descriptor(self, reference: dict):
        """Return a validated installation record and its descriptor."""

        record = self.get_installation(reference['installation_id'])
        if record['descriptor'].get('kind', 'executable') != 'executable':
            raise ValueError('Composite PFs are no longer supported; replace this node with executable PFs')

        if record.get('sdk_version') not in (None, pf.__version__):
            raise ValueError('PF uses an obsolete SDK; reinstall it with SDK ' + pf.__version__)

        descriptor = pf.Descriptor.model_validate(record['descriptor'])

        if descriptor.id != reference['pf'] or record['state'] != 'READY':
            raise ValueError(f'PF not installed or identity unavailable: {descriptor.name}')

        self.installations.add(record['id'])

        return record, descriptor

    ####################################################################################################################

    def compile(self, graph: pf.Graph) -> dict:
        """Return a serializable expanded graph and its immutable references."""

        ################################################################################################################
        # BUILD GRAPH                                                                                                  #
        ################################################################################################################

        outputs = self.build(graph)

        if not outputs:
            raise ValueError('A pipeline requires at least one final output')

        ################################################################################################################
        # SELECT REACHABLE TASKS                                                                                       #
        ################################################################################################################

        reachable = reachable_tasks(self.tasks, outputs.values())

        ################################################################################################################
        # REPORT UNUSED TASKS                                                                                          #
        ################################################################################################################

        for task_id in self.tasks.keys() - reachable:
            self.warnings.append(dict(code = 'UNREACHABLE', severity = 'warning', node = task_id,
                                      message = 'Task has no requested output'))

        return dict(
            tasks = {key: value for key, value in self.tasks.items() if key in reachable},
            outputs = outputs,
            inputs = self.inputs,
            installations = sorted(self.installations),
            warnings = self.warnings,
        )

    ####################################################################################################################

    def check_parameters(self, node: pf.Node, descriptor: pf.Descriptor, installation_id: str) -> list[dict]:
        """Collect every invalid property using the SDK's parameter validation rules."""

        diagnostics = []

        for name in sorted(set(node.parameters) - set(descriptor.parameters)):
            diagnostics.append(node_diagnostic(node, 'Unknown parameter', 'INVALID_PARAMETER', descriptor,
                                               name, name, 'parameters'))

        for name, declaration in descriptor.parameters.items():

            value = node.parameters.get(name, declaration.default)

            try:
                declaration.check(value)

                if installation_id == builtin.RENAME and name == 'name':
                    common.check_id(value)

                if installation_id in builtin.NATIVE and name == 'extension' and value:
                    pf.Slot(extensions = [value])

            except (ValueError, TypeError, OverflowError) as error:
                message = str(error)

                if installation_id in builtin.NATIVE and name == 'extension' and hasattr(error, 'errors'):
                    message = 'Extensions must be safe suffixes beginning with a dot'

                diagnostics.append(node_diagnostic(node, message, 'INVALID_PARAMETER', descriptor,
                                                   name, declaration.label, 'parameters'))

        return diagnostics

    ####################################################################################################################

    def build(self, graph: pf.Graph) -> dict:
        """Resolve node contracts and build tasks in topological order."""

        ################################################################################################################
        # VALIDATE GRAPH STRUCTURE                                                                                     #
        ################################################################################################################

        environment = {name: value.model_dump() for name, value in graph.environment.items()}

        nodes = {node.id: node for node in graph.nodes}

        if len(nodes) != len(graph.nodes):
            raise ValueError('Duplicate node ID')

        descriptors = {}
        records = {}
        parents = {key: set() for key in nodes}
        incoming = {key: {} for key in nodes}
        resolved = {}

        ################################################################################################################
        # RESOLVE PF REFERENCES                                                                                        #
        ################################################################################################################

        diagnostics = []

        for node in graph.nodes:

            try:
                if node.pending_descriptor is not None:
                    raise ValueError(f'PF not installed or unresolved: {node.pf}')

                reference = dict(installation_id = node.installation_id, pf = node.pf)
                record, descriptor = self.get_descriptor(reference)

            except (ValueError, KeyError, TypeError) as error:
                diagnostics.append(node_diagnostic(node, str(error), 'INVALID_PF'))
                continue

            ############################################################################################################
            # VALIDATE ALL PROPERTIES BEFORE RESOLVING DYNAMIC SLOTS                                                    #
            ############################################################################################################

            errors = self.check_parameters(node, descriptor, record['id'])
            diagnostics.extend(errors)

            if not errors:
                try:
                    descriptors[node.id] = builtin.describe(record['id'], descriptor, node.parameters)
                    records[node.id] = record

                except (ValueError, KeyError, TypeError) as error:
                    diagnostics.append(node_diagnostic(node, str(error), 'INVALID_PF', descriptor))

        if diagnostics:
            raise GraphValidationError(diagnostics)

        ################################################################################################################

        def slot(endpoint, direction):
            """Resolve a graph endpoint to its declared slot."""

            try:
                return getattr(descriptors[endpoint.node], direction)[endpoint.slot]

            except KeyError as error:
                raise ValueError(f'Unknown {direction} endpoint: {endpoint.node}/{endpoint.slot}') from error

        ################################################################################################################

        def bind(endpoint, binding):
            """Bind exactly one producer to an input endpoint."""

            slot(endpoint, 'inputs')

            if endpoint.slot in incoming[endpoint.node]:
                raise ValueError(f'Duplicate input binding: {endpoint.node}/{endpoint.slot}')

            incoming[endpoint.node][endpoint.slot] = binding

        ################################################################################################################
        # INTERNAL CONNECTIONS                                                                                         #
        ################################################################################################################

        for connection in graph.connections:

            if records[connection.source.node]['id'] == builtin.END:
                raise ValueError('Pipeline End cannot have outgoing connections')

            source = slot(connection.source, 'outputs')
            target = slot(connection.target, 'inputs')
            binding = ('node', connection.source.node, connection.source.slot)

            parents[connection.target.node].add(connection.source.node)

            if records[connection.target.node]['id'] == builtin.END:

                if binding in incoming[connection.target.node].values():
                    raise ValueError('Duplicate terminal connection')

                name = f'product_{len(incoming[connection.target.node]) + 1}'
                incoming[connection.target.node][name] = binding

            else:

                if records[connection.source.node]['id'] == builtin.GLOB:

                    pass  # The actual selected files are checked at execution.

                else:

                    if (records[connection.source.node]['id'] in builtin.NATIVE and
                            not source.extensions):
                        source = source.model_copy(update = {'extensions': target.extensions})

                    check_slots(source, target)

                bind(connection.target, binding)

        ################################################################################################################
        # PUBLIC BOUNDARY                                                                                              #
        ################################################################################################################

        inputs = graph.inputs
        outputs = graph.outputs

        for name, endpoints in inputs.items():

            if not endpoints:
                raise ValueError(f'Unused public input: {name}')

            for endpoint in endpoints:

                target = slot(endpoint, 'inputs')

                if records[endpoint.node]['id'] == builtin.END:
                    raise ValueError('Pipeline End accepts connections, not public inputs')

                self.inputs.setdefault(name, []).append(target.model_dump(mode = 'json'))
                binding = ('external', name)

                bind(endpoint, binding)

        ################################################################################################################
        # TOPOLOGICAL ORDER                                                                                            #
        ################################################################################################################

        try:
            order = tuple(graphlib.TopologicalSorter(parents).static_order())

        except graphlib.CycleError as error:
            raise ValueError('Dataflow cycle in pipeline') from error

        ################################################################################################################
        # CHECK ALL REQUIRED INPUTS                                                                                     #
        ################################################################################################################

        for node_id in order:

            descriptor = descriptors[node_id]

            if records[node_id]['id'] == builtin.END:
                if not incoming[node_id]:
                    diagnostics.append(node_diagnostic(nodes[node_id], 'Pipeline End has no parents',
                                                       'MISSING_INPUT', descriptor))
                continue

            for name, declaration in descriptor.inputs.items():
                if declaration.required and name not in incoming[node_id]:
                    diagnostics.append(node_diagnostic(nodes[node_id], 'Missing required input', 'MISSING_INPUT',
                                                       descriptor, name, declaration.label, 'inputs'))

        if diagnostics:
            raise GraphValidationError(diagnostics)

        for node_id in order:

            node = nodes[node_id]
            descriptor = descriptors[node_id]
            record = records[node_id]
            task_id = node_id
            node_inputs = {}
            wait_for = sorted(parents[node_id])
            node_environment = dict(environment or {})
            node_environment.update({name: value.model_dump()
                                     for name, value in node.environment.items()})

            ############################################################################################################
            # RESOLVE INPUT BINDINGS                                                                                   #
            ############################################################################################################

            declarations = descriptor.inputs

            if record['id'] == builtin.END:

                declarations = {name: pf.Slot() for name in incoming[node_id]}

            for name, declaration in declarations.items():

                binding = incoming[node_id].get(name)

                if binding is not None and binding[0] == 'node':
                    binding = resolved[binding[1]][binding[2]]

                node_inputs[name] = binding

            ############################################################################################################
            # REGISTER TASK                                                                                            #
            ############################################################################################################

            self.tasks[task_id] = dict(
                id = task_id,
                installation_id = record['id'],
                pf = descriptor.id,
                pf_name = descriptor.name,
                inputs = node_inputs,
                input_slots = {key: value.model_dump(mode = 'json') for key, value in declarations.items()},
                parents = wait_for,
                outputs = {key: value.model_dump(mode = 'json') for key, value in descriptor.outputs.items()},
                parameters = descriptor.effective_parameters(node.parameters),
                environment = node_environment,
                resources = descriptor.resources.model_dump(),
                interpreter = record['interpreter'],
                entry = record['entry'],
                installation_path = record['path'],
                network = descriptor.network,
            )

            resolved[node_id] = {key: ('task', task_id, key) for key in descriptor.outputs}

        ################################################################################################################
        # RESOLVE PUBLIC OUTPUTS                                                                                        #
        ################################################################################################################

        result = {}

        for name, endpoint in outputs.items():

            slot(endpoint, 'outputs')

            result[name] = resolved[endpoint.node][endpoint.slot]

        ################################################################################################################
        # EXPOSE TERMINAL PRODUCTS AND COMPLETION                                                                     #
        ################################################################################################################

        terminals = [node_id for node_id in order if records[node_id]['id'] == builtin.END]

        for node_id in terminals:

            products = self.tasks[node_id]['inputs']
            implicit = {f'{node_id}.{name}': binding for name, binding in products.items()}
            implicit[f'{node_id}.completion'] = resolved[node_id]['completion']

            if set(implicit) & set(result):
                raise ValueError('Output name conflicts with a Pipeline End product')

            result.update(implicit)

        if terminals:

            completed = reachable_tasks(self.tasks, (resolved[node]['completion'] for node in terminals))

            if set(self.tasks) - completed:
                raise ValueError('Every task must lead to a Pipeline End when terminal nodes are used')

        return result

########################################################################################################################
