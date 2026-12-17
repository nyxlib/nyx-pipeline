# -*- coding: utf-8 -*-
########################################################################################################################

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

########################################################################################################################

import nyx_pipeline.nyx_builtin as builtin
import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_environment as environment
import nyx_pipeline.nyx_graph as graph_utils
import nyx_pipeline.nyx_sandbox as sandbox
import nyx_pipeline.nyx_storage as storage
import nyx_pipeline_pf as pf
import nyx_pipeline_pf.nyx_slot as slots

########################################################################################################################

def check_receipt(task: dict, verify_content: bool = True) -> bool:
    """Check a completion receipt; optionally verify full scientific product contents."""

    try:

        ################################################################################################################
        # LOAD COMPLETION RECEIPT                                                                                      #
        ################################################################################################################

        receipt = common.read_json(pathlib.Path(task['receipt']))

        if receipt['state'] != 'SUCCEEDED' or receipt['task_id'] != task['id']:
            return False

        ################################################################################################################
        # VERIFY DECLARED PRODUCTS                                                                                     #
        ################################################################################################################

        if set(receipt['outputs']) != set(task['paths']):
            return False

        for name, path in task['paths'].items():

            path = pathlib.Path(path)

            if path.is_symlink():
                return False

            if not path.is_dir():
                return False

            if not verify_content:
                continue

            pf.check_path(path, pf.Slot.model_validate(task['outputs'][name]),
                          allow_references = task.get('installation_id') in builtin.REFERENCE)

            if storage.fingerprint(path) != receipt['outputs'][name]:
                return False

        return True

    except (OSError, ValueError, KeyError, TypeError):

        return False

########################################################################################################################

def reference_inputs(plan: dict, task: dict) -> tuple[list[str], list[str]]:
    """Authorize native reference collections and their original read-only files."""

    roots = [pathlib.Path(path).resolve() for path in plan.get('dataset_roots', [])]
    names = []
    paths = set()

    ####################################################################################################################
    # VALIDATE NATIVE REFERENCE COLLECTIONS                                                                            #
    ####################################################################################################################

    for name, binding in task['inputs'].items():

        if binding is None or binding[0] != 'task':
            continue

        parent = plan['tasks'][binding[1]]

        if parent['installation_id'] not in builtin.REFERENCE:
            continue

        collection = pathlib.Path(task['bindings'][name])
        members = slots.read_collection(collection, allow_references = True)

        for member in members:

            path = pathlib.Path(member)

            if not path.is_absolute():
                continue

            if not any(path.is_relative_to(root) for root in roots):
                raise ValueError(f'File Glob reference is outside configured dataset_roots: {path}')

            if path.resolve(strict = True) != path or any(item.is_symlink() for item in (path, *path.parents)):
                raise ValueError(f'Invalid File Glob reference: {path}')

            if not path.is_file():
                raise ValueError(f'Missing File Glob reference: {path}')

            paths.add(str(path))

        if common.read_json(collection / 'manifest.json')['schema_version'] == 2:

            if not check_receipt(parent):
                raise ValueError('Native reference manifest failed integrity verification')

            names.append(name)

    return names, sorted(paths)

########################################################################################################################

def invalidate(task: dict) -> None:
    """Remove invalid payloads while retaining historical attempt logs."""

    pathlib.Path(task['receipt']).unlink(missing_ok = True)

    if 'attempts' not in task:

        # Preserve the cleanup semantics of existing execution plans.
        directory = pathlib.Path(task['directory']) / 'outputs'
        shutil.rmtree(directory, ignore_errors = True)

    else:

        for value in task['paths'].values():

            path = pathlib.Path(value)

            if path.is_symlink() or not path.is_dir():
                path.unlink(missing_ok = True)
            else:
                shutil.rmtree(path)

########################################################################################################################

