# -*- coding: utf-8 -*-
########################################################################################################################

import datetime
import logging
import os
import shutil
import signal
import subprocess
import sys
import threading

import psutil

########################################################################################################################

import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_builtin as builtin
import nyx_pipeline.nyx_environment as environment
import nyx_pipeline.nyx_graph as graph_utils
import nyx_pipeline.nyx_task as task

########################################################################################################################

ACTIVE = ('PREPARING', 'RUNNING', 'CANCELLING')
TERMINAL = ('SUCCEEDED', 'FAILED', 'CANCELLED', 'INTERRUPTED')

########################################################################################################################

def process_alive(identity: dict) -> bool:
    """Verify a worker PID against its recorded process and boot identity."""

    try:

        process = psutil.Process(identity['pid'])

        return (identity['boot_time'] == psutil.boot_time() and
                abs(process.create_time() - identity['created_at']) < 0.01 and
                process.status() != psutil.STATUS_ZOMBIE)

    except (psutil.Error, KeyError, TypeError):

        return False

########################################################################################################################

def scheduled_time(value) -> str | None:
    """Validate an optional future execution time and normalize it to UTC."""

    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError('Scheduled time must be an ISO 8601 date with a time zone')

    try:

        date = datetime.datetime.fromisoformat(value)

        if date.tzinfo is None or date.utcoffset() is None:
            raise ValueError('Missing time zone')

        date = date.astimezone(datetime.timezone.utc)

    except (ValueError, OverflowError) as exception:

        raise ValueError('Scheduled time must be an ISO 8601 date with a time zone') from exception

    if date <= datetime.datetime.now(datetime.timezone.utc):
        raise ValueError('Scheduled time must be in the future')

    return date.isoformat()

########################################################################################################################

