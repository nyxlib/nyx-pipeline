# -*- coding: utf-8 -*-
########################################################################################################################

from __future__ import annotations

import contextlib
import json
import pathlib
import sqlite3
import threading

########################################################################################################################

import nyx_pipeline.nyx_common as common

########################################################################################################################

TABLES = ('catalogs', 'repositories', 'installations', 'operations', 'pipelines', 'pipeline_versions',
          'datasets', 'runs', 'requests')

########################################################################################################################

class Database:
    """Thread-safe metadata store with short SQLite transactions."""

    ####################################################################################################################

    def __init__(self, path: pathlib.Path):
        """Initialize schema version one on a local filesystem."""

        path.parent.mkdir(parents = True, exist_ok = True)
        self.path = path
        self.lock = threading.RLock()

        with self.transaction() as connection:

            ############################################################################################################
            # INITIALIZE SCHEMA VERSION                                                                                #
            ############################################################################################################

            connection.execute('CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)')
            connection.execute('INSERT INTO schema_version SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM schema_version)')

            ############################################################################################################
            # CREATE RECORD TABLES                                                                                     #
            ############################################################################################################

            for table in TABLES:

                connection.execute(f'''CREATE TABLE IF NOT EXISTS {table} (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    data TEXT NOT NULL CHECK (json_valid(data))
                )''')

            ############################################################################################################
            # CREATE RETENTION REFERENCES                                                                              #
            ############################################################################################################

            connection.execute('''CREATE TABLE IF NOT EXISTS installation_references (
                owner_type TEXT NOT NULL,
                owner_id TEXT NOT NULL,
                installation_id TEXT NOT NULL REFERENCES installations(id) ON DELETE RESTRICT,
                PRIMARY KEY (owner_type, owner_id, installation_id)
            )''')

    ####################################################################################################################

    def remove_composites(self, process_alive) -> None:
        """Migrate schema one to two, removing obsolete composite metadata atomically.

        Preserve ordinary installations, workflows and runs. Affected drafts are
        restored from the latest surviving published version, or emptied. No
        filesystem products are removed. A running legacy worker blocks migration.
        """

        with self.transaction() as connection:

            if connection.execute('SELECT MAX(version) FROM schema_version').fetchone()[0] >= 2:
                return

            ############################################################################################################
            # COLLECT OBSOLETE INSTALLATIONS AND THEIR DEPENDANTS                                                       #
            ############################################################################################################

            def records(table):
                """Read records inside the current migration transaction."""

                return [json.loads(row[0]) for row in connection.execute(f'SELECT data FROM {table}')]

            installations = records('installations')
            references = connection.execute('SELECT owner_type, owner_id, installation_id FROM installation_references').fetchall()
            removed = {item['id'] for item in installations if item.get('descriptor', {}).get('kind') == 'composite'}

            while True:

                dependants = {owner for table, owner, target in references if table == 'installations' and target in removed}
                dependants.update(item['id'] for item in installations if any(
                    dependency.get('installation_id') in removed for dependency in item.get('dependencies', {}).values()))

                if dependants <= removed:
                    break

                removed.update(dependants)

            ############################################################################################################
            # IDENTIFY VERSIONS AND RUNS THAT CAN NO LONGER EXECUTE                                                      #
            ############################################################################################################

            def affected(graph):
                """Identify a saved graph containing an obsolete installation."""

                return any(node.get('installation_id') in removed for node in graph.get('nodes', []))

            versions = records('pipeline_versions')
            invalid_versions = {item['id'] for item in versions if affected(item.get('graph', {})) or
                                item.get('expanded', {}).get('composites') or any(
                                    entry.get('id') in removed or entry.get('descriptor', {}).get('kind') == 'composite'
                                    for entry in item.get('lock', []))}
            invalid_versions.update(owner for table, owner, target in references
                                    if table == 'pipeline_versions' and target in removed)

            invalid_runs = {item['id'] for item in records('runs') if item.get('version_id') in invalid_versions}
            invalid_runs.update(owner for table, owner, target in references if table == 'runs' and target in removed)

            for run in records('runs'):

                if run['id'] in invalid_runs and process_alive(run.get('worker') or {}):
                    raise RuntimeError('Stop legacy composite run workers before migrating the database')

            ############################################################################################################
            # REPAIR DRAFTS AND PRESERVE PUBLISHED VERSION NUMBERING                                                     #
            ############################################################################################################

            for pipeline in records('pipelines'):

                published = [item for item in versions if item.get('pipeline_id') == pipeline['id']]
                invalid = any(item['id'] in invalid_versions for item in published)

                if invalid:
                    pipeline['version_high_water'] = max(pipeline.get('version_high_water', 0),
                                                         max(item['version'] for item in published))

                if affected(pipeline.get('draft', {})):

                    available = [item for item in published if item['id'] not in invalid_versions]
                    pipeline['draft'] = max(available, key = lambda item: item['version'])['graph'] if available else {'nodes': []}
                    pipeline['draft_revision'] += 1
                    invalid = True

                if invalid:
                    self._write_record(connection, 'pipelines', pipeline, False)

            ############################################################################################################
            # DELETE ONLY OBSOLETE RECORDS AND RETENTION REFERENCES                                                     #
            ############################################################################################################

            obsolete = {'runs': invalid_runs, 'pipeline_versions': invalid_versions, 'installations': removed}

            for table, ids in obsolete.items():

                connection.executemany('DELETE FROM installation_references WHERE owner_type = ? AND owner_id = ?',
                                       [(table, id) for id in ids])

            for table, ids in obsolete.items():

                connection.executemany(f'DELETE FROM {table} WHERE id = ?', [(id,) for id in ids])

            connection.execute('DELETE FROM schema_version')
            connection.execute('INSERT INTO schema_version VALUES (2)')

    ####################################################################################################################

    @contextlib.contextmanager
    def transaction(self):
        """Open a serialized write transaction and always release the connection."""

        with self.lock:

            connection = sqlite3.connect(self.path, timeout = 30)

            try:

                ########################################################################################################
                # CONFIGURE TRANSACTION                                                                                #
                ########################################################################################################

                connection.execute('PRAGMA foreign_keys = ON')
                connection.execute('PRAGMA journal_mode = WAL')
                connection.execute('BEGIN IMMEDIATE')

                yield connection

                connection.commit()

            except BaseException:

                connection.rollback()
                raise

            finally:

                connection.close()

    ####################################################################################################################

    def list(self, table: str) -> list[dict]:
        """List metadata records in creation order."""

        self.check_table(table)

        with self.transaction() as connection:

            rows = connection.execute(f'SELECT data FROM {table} ORDER BY created_at, id').fetchall()

        return [json.loads(row[0]) for row in rows]

    ####################################################################################################################

    def get(self, table: str, id: str) -> dict:
        """Read a record or raise KeyError."""

        self.check_table(table)

        with self.transaction() as connection:

            row = connection.execute(f'SELECT data FROM {table} WHERE id = ?', (id,)).fetchone()

        if row is None:
            raise KeyError(f'{table}: {id}')

        return json.loads(row[0])

    ####################################################################################################################

    def _write_record(self, connection: sqlite3.Connection, table: str, record: dict, create: bool) -> dict:
        """Write one record using an existing transaction and normalize its timestamps."""

        value = dict(record)
        now = common.timestamp()

        ################################################################################################################
        # PREPARE RECORD                                                                                               #
        ################################################################################################################

        value.setdefault('created_at', now)
        value['updated_at'] = now

        sql = f'INSERT INTO {table} (id, created_at, updated_at, data) VALUES (?, ?, ?, ?)'

        if not create:
            sql += ' ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at, data=excluded.data'

        ################################################################################################################
        # WRITE RECORD                                                                                                 #
        ################################################################################################################

        connection.execute(
            sql,
            (
                value['id'],
                value['created_at'],
                value['updated_at'],
                json.dumps(value, allow_nan = False)
            )
        )

        return value

    ####################################################################################################################

    def _write_references(self, connection: sqlite3.Connection, owner_type: str, owner_id: str,
                          installation_ids) -> None:
        """Write installation retention references in the caller's transaction."""

        ids = set(installation_ids)

        for id in ids:

            row = connection.execute('SELECT data FROM installations WHERE id = ?', (id,)).fetchone()

            if row is None:
                raise ValueError(f'Unknown PF installation: {id}')

            if json.loads(row[0]).get('state') == 'UNINSTALLED':
                raise ValueError(f'PF not installed: {id}')

        connection.executemany(
            'INSERT OR IGNORE INTO installation_references VALUES (?, ?, ?)',
            [(owner_type, owner_id, item) for item in ids]
        )

    ####################################################################################################################

    def put(self, table: str, value: dict, create: bool = False) -> dict:
        """Insert or replace a metadata record; create=True forbids replacement."""

        self.check_table(table)

        with self.transaction() as connection:

            return self._write_record(connection, table, value, create)

    ####################################################################################################################

    def publish(self, table: str, records: list[tuple[dict, list[str]]], reactivate: bool = False) -> list[dict]:
        """Publish new records and their retention references in one transaction.

        Records are ordered so that dependencies are inserted before consumers.
        Either the entire set becomes visible, or none of it does.
        """

        self.check_table(table)

        result = []

        with self.transaction() as connection:

            for record, references in records:

                create = True

                if reactivate and table == 'installations':
                    row = connection.execute('SELECT data FROM installations WHERE id = ?', (record['id'],)).fetchone()

                    if row is not None:
                        previous = json.loads(row[0])

                        if previous['state'] != 'UNINSTALLED':
                            raise ValueError('Installation is already active')

                        record = dict(record, created_at = previous['created_at'])
                        create = False

                value = self._write_record(connection, table, record, create = create)

                self._write_references(connection, table, value['id'], references)

                result.append(value)

        return result

    ####################################################################################################################

    def update(self, table: str, id: str, **fields) -> dict:
        """Update selected fields under the metadata lock."""

        with self.lock:

            value = self.get(table, id)
            value.update(fields)

            return self.put(table, value)

    ####################################################################################################################

    def delete(self, table: str, id: str) -> None:
        """Delete an existing unreferenced record."""

        self.check_table(table)

        with self.transaction() as connection:

            if table == 'installations' and connection.execute(
                    'SELECT 1 FROM installation_references WHERE installation_id = ? LIMIT 1', (id,)).fetchone():
                raise RuntimeError('Installation is retained by a workflow, run or dependency; uninstall it instead')

            connection.execute('DELETE FROM installation_references WHERE owner_type = ? AND owner_id = ?', (table, id))
            cursor = connection.execute(f'DELETE FROM {table} WHERE id = ?', (id,))

            if cursor.rowcount == 0:
                raise KeyError(id)

    ####################################################################################################################

    def delete_pipeline_version(self, pipeline_id: str, version: int) -> None:
        """Remove a version and its references atomically, retaining its sequence number."""

        with self.transaction() as connection:

            id = f'{pipeline_id}.{version}'
            row = connection.execute('SELECT data FROM pipeline_versions WHERE id = ?', (id,)).fetchone()

            if row is None:
                raise KeyError(id)

            ############################################################################################################
            # PROTECT EXECUTION HISTORY                                                                                #
            ############################################################################################################

            if connection.execute("""SELECT 1 FROM runs WHERE json_extract(data, '$.version_id') = ?
                                  OR (json_extract(data, '$.pipeline_id') = ? AND json_extract(data, '$.version') = ?)
                                  LIMIT 1""", (id, pipeline_id, version)).fetchone():
                raise RuntimeError('This version is referenced by an execution')

            ############################################################################################################
            # RETAIN VERSION NUMBER AND REMOVE REFERENCES                                                              #
            ############################################################################################################

            row = connection.execute('SELECT data FROM pipelines WHERE id = ?', (pipeline_id,)).fetchone()

            if row is None:
                raise KeyError(pipeline_id)

            pipeline = json.loads(row[0])
            pipeline['version_high_water'] = max(pipeline.get('version_high_water', 0), version)

            self._write_record(connection, 'pipelines', pipeline, create = False)

            connection.execute('DELETE FROM installation_references WHERE owner_type = ? AND owner_id = ?',
                               ('pipeline_versions', id))
            connection.execute('DELETE FROM pipeline_versions WHERE id = ?', (id,))

    ####################################################################################################################

    def uninstall(self, id: str) -> list[dict]:
        """Retire a PF and its reverse dependency closure without deleting retained identities."""

        with self.transaction() as connection:

            records = {record['id']: record for record in
                       (json.loads(row[0]) for row in connection.execute('SELECT data FROM installations'))}

            if id not in records:
                raise KeyError(id)

            ############################################################################################################
            # COLLECT DEPENDENT INSTALLATIONS                                                                          #
            ############################################################################################################

            affected = {id}
            pending = [id]

            while pending:

                target = pending.pop()
                rows = connection.execute("SELECT owner_id FROM installation_references WHERE owner_type = 'installations' "
                                          'AND installation_id = ?', (target,))

                owners = {owner for owner, in rows}
                owners.update(owner for owner, record in records.items() if any(
                    dependency.get('installation_id') == target for dependency in record.get('dependencies', {}).values()))

                for owner in owners:

                    if owner in records and owner not in affected:
                        affected.add(owner)
                        pending.append(owner)

            ############################################################################################################
            # RETIRE ALL AFFECTED INSTALLATIONS ATOMICALLY                                                              #
            ############################################################################################################

            result = []

            for target in sorted(affected):

                record = records[target]
                record['state'] = 'UNINSTALLED'
                result.append(self._write_record(connection, 'installations', record, False))

            return result

    ####################################################################################################################

    def retained_installations(self) -> set[str]:
        """Return the dependency closure protected by saved versions, runs or active PFs."""

        with self.transaction() as connection:

            records = {record['id']: record for record in
                       (json.loads(row[0]) for row in connection.execute('SELECT data FROM installations'))}
            references = connection.execute('SELECT owner_type, owner_id, installation_id FROM installation_references').fetchall()
            dependencies = {}
            retained = set()

            for owner_type, owner, target in references:

                if owner_type == 'installations':
                    dependencies.setdefault(owner, set()).add(target)
                else:
                    retained.add(target)

            for id, record in records.items():
                dependencies.setdefault(id, set()).update(item['installation_id'] for item in record.get('dependencies', {}).values())

            pending = list(retained | {id for id, record in records.items() if record.get('state') == 'READY'})

            while pending:

                for target in dependencies.get(pending.pop(), ()):

                    if target not in retained:
                        retained.add(target)
                        pending.append(target)

            return retained

    ####################################################################################################################

    def reference(self, owner_type: str, owner_id: str, installation_ids) -> None:
        """Record installation retention references."""

        with self.transaction() as connection:

            self._write_references(connection, owner_type, owner_id, installation_ids)

    ####################################################################################################################

    def backup(self, path: pathlib.Path) -> None:
        """Create a consistent SQLite online backup."""

        with self.lock, contextlib.closing(sqlite3.connect(self.path)) as source:

            with contextlib.closing(sqlite3.connect(path)) as target:
                source.backup(target)

    ####################################################################################################################

    @staticmethod
    def check_table(table: str) -> None:
        """Restrict SQL identifier interpolation to known schema tables."""

        if table not in TABLES:
            raise ValueError('Unknown table')

########################################################################################################################