def execute(plan_path: pathlib.Path, task_id: str) -> int:
    """Run one PF with staging, separate logs and verified completion receipt."""

    ####################################################################################################################
    # PREPARE PRIVATE ATTEMPT                                                                                          #
    ####################################################################################################################

    plan = common.read_json(plan_path)
    task = plan['tasks'][task_id]
    root = pathlib.Path(plan['root'])

    directory = pathlib.Path(task['directory'])
    attempt = common.new_id()
    attempts = pathlib.Path(task.get('attempts', directory / 'attempts'))
    workdir = attempts / attempt / 'work'
    workdir.mkdir(parents = True)

    logs = root / 'logs' / 'tasks' / task['key'] / attempt
    logs.mkdir(parents = True)

    staging = workdir.parent / 'staging'
    staging.mkdir()

    outputs = {}
    receipt = pathlib.Path(task['receipt'])
    state = logs / 'state.json'
    receipt.unlink(missing_ok = True)

    ####################################################################################################################
    # PREPARE OUTPUT PATHS                                                                                             #
    ####################################################################################################################

    for name, path in task['paths'].items():

        destination = staging / name / pathlib.Path(path).name
        destination.parent.mkdir()
        outputs[name] = str(destination)

    ####################################################################################################################
    # WRITE TASK CONFIGURATION                                                                                         #
    ####################################################################################################################

    config = dict(
        schema_version = 1,
        run_id = root.name,
        task_id = task_id,
        pf = task['pf'],
        attempt = attempt,
        installation_id = task['installation_id'],
        parameters = task['parameters'],
        inputs = task['bindings'],
        outputs = outputs,
        events = str(logs / 'events.jsonl'),
    )

    config_path = workdir.parent / 'config.json'
    common.write_json(config_path, config)
    status = dict(task_id = task_id, attempt = attempt, state = 'RUNNING', started_at = common.timestamp())
    common.write_json(state, status)

    ####################################################################################################################
    # BUILD COMMAND AND THREAD ENVIRONMENT                                                                             #
    ####################################################################################################################

    threads = task['resources']['threads']
    command = [task['interpreter'], task['entry'], '--workdir', str(workdir), '--config', str(config_path),
               '--logfile', str(logs / 'pf.log'), '--threads', str(threads)]
    env = dict(os.environ)

    for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
                'NUMBA_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        env[key] = str(threads)

    code = 1
    error = None

    try:

        ################################################################################################################
        # EXECUTE PROCESS                                                                                              #
        ################################################################################################################

        for parent in sorted(graph_utils.parent_tasks(task)):

            path = pathlib.Path(plan['tasks'][parent]['receipt'])

            if not path.is_file():
                raise RuntimeError(f'Parent task has not completed successfully: {parent}')

            result = common.read_json(path)

            if result.get('state') != 'SUCCEEDED' or result.get('task_id') != parent:
                raise RuntimeError(f'Invalid parent completion receipt: {parent}')

        if task['installation_id'] == builtin.GLOB:

            with (logs / 'pf.log').open('a', encoding = 'utf-8', buffering = 1) as stream:

                ########################################################################################################

                def report(message):
                    """Write a live native PF log message."""

                    stream.write(f'{common.timestamp()} INFO {message}\n')
                    common.write_json(state, dict(status, message = message))

                ########################################################################################################

                protected_root = root.parent.parent if root.parent.name == 'runs' else root

                builtin.collect(task['parameters'], pathlib.Path(outputs['files']), plan.get('dataset_roots', []),
                                report = report, protected_root = protected_root)

            common.write_json(state, dict(status, message = 'Verifying collected files'))
            code = 0

        elif task['installation_id'] == builtin.END:

            builtin.finish(task['bindings'], pathlib.Path(outputs['completion']), root)
            code = 0

        elif task['installation_id'] in builtin.NATIVE:

            names, _ = reference_inputs(plan, task)

            for name, declaration in task['input_slots'].items():

                pf.check_path(pathlib.Path(task['bindings'][name]), pf.Slot.model_validate(declaration),
                              allow_references = name in names)

            builtin.execute(task, outputs)
            code = 0

        else:

            names, references = reference_inputs(plan, task)

            for name, declaration in task.get('input_slots', {}).items():

                path = task['bindings'].get(name)
                input_slot = pf.Slot.model_validate(declaration)

                if path is not None:
                    pf.check_path(pathlib.Path(path), input_slot, allow_references = name in names)
                elif input_slot.required:
                    raise ValueError(f'Missing required input: {name}')

            config['reference_inputs'] = names
            common.write_json(config_path, config)

            bindings = environment.resolve(task.get('environment', {}))

            with tempfile.TemporaryFile() as arguments:

                pass_fds = ()

                if task.get('sandbox'):

                    command = sandbox.command_for_task(command, task, workdir, config_path, staging, logs,
                                                       env, bindings, arguments, references = references)
                    pass_fds = (arguments.fileno(),)

                else:

                    env.update(bindings)

                with (logs / 'stdout.log').open('wb') as stdout, (logs / 'stderr.log').open('wb') as stderr:

                    code = subprocess.call(command, cwd = workdir, env = env, stdout = stdout, stderr = stderr,
                                           pass_fds = pass_fds)

        if code:
            raise RuntimeError(f'PF exited with status {code}')

        ################################################################################################################
        # VALIDATE STAGED PRODUCTS                                                                                     #
        ################################################################################################################

        hashes = {}

        for name, path in outputs.items():

            source = pathlib.Path(path)
            pf.check_path(source, pf.Slot.model_validate(task['outputs'][name]),
                          allow_references = task.get('installation_id') in builtin.REFERENCE)
            hashes[name] = storage.fingerprint(source)

        ################################################################################################################
        # PUBLISH ONLY AFTER EVERY OUTPUT PASSES VALIDATION                                                            #
        ################################################################################################################

        for name, path in task['paths'].items():

            destination = pathlib.Path(path)
            destination.parent.mkdir(parents = True, exist_ok = True)

            if destination.is_dir():
                shutil.rmtree(destination)
            else:
                destination.unlink(missing_ok = True)

            pathlib.Path(outputs[name]).replace(destination)

        ################################################################################################################
        # RECORD COMPLETION                                                                                            #
        ################################################################################################################

        common.write_json(receipt, dict(task_id = task_id, attempt = attempt, state = 'SUCCEEDED', outputs = hashes,
                                        completed_at = common.timestamp()))
        code = 0

    except Exception as exception:

        code = code or 1
        error = str(exception)
        invalidate(task)

    finally:

        if task['installation_id'] in builtin.NATIVE:
            message = error or 'Completed successfully'
            with (logs / 'pf.log').open('a', encoding = 'utf-8') as stream:

                stream.write(f'{common.timestamp()} {message}\n')

        common.write_json(state, dict(status, state = 'FAILED' if code else 'SUCCEEDED',
                                      exit_code = code, error = error, completed_at = common.timestamp()))

    return code if code >= 0 else 128 - code

########################################################################################################################

def main() -> None:
    """Execute a compiled task from the command line."""

    parser = argparse.ArgumentParser()
    parser.add_argument('plan', type = pathlib.Path)
    parser.add_argument('task_id')
    args = parser.parse_args()

    sys.exit(execute(args.plan, args.task_id))

########################################################################################################################

if __name__ == '__main__':

    main()

########################################################################################################################
