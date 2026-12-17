# -*- coding: utf-8 -*-
########################################################################################################################

import hashlib
import pathlib
import re
import shlex
import sys

########################################################################################################################

import nyx_pipeline.nyx_builtin as builtin
import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_graph as graph_utils

########################################################################################################################

def task_key(task_id: str, pf_name: str, length: int = 16) -> str:
    """Map a task ID and PF name onto a readable, deterministic rule identifier."""

    name = re.sub(r'[^a-z0-9]+', '_', pf_name.lower()).strip('_')[:48].rstrip('_') or 'pf'
    digest = hashlib.sha256(task_id.encode()).hexdigest()

    if name[0].isdigit():
        name = f'pf_{name}'

    return f'{name}_{digest[:length]}'

########################################################################################################################

def output_paths(directory: pathlib.Path, task: dict) -> dict:
    """Allocate flat, distinct products using their slot names and extensions."""

    outputs = {}
    used = set()

    for name, slot in task['outputs'].items():

        basename = name
        filename = basename
        index = 2

        while filename.casefold() in used:

            filename = f'{basename}_{index}'
            index += 1

        used.add(filename.casefold())
        outputs[name] = str(directory / filename)

    return outputs

########################################################################################################################

def compile_workflow(root: pathlib.Path, graph: dict, inputs: dict, targets: list[str], resources: dict,
                     sandbox: str | None = None, allow_network: bool = False, dataset_roots = ()) -> dict:
    """Allocate all task outputs, then emit a concrete Snakemake workflow."""

    ####################################################################################################################
    # VALIDATE TARGETS                                                                                                 #
    ####################################################################################################################

    if graph.get('composites'):
        raise ValueError('Composite PFs are no longer supported')

    if not targets or set(targets) - set(graph['outputs']):
        raise ValueError('Unknown or empty target selection')

    ####################################################################################################################
    # SELECT DEPENDENCY CLOSURE                                                                                        #
    ####################################################################################################################

    tasks = {}
    keys = set()

    if any(task['installation_id'] == builtin.END for task in graph['tasks'].values()):
        targets = list(graph['outputs'])

    reachable = graph_utils.reachable_tasks(graph['tasks'], (graph['outputs'][name] for name in targets))

    ####################################################################################################################
    # ALLOCATE OUTPUTS                                                                                                 #
    ####################################################################################################################

    for task_id, task in graph['tasks'].items():

        if task_id not in reachable:
            continue

        pf_name = task.get('pf_name', task['pf'])
        key = task_key(task_id, pf_name)

        if key in keys:
            key = task_key(task_id, pf_name, length = 64)

        if key in keys:
            raise ValueError(f'Duplicate task directory: {task_id}')

        keys.add(key)

        directory = root / 'tasks' / key
        directory.mkdir(parents = True, exist_ok = True)
        outputs = output_paths(directory, task)

        if task['resources']['threads'] > resources['threads'] or task['resources']['mem_mb'] > resources['mem_mb']:
            raise ValueError(f'Task exceeds run resource budget: {task_id}')

        tasks[task_id] = dict(
            task,
            key = key,
            directory = str(directory),
            paths = outputs,
            receipt = str(directory / '.nyx-receipt.json'),
            attempts = str(root / '.attempts' / key),
            sandbox = sandbox,
            allow_network = allow_network,
        )

    ####################################################################################################################
    # BIND INPUTS AND RECEIPTS                                                                                         #
    ####################################################################################################################

    def resolve(binding):
        """Resolve one symbolic binding to a canonical artifact path."""

        if binding is None:
            return None

        if binding[0] == 'external':

            value = inputs[binding[1]]

            return value['path'] if value is not None else None

        return tasks[binding[1]]['paths'][binding[2]]

    ####################################################################################################################

    for task in tasks.values():

        task['bindings'] = {name: resolve(binding) for name, binding in task['inputs'].items()}
        task['receipts'] = sorted(tasks[parent]['receipt'] for parent in graph_utils.parent_tasks(task))

    ####################################################################################################################
    # BUILD EXECUTION PLAN                                                                                             #
    ####################################################################################################################

    outputs = {name: resolve(graph['outputs'][name]) for name in targets}
    requested = sorted({*outputs.values(), *(tasks[graph['outputs'][name][1]]['receipt'] for name in targets)})
    plan = dict(
        schema_version = 1,
        root = str(root),
        tasks = tasks,
        inputs = inputs,
        outputs = outputs,
        resources = resources,
        targets = targets,
        dataset_roots = [str(path) for path in dataset_roots],
    )
    common.write_json(root / 'plan.json', plan)

    ####################################################################################################################
    # GENERATE RULES FROM TRUSTED TEMPLATES                                                                            #
    ####################################################################################################################

    lines = ['# Generated by Nyx Pipeline. Do not edit.', '', 'rule all:', '    input:', f'        {requested!r}', '']

    for task in tasks.values():

        dependencies = sorted({path for path in task['bindings'].values() if path is not None} | set(task['receipts']))
        products = []

        for name, path in task['paths'].items():

            products.append(f'directory({path!r})')

        products.append(repr(task['receipt']))
        command = shlex.join([sys.executable, '-m', 'nyx_pipeline.nyx_task', str(root / 'plan.json'), task['id']])
        command = command.replace('{', '{{').replace('}', '}}')
        lines.extend([f"rule {task['key']}:", '    input:', f'        {dependencies!r}', '    output:',
                      '        ' + ',\n        '.join(products), f"    threads: {task['resources']['threads']}",
                      f"    resources: mem_mb={task['resources']['mem_mb']}", '    shell:', f'        {command!r}', ''])

    (root / 'Snakefile').write_text('\n'.join(lines), encoding = 'utf-8')

    return plan

########################################################################################################################
