# -*- coding: utf-8 -*-
########################################################################################################################

import logging
import pathlib
import subprocess
import sys

########################################################################################################################

import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_compiler as compiler
import nyx_pipeline.nyx_environment as environment
import nyx_pipeline.nyx_graph as graph_utils
import nyx_pipeline.nyx_storage as storage
import nyx_pipeline.nyx_task as task

########################################################################################################################

def prepare(root: pathlib.Path, version: dict, run: dict, settings: dict) -> dict:
    """Bind previously frozen inputs and recover incomplete task products."""

    ####################################################################################################################
    # LOAD OR COMPILE WORKFLOW                                                                                         #
    ####################################################################################################################

    graph_utils.check_version(version)

    plan_path = root / 'plan.json'

    if not plan_path.exists():

        inputs = common.read_json(root / 'inputs.json')
        storage.StorageManager.check_inputs(inputs)
        plan = compiler.compile_workflow(
            root,
            environment.with_defaults(version['expanded'], run['request'].get('environment', {})),
            inputs,
            run['targets'],
            run['resources'],
            sandbox = settings.get('sandbox'),
            allow_network = settings.get('allow_network', False),
            dataset_roots = settings.get('dataset_roots', []),
        )

    else:

        plan = common.read_json(plan_path)
        storage.StorageManager.check_inputs(plan['inputs'])

        if plan.get('dataset_roots', []) != settings.get('dataset_roots', []):
            raise RuntimeError('Run source directory policy changed; submit a new run')

        if any(item.get('sandbox') != settings.get('sandbox') for item in plan['tasks'].values()):
            raise RuntimeError('Run sandbox policy changed; submit a new run')

    ####################################################################################################################
    # INVALIDATE INCOMPLETE TASKS                                                                                      #
    ####################################################################################################################

    invalid = set()

    for name, item in plan['tasks'].items():

        if not task.check_receipt(item) or graph_utils.parent_tasks(item) & invalid:

            invalid.add(name)
            task.invalidate(item)

    ####################################################################################################################
    # VALIDATE ENVIRONMENT BEFORE STARTING THE WORKFLOW                                                                #
    ####################################################################################################################

    for item in plan['tasks'].values():

        if not task.check_receipt(item):
            environment.resolve(item.get('environment', {}))

    return plan

########################################################################################################################

def execute(root: pathlib.Path) -> int:
    """Perform dry-run validation followed by a real Snakemake invocation."""

    ####################################################################################################################
    # LOAD RUN CONFIGURATION                                                                                           #
    ####################################################################################################################

    data = common.read_json(root / 'worker.json')
    run = data['run']
    settings = data['settings']
    version = common.read_json(root / 'pipeline.json')
    logs = root / 'logs' / f"run-{run['attempt']:04d}"
    state = logs / 'state.json'
    common.write_json(state, dict(state = 'PREPARING', timestamp = common.timestamp()))

    phase = 'Preparing workflow'

    try:

        ################################################################################################################
        # PREPARE WORKFLOW AND COMMAND                                                                                 #
        ################################################################################################################

        plan = prepare(root, version, run, settings)
        command = [settings['snakemake'], '--snakefile', str(root / 'Snakefile'), '--directory', str(root),
                   '--cores', str(run['resources']['threads']), '--resources', f"mem_mb={run['resources']['mem_mb']}",
                   '--rerun-incomplete', '--nolock']

        if run['request'].get('failure_policy') == 'keep_going':
            command.append('--keep-going')

        ################################################################################################################
        # VALIDATE AND EXECUTE WORKFLOW                                                                                #
        ################################################################################################################

        with (logs / 'snakemake.log').open('ab') as stream:

            phase = 'Snakemake dry run'
            stream.write(b'=== Snakemake dry run ===\n')
            stream.flush()
            subprocess.run([*command, '--dry-run'], check = True, stdout = stream, stderr = stream, cwd = root)

            phase = 'Snakemake execution'
            common.write_json(state, dict(state = 'RUNNING', timestamp = common.timestamp()))
            stream.write(b'=== Snakemake execution ===\n')
            stream.flush()
            subprocess.run(command, check = True, stdout = stream, stderr = stream, cwd = root)

        ################################################################################################################
        # VERIFY AND PUBLISH RESULTS                                                                                   #
        ################################################################################################################

        phase = 'Verifying workflow products'

        if not all(task.check_receipt(item) for item in plan['tasks'].values()):
            raise RuntimeError('Missing or invalid completion receipts')

        common.write_json(root / 'results.json', plan['outputs'])
        common.write_json(state, dict(state = 'SUCCEEDED', timestamp = common.timestamp()))

        return 0

    except Exception as error:

        message = f'{phase}: {error}'

        if isinstance(error, subprocess.CalledProcessError):
            message = f'{phase} failed (exit code {error.returncode}). See snakemake.log.'

        logging.exception('%s', phase)
        common.write_json(state, dict(state = 'FAILED', error = message, timestamp = common.timestamp()))

        return 1

########################################################################################################################

def main() -> None:
    """Launch one durable run worker."""

    sys.exit(execute(pathlib.Path(sys.argv[1])))

########################################################################################################################

if __name__ == '__main__':

    main()

########################################################################################################################