class ExecutionManager:
    """Persistent run queue and local Snakemake worker supervision."""

    ####################################################################################################################

    def __init__(self, config, database, storage_manager):
        """Initialize shared scheduling state."""

        self.config = config
        self.database = database
        self.storage = storage_manager
        self.lock = threading.RLock()
        self.processes = {}
        self.stop = threading.Event()
        self.thread = None

    ####################################################################################################################

    def start(self) -> None:
        """Start the single scheduling thread."""

        self.thread = threading.Thread(target = self.loop, name = 'scheduler', daemon = True)
        self.thread.start()

    ####################################################################################################################

    def close(self) -> None:
        """Stop scheduling without killing durable workers."""

        self.stop.set()

        if self.thread is not None:
            self.thread.join()

    ####################################################################################################################

    def loop(self) -> None:
        """Reconcile completed workers and admit queued runs periodically."""

        while not self.stop.is_set():

            try:
                self.tick()

            except Exception:
                logging.exception('Scheduler iteration failed')

            self.stop.wait(0.5)

    ####################################################################################################################

    def submit(self, version: dict, request: dict) -> dict:
        """Freeze a pipeline version and enqueue a new run."""

        ################################################################################################################
        # VALIDATE RUN REQUEST                                                                                         #
        ################################################################################################################

        graph_utils.check_version(version)

        request = dict(request)
        schedule = scheduled_time(request.get('scheduled_at'))

        if schedule is not None:
            request['scheduled_at'] = schedule

        # Validate before creating a workspace or persisting a request.
        environment.resolve(request.get('environment', {}))

        resources = dict(request.get('resources') or dict(threads = self.config.threads, mem_mb = self.config.mem_mb))

        if (set(resources) != {'threads', 'mem_mb'} or
                any(type(value) is not int or value < 1 for value in resources.values())):
            raise ValueError('Invalid resource budget')

        if resources['threads'] > self.config.threads or resources['mem_mb'] > self.config.mem_mb:
            raise ValueError('Requested resources exceed server capacity')

        if request.get('failure_policy', 'fail_fast') not in ('fail_fast', 'keep_going'):
            raise ValueError('Invalid failure policy')

        targets = request.get('targets') or list(version['expanded']['outputs'])

        if not isinstance(targets, list) or not targets or set(targets) - set(version['expanded']['outputs']):
            raise ValueError('Invalid requested targets')

        if any(task['installation_id'] == builtin.END for task in version['expanded']['tasks'].values()):
            targets = list(version['expanded']['outputs'])

        ################################################################################################################
        # CREATE RUN WORKSPACE                                                                                         #
        ################################################################################################################

        run_id = common.new_id()
        root = self.storage.root / run_id
        root.mkdir()
        run = dict(
            id = run_id,
            pipeline_id = version['pipeline_id'],
            version = version['version'],
            version_id = version['id'],
            state = 'SCHEDULED' if schedule is not None else 'QUEUED',
            scheduled_at = schedule,
            attempt = 1,
            resources = resources,
            priority = int(request.get('priority', 0)),
            request = request,
            targets = targets,
            error = None,
        )
        common.write_json(root / 'pipeline.json', version)
        common.write_json(root / 'dependency-lock.json', version['lock'])
        common.write_json(root / 'request.json', request)

        try:

            ############################################################################################################
            # SNAPSHOT INPUTS                                                                                          #
            ############################################################################################################

            inputs = self.storage.bind_inputs(root, version['expanded']['inputs'], request.get('inputs', {}))
            common.write_json(root / 'inputs.json', inputs)

        except BaseException:

            shutil.rmtree(root, ignore_errors = True)
            raise

        with self.lock:

            ############################################################################################################
            # PERSIST QUEUED RUN                                                                                       #
            ############################################################################################################

            run = self.database.publish('runs', [(run, version['expanded']['installations'])])[0]

        return run

    ####################################################################################################################

    def resources(self) -> dict:
        """Report total and unreserved local resources."""

        active = [run for run in self.database.list('runs') if run['state'] in ACTIVE]

        return dict(
            threads = self.config.threads,
            mem_mb = self.config.mem_mb,
            threads_free = self.config.threads - sum(run['resources']['threads'] for run in active),
            mem_mb_free = self.config.mem_mb - sum(run['resources']['mem_mb'] for run in active),
            active = len(active),
            max_runs = self.config.max_runs,
        )

    ####################################################################################################################

    def tick(self) -> None:
        """Reconcile receipts and schedule pending runs without oversubscription."""

        with self.lock:

            ############################################################################################################
            # RECONCILE ACTIVE RUNS                                                                                    #
            ############################################################################################################

            runs = self.database.list('runs')

            for run in runs:

                if run['state'] in ACTIVE:
                    self.reconcile(run)

            ############################################################################################################
            # RELEASE SCHEDULED RUNS                                                                                  #
            ############################################################################################################

            now = datetime.datetime.now(datetime.timezone.utc)

            for index, run in enumerate(runs):

                if run['state'] == 'SCHEDULED' and datetime.datetime.fromisoformat(run['scheduled_at']) <= now:
                    runs[index] = self.database.update('runs', run['id'], state = 'QUEUED')

            ############################################################################################################
            # ADMIT QUEUED RUNS                                                                                        #
            ############################################################################################################

            capacity = self.resources()
            queued = sorted((run for run in runs if run['state'] == 'QUEUED'),
                            key = lambda run: (-run['priority'], run['created_at']))

            for run in queued:

                if capacity['active'] >= self.config.max_runs:
                    break

                resources = run['resources']

                if resources['threads'] > capacity['threads_free'] or resources['mem_mb'] > capacity['mem_mb_free']:
                    continue

                self.launch(run)
                capacity = self.resources()

    ####################################################################################################################

    def launch(self, run: dict) -> None:
        """Start a durable worker in a dedicated process session."""

        root = self.storage.root / run['id']
        attempt = root / 'logs' / f"run-{run['attempt']:04d}"

        try:

            attempt.mkdir(parents = True, exist_ok = True)
            started_at = common.timestamp()
            run = self.database.update('runs', run['id'], state = 'PREPARING',
                                       started_at = run.get('started_at') or started_at,
                                       attempt_started_at = started_at)

            ############################################################################################################
            # CONFIGURE WORKER                                                                                         #
            ############################################################################################################

            settings = dict(
                snakemake = self.config.snakemake,
                sandbox = None if self.config.development else self.config.sandbox,
                allow_network = self.config.allow_network,
                dataset_roots = [str(path) for path in self.config.dataset_roots],
            )
            common.write_json(root / 'worker.json', dict(run = run, settings = settings))

            ############################################################################################################
            # START WORKER PROCESS                                                                                     #
            ############################################################################################################

            with (attempt / 'worker.log').open('ab') as stream:

                process = subprocess.Popen([sys.executable, '-m', 'nyx_pipeline.nyx_worker', str(root)],
                                           stdout = stream, stderr = stream, start_new_session = True)

            self.processes[run['id']] = process

            ############################################################################################################
            # RECORD PROCESS IDENTITY                                                                                  #
            ############################################################################################################

            try:

                identity = dict(pid = process.pid, created_at = psutil.Process(process.pid).create_time(),
                                boot_time = psutil.boot_time())
                self.database.update('runs', run['id'], worker = identity)

            except psutil.NoSuchProcess:

                self.reconcile(run)

        except Exception as error:

            logging.exception('Unable to launch run %s', run['id'])
            self.database.update('runs', run['id'], state = 'FAILED', error = str(error))

    ####################################################################################################################

    def reconcile(self, run: dict) -> None:
        """Refresh run state from the durable worker protocol."""

        root = self.storage.root / run['id']
        receipt = root / 'logs' / f"run-{run['attempt']:04d}" / 'state.json'
        process = self.processes.get(run['id'])

        returncode = process.poll() if process is not None else None

        if returncode is not None:
            self.processes.pop(run['id'], None)

        ################################################################################################################
        # CHECK WORKER AND RECEIPT                                                                                     #
        ################################################################################################################

        alive = process_alive(run.get('worker') or {})
        status = common.read_json(receipt) if receipt.exists() else {}

        if alive:

            if run['state'] == 'PREPARING' and status.get('state') == 'RUNNING':
                self.database.update('runs', run['id'], state = 'RUNNING')

            return

        ################################################################################################################
        # RESOLVE TERMINAL STATE                                                                                       #
        ################################################################################################################

        if run['state'] == 'CANCELLING':
            state = 'CANCELLED'
        elif status.get('state') in TERMINAL:
            state = status['state']
        else:
            state = 'INTERRUPTED'

        error = status.get('error')

        if state == 'INTERRUPTED' and error is None:
            error = 'Worker stopped before recording a final state. See worker.log.'

            if returncode is not None:
                error = f'Worker exited with status {returncode} before recording a final state. See worker.log.'

        self.database.update('runs', run['id'], state = state, error = error, worker = None)

    ####################################################################################################################

    def cancel(self, id: str) -> dict:
        """Cancel a queued run or signal a verified worker process group."""

        with self.lock:

            run = self.database.get('runs', id)

            if run['state'] in ('SCHEDULED', 'QUEUED'):
                return self.database.update('runs', id, state = 'CANCELLED')

            if run['state'] in ACTIVE:

                identity = run.get('worker') or {}

                if process_alive(identity):

                    self.database.update('runs', id, state = 'CANCELLING')
                    os.killpg(identity['pid'], signal.SIGTERM)

                return self.database.get('runs', id)

            if run['state'] == 'CANCELLED':
                return run

            raise ValueError('Run cannot be cancelled in its current state')

    ####################################################################################################################

    def resume(self, id: str, action: str) -> dict:
        """Queue another attempt without replacing immutable run inputs."""

        with self.lock:

            run = self.database.get('runs', id)
            allowed = ('FAILED',) if action == 'retry' else ('CANCELLED', 'INTERRUPTED')

            if run['state'] not in allowed:
                raise ValueError('Run cannot be resumed in its current state')

            graph_utils.check_version(common.read_json(self.storage.root / id / 'pipeline.json'))

            return self.database.update('runs', id, state = 'QUEUED', attempt = run['attempt'] + 1,
                                        error = None, worker = None)

    ####################################################################################################################

    def force(self, id: str, nodes: list[str]) -> dict:
        """Invalidate selected tasks and all affected downstream receipts."""

        with self.lock:

            run = self.database.get('runs', id)

            if run['state'] not in TERMINAL:
                raise ValueError('Run is active')

            root = self.storage.root / id
            graph_utils.check_version(common.read_json(root / 'pipeline.json'))
            plan = common.read_json(root / 'plan.json')

            ############################################################################################################
            # SELECT TASKS                                                                                             #
            ############################################################################################################

            selected = {
                name for name in plan['tasks']
                if name in nodes
            }

            if not selected:
                raise ValueError('No matching task')

            ############################################################################################################
            # INCLUDE DOWNSTREAM TASKS                                                                                 #
            ############################################################################################################

            for name, item in plan['tasks'].items():

                if graph_utils.parent_tasks(item) & selected:
                    selected.add(name)

            ############################################################################################################
            # INVALIDATE AND REQUEUE                                                                                   #
            ############################################################################################################

            for name in selected:
                task.invalidate(plan['tasks'][name])

            return self.database.update('runs', id, state = 'QUEUED', attempt = run['attempt'] + 1,
                                        error = None, worker = None)

    ####################################################################################################################

    def tasks(self, id: str) -> list[dict]:
        """Read logical task states and historical attempt receipts."""

        run = self.database.get('runs', id)
        root = self.storage.root / id

        if not (root / 'plan.json').exists():
            return []

        result = []

        for name, item in common.read_json(root / 'plan.json')['tasks'].items():

            ############################################################################################################
            # READ ATTEMPT HISTORY                                                                                     #
            ############################################################################################################

            attempts = [
                common.read_json(path)
                for path in sorted((root / 'logs' / 'tasks' / item['key']).glob('*/state.json'))
            ]
            attempts.sort(key = lambda value: value.get('completed_at', value.get('started_at', '')))
            state = attempts[-1]['state'] if attempts else 'PENDING'

            ############################################################################################################
            # RECONCILE TASK STATE                                                                                     #
            ############################################################################################################

            if task.check_receipt(item, verify_content = False):
                state = 'SUCCEEDED'
            elif run['state'] in TERMINAL and state == 'RUNNING':
                state = 'CANCELLED' if run['state'] == 'CANCELLED' else 'INTERRUPTED'
            elif run['state'] in TERMINAL and state == 'PENDING':
                state = 'SKIPPED'
            elif state == 'SUCCEEDED':
                state = 'SKIPPED' if run['state'] in TERMINAL else 'PENDING'

            result.append(dict(id = name, pf = item['pf'], state = state, attempts = attempts))

        return result

########################################################################################################################
