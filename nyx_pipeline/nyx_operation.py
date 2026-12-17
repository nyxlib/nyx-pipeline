# -*- coding: utf-8 -*-
########################################################################################################################

import concurrent.futures
import threading

########################################################################################################################

import nyx_pipeline.nyx_common as common

########################################################################################################################

class OperationManager:
    """Serialize administrative operations and persist their outcomes."""

    ####################################################################################################################

    def __init__(self, database, root):
        """Recover interrupted administrative operations and open a worker pool."""

        self.database = database
        self.root = root / 'operations'
        self.root.mkdir(parents = True, exist_ok = True)
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers = 1, thread_name_prefix = 'operation')
        self.lock = threading.RLock()
        self.futures = {}

        for operation in database.list('operations'):

            if operation['state'] in ('QUEUED', 'RUNNING'):
                database.update('operations', operation['id'], state = 'FAILED', error = 'Server interrupted operation')

    ####################################################################################################################

    def submit(self, kind, target, callback, *args) -> dict:
        """Create a persistent operation and schedule its callback."""

        with self.lock:

            record = self.database.put('operations', dict(id = common.new_id(), kind = kind, target = target,
                                                          state = 'QUEUED', error = None), create = True)
            self.futures[record['id']] = self.executor.submit(self.execute, record['id'], callback, args)

        return record

    ####################################################################################################################

    def execute(self, id, callback, args) -> None:
        """Capture administrative success or failure in SQLite and an operation log."""

        self.database.update('operations', id, state = 'RUNNING')
        log = self.root / f'{id}.log'

        try:

            result = callback(*args)
            log.write_text(f'{common.timestamp()} INFO Completed\n', encoding = 'utf-8')
            self.database.update('operations', id, state = 'READY', result = result)

        except Exception as error:

            log.write_text(f'{common.timestamp()} ERROR {error}\n', encoding = 'utf-8')
            self.database.update('operations', id, state = 'FAILED', error = str(error))

        finally:

            with self.lock:
                self.futures.pop(id, None)

    ####################################################################################################################

    def cancel(self, id: str) -> dict:
        """Cancel an operation that has not started yet."""

        with self.lock:

            operation = self.database.get('operations', id)
            future = self.futures.get(id)

            if operation['state'] == 'CANCELLED':
                return operation

            if future is None or not future.cancel():
                raise ValueError('Only queued administrative operations can be cancelled')

            self.futures.pop(id, None)

            return self.database.update('operations', id, state = 'CANCELLED')

    ####################################################################################################################

    def close(self) -> None:
        """Finish active administrative work and close the pool."""

        self.executor.shutdown(wait = True)

########################################################################################################################
