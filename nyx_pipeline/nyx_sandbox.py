# -*- coding: utf-8 -*-
########################################################################################################################

import os
import pathlib
import shutil

########################################################################################################################

def command_for_task(command: list[str], task: dict, workdir: pathlib.Path, config: pathlib.Path,
                     staging: pathlib.Path, logs: pathlib.Path, env: dict, bindings: dict, stream,
                     references = ()) -> list[str]:
    """Build a bubblewrap command with read-only inputs and private writable task paths.

    Parameters
    ----------
    command : list[str]
        Python interpreter, executable and PF command-line arguments.
    task : dict
        Compiled task containing its installation, input paths and network policy.
    workdir : pathlib.Path
        Private working directory of the current attempt.
    config : pathlib.Path
        Read-only task configuration document.
    staging : pathlib.Path
        Private directory for temporary output products.
    logs : pathlib.Path
        Log directory for the current attempt.
    env : dict
        Base environment, including thread limits.
    bindings : dict
        Node-specific environment variables resolved at runtime.
    stream : binary file
        Private anonymous argument file passed to Bubblewrap by descriptor.
    references : iterable[str]
        Individually authorized source files to mount read-only.

    Returns
    -------
    list[str]
        Argument vector for bubblewrap; no shell expansion is required.
    """

    ####################################################################################################################
    # VALIDATE SANDBOX POLICY                                                                                          #
    ####################################################################################################################

    executable = shutil.which(task['sandbox'])

    if executable is None:
        raise RuntimeError('Configured sandbox executable is unavailable')

    if task.get('network') and not task.get('allow_network'):
        raise ValueError('PF requires network access but server policy prohibits it')

    ####################################################################################################################
    # ISOLATED SYSTEM                                                                                                  #
    ####################################################################################################################

    arguments = [executable, '--unshare-all', '--die-with-parent', '--new-session', '--clearenv',
                 '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp', '--dir', '/home/pf']

    if task.get('network'):
        arguments.append('--share-net')

    for name in ('/usr', '/bin', '/lib', '/lib64', '/etc/ld.so.cache', '/etc/ld.so.conf', '/etc/localtime',
                 '/etc/ssl/certs', '/etc/resolv.conf', '/etc/hosts', '/etc/nsswitch.conf'):

        path = pathlib.Path(name)

        if path.exists():
            arguments.extend(['--ro-bind', name, name])

    ####################################################################################################################
    # PRIVATE DATA AND SOFTWARE                                                                                        #
    ####################################################################################################################

    readonly = {
        task['installation_path'],
        str(config),
        *(path for path in task['bindings'].values() if path is not None),
    }

    for name in sorted(readonly):
        arguments.extend(['--ro-bind', name, name])

    for path in (workdir, staging, logs):
        arguments.extend(['--bind', str(path), str(path)])

    ####################################################################################################################
    # CONFIGURE CHILD ENVIRONMENT                                                                                      #
    ####################################################################################################################

    environment = {'HOME': '/home/pf', 'PATH': '/usr/local/bin:/usr/bin:/bin', 'TMPDIR': '/tmp',
                   'PYTHONDONTWRITEBYTECODE': '1', 'LANG': 'C.UTF-8'}

    for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
                'NUMBA_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        environment[key] = env[key]

    environment.update(bindings)

    # Bubblewrap reads NUL-delimited arguments from a private file descriptor.
    # Secret values never occur in its process command line.

    for path in references:

        for argument in ('--ro-bind', path, path):
            stream.write(os.fsencode(argument) + b'\x00')

    for key, value in environment.items():

        for argument in ('--setenv', key, value):
            stream.write(os.fsencode(argument) + b'\x00')

    stream.flush()
    stream.seek(0)

    arguments.extend(['--args', str(stream.fileno())])

    arguments.extend(['--chdir', str(workdir), '--', *command])

    return arguments

########################################################################################################################
