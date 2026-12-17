# -*- coding: utf-8 -*-
########################################################################################################################

import hashlib
import pathlib
import shutil
import stat
import tarfile
import time
import zipfile

########################################################################################################################

import nyx_pipeline.nyx_common as common
import nyx_pipeline_pf as pf
import nyx_pipeline_pf.nyx_slot as slots

########################################################################################################################

GLOB = 'nyx.builtin.glob.v1'
END = 'nyx.builtin.end.v1'
COPY = 'nyx.builtin.copy.v1'
RENAME = 'nyx.builtin.rename.v1'
ARCHIVE_CREATE = 'nyx.builtin.archive_create.v1'
ARCHIVE_EXTRACT = 'nyx.builtin.archive_extract.v1'
CHECKSUM = 'nyx.builtin.checksum.v1'
DELAY = 'nyx.builtin.delay.v1'
BARRIER = 'nyx.builtin.barrier.v1'
PASS_THROUGH = 'nyx.builtin.pass_through.v1'
MERGE = 'nyx.builtin.merge.v1'

CONTROL = (DELAY, BARRIER, PASS_THROUGH)
NATIVE = (GLOB, COPY, RENAME, ARCHIVE_CREATE, ARCHIVE_EXTRACT, CHECKSUM, *CONTROL, MERGE, END)
REFERENCE = (GLOB, *CONTROL, MERGE)

ARCHIVES = {'zip': '.zip', 'tar': '.tar', 'tar.gz': '.tar.gz'}

########################################################################################################################

def register(database) -> None:
    """Install the versioned native PF contracts without Git or a virtual environment."""

    descriptors = {
        GLOB: pf.Descriptor(
            id = 'nyx.glob',
            name = 'File Glob',
            version = '1.0.0',
            category = 'Built-in',
            description = 'Collects files from a server directory into an ordered dataset.',
            outputs = {'files': pf.Slot(label = 'Files', min_items = 1)},
            parameters = {
                'directory': pf.Parameter(type = 'string', label = 'Directory', default = ''),
                'pattern': pf.Parameter(type = 'string', label = 'Glob pattern', default = '*'),
                'sort': pf.Parameter(type = 'enum', label = 'Sort order', default = 'Name ascending',
                                     choices = ['Name ascending', 'Name descending',
                                                'Date ascending', 'Date descending',
                                                'Size ascending', 'Size descending'],
                                     description = 'Date means last modification time.'),
                'max_files': pf.Parameter(type = 'int', label = 'Maximum files', min = 1,
                                          required = False, default = None,
                                          description = 'Leave empty to include all matching files.'),
            },
        ),
        END: pf.Descriptor(
            id = 'nyx.end',
            name = 'Pipeline End',
            version = '1.0.0',
            category = 'Built-in',
            description = 'Waits for every connected product and exposes the final results.',
            inputs = {'products': pf.Slot(label = 'Products')},
            outputs = {'completion': pf.Slot(label = 'Completion', extensions = ['.json'], min_items = 1, max_items = 1)},
        ),
    }

    descriptors.update({
        COPY: pf.Descriptor(id = 'nyx.copy', name = 'File Copy', version = '1.0.0', category = 'Built-in',
                            description = 'Copies a file or collection into an independent output.',
                            parameters = product_parameters()),
        RENAME: pf.Descriptor(id = 'nyx.rename', name = 'File Rename', version = '1.0.0', category = 'Built-in',
                              description = 'Copies files under a new name without modifying the inputs.',
                              parameters = dict(product_parameters(), name = pf.Parameter(type = 'string',
                                                label = 'Name', default = 'file'))),
        ARCHIVE_CREATE: pf.Descriptor(id = 'nyx.archive_create', name = 'Archive Create', version = '1.0.0',
                                      category = 'Built-in', description = 'Creates a ZIP, TAR or TAR.GZ archive.',
                                      parameters = dict(product_parameters(), format = pf.Parameter(type = 'enum',
                                                        label = 'Format', choices = list(ARCHIVES), default = 'zip'))),
        ARCHIVE_EXTRACT: pf.Descriptor(id = 'nyx.archive_extract', name = 'Archive Extract', version = '1.0.0',
                                       category = 'Built-in', description = 'Safely extracts an archive into a collection.',
                                       inputs = {'archive': pf.Slot(label = 'Archive', extensions = list(ARCHIVES.values()), min_items = 1, max_items = 1)},
                                       parameters = {
                                           'extension': product_parameters()['extension'],
                                           'max_files': pf.Parameter(type = 'int', label = 'Maximum files',
                                                                     min = 1, default = 100000),
                                           'max_size': pf.Parameter(type = 'int', label = 'Maximum extracted size',
                                                                    unit = 'MiB', min = 1, default = 102400),
                                       }),
        CHECKSUM: pf.Descriptor(id = 'nyx.checksum', name = 'Checksum', version = '1.0.0', category = 'Built-in',
                                description = 'Computes SHA-256 checksums for a file or collection.',
                                parameters = product_parameters()),
    })

    for id, name, description in (
        (DELAY, 'Delay', 'Waits for the specified duration before forwarding all inputs.'),
        (BARRIER, 'Barrier', 'Waits for all inputs before forwarding them together.'),
        (PASS_THROUGH, 'Pass Through', 'Forwards all inputs without scientific processing.'),
    ):

        parameters = dict(product_parameters(), slots = pf.Parameter(type = 'int', label = 'Number of slots',
                                                                      min = 1, max = 64, default = 1))

        if id == DELAY:
            parameters['seconds'] = pf.Parameter(type = 'float', label = 'Delay', unit = 's', min = 0, default = 1.0)

        descriptors[id] = pf.Descriptor(id = id.replace('nyx.builtin.', 'nyx.').removesuffix('.v1'),
                                        name = name, version = '1.0.0', category = 'Built-in',
                                        description = description, parameters = parameters)

    descriptors[MERGE] = pf.Descriptor(
        id = 'nyx.merge', name = 'Merge', version = '1.0.0', category = 'Built-in',
        description = 'Merges ordered input files into a single output slot.',
        parameters = dict(product_parameters(), slots = pf.Parameter(type = 'int', label = 'Number of inputs',
                                                                     min = 1, max = 64, default = 2)),
    )

    ####################################################################################################################
    # REGISTER IMMUTABLE CONTRACTS                                                                                     #
    ####################################################################################################################

    for id, descriptor in descriptors.items():

        descriptor = describe(id, descriptor, {})

        try:
            record = database.get('installations', id)
            contract = descriptor.model_dump(mode = 'json')

            if record['descriptor'] != contract:
                database.update('installations', id, descriptor = contract)

        except KeyError:
            database.put('installations', dict(id = id, repository_id = 'nyx.builtin', commit = 'v1',
                                               URL = '', state = 'READY', path = '', entry = '', interpreter = '',
                                               dependencies = {}, descriptor = descriptor.model_dump(mode = 'json')),
                         create = True)

########################################################################################################################

def product_parameters() -> dict:
    """Declare common settings for a file or collection interface."""

    return {
        'extension': pf.Parameter(type = 'string', label = 'File extension', default = '',
                                  description = 'Optional suffix, e.g. .fits; empty accepts any extension.'),
    }

########################################################################################################################

def describe(id: str, descriptor: pf.Descriptor, parameters: dict) -> pf.Descriptor:
    """Resolve configurable native ports before validating the graph."""

    if id not in NATIVE or id in (GLOB, END):
        return descriptor

    values = descriptor.effective_parameters(parameters)
    extensions = [values['extension']] if values.get('extension') else []
    product = pf.Slot(extensions = extensions)
    inputs = {'source': product.model_copy(update = {'label': 'Source'})}
    outputs = {'files': product.model_copy(update = {'label': 'Files'})}

    ####################################################################################################################
    # RESOLVE NATIVE PORTS                                                                                             #
    ####################################################################################################################

    if id in (*CONTROL, MERGE):

        inputs = {f'input_{i}': product.model_copy(update = {'label': f'Input {i}'})
                  for i in range(1, values['slots'] + 1)}
        if id in CONTROL:
            outputs = {f'output_{i}': product.model_copy(update = {'label': f'Output {i}'})
                       for i in range(1, values['slots'] + 1)}

    elif id == ARCHIVE_CREATE:
        outputs = {'archive': pf.Slot(label = 'Archive', extensions = [ARCHIVES[values['format']]], min_items = 1, max_items = 1)}

    elif id == ARCHIVE_EXTRACT:
        inputs = descriptor.inputs

    elif id == CHECKSUM:
        outputs = {'checksums': pf.Slot(label = 'Checksums', extensions = ['.sha256'], min_items = 1, max_items = 1)}

    elif id == RENAME:
        common.check_id(values['name'])

    return descriptor.model_copy(update = {'inputs': inputs, 'outputs': outputs})

########################################################################################################################

def members(source: pathlib.Path) -> list[pathlib.Path]:
    """Return the ordered member paths of a verified input slot."""

    return [source / name for name in slots.read_collection(source, allow_references = True)]

########################################################################################################################

def publish_collection(output: pathlib.Path, paths: list[pathlib.Path], references: bool = False) -> None:
    """Write an ordered collection manifest for local files or trusted references."""

    output.mkdir(parents = True, exist_ok = True)
    names = [str(path) if references else path.relative_to(output).as_posix() for path in paths]
    common.write_json(output / 'manifest.json', dict(schema_version = 2 if references else 1, files = names))

########################################################################################################################

def copy_files(source: pathlib.Path, output: pathlib.Path,
               name: str | None = None, extension: str = '') -> None:
    """Copy products, optionally using an indexed replacement basename."""

    paths = members(source)

    ####################################################################################################################
    # COPY COLLECTION MEMBERS                                                                                         #
    ####################################################################################################################

    directory = output
    directory.mkdir(parents = True)
    names = slots.filenames(paths)

    if name is not None:
        names = [f'{name}_{index:06d}{extension or path.suffix}' for index, path in enumerate(paths, 1)]

    products = []

    for path, filename in zip(paths, names):

        destination = directory / filename
        shutil.copy2(path, destination)
        products.append(destination)

    publish_collection(output, products)

########################################################################################################################

def create_archive(source: pathlib.Path, output: pathlib.Path, format: str) -> None:
    """Archive regular files without recording absolute paths or symbolic links."""

    paths = members(source)
    names = slots.filenames(paths)

    output.mkdir()
    destination = output / ('archive' + ARCHIVES[format])

    if format == 'zip':

        with zipfile.ZipFile(destination, 'w', compression = zipfile.ZIP_DEFLATED) as archive:

            for path, name in zip(paths, names):
                archive.write(path, name)

    else:

        with tarfile.open(destination, 'w:gz' if format == 'tar.gz' else 'w') as archive:

            for path, name in zip(paths, names):
                archive.add(path, arcname = name, recursive = False)

    publish_collection(output, [destination])

########################################################################################################################

def extract_archive(source: pathlib.Path, output: pathlib.Path, max_files: int, max_size: int) -> None:
    """Extract only regular archive members, with traversal and size protection."""

    directory = output / 'files'
    directory.mkdir(parents = True)
    products = []
    total = 0

    ####################################################################################################################
    # VALIDATE AND STREAM ONE MEMBER                                                                                   #
    ####################################################################################################################

    def extract(name, size, stream):
        """Copy a validated member without trusting archive extraction paths."""

        nonlocal total

        path = pathlib.PurePosixPath(name)

        if path.is_absolute() or '..' in path.parts or not path.parts or '\\' in name or ':' in name:
            raise ValueError(f'Unsafe archive member: {name}')

        total += size

        if len(products) >= max_files or total > max_size * 1024 ** 2:
            raise ValueError('Archive extraction limit exceeded')

        destination = directory.joinpath(*path.parts)
        destination.parent.mkdir(parents = True, exist_ok = True)

        with stream, destination.open('xb') as target:
            shutil.copyfileobj(stream, target)

        products.append(destination)

    ####################################################################################################################
    # READ SUPPORTED ARCHIVE FORMATS                                                                                   #
    ####################################################################################################################

    if zipfile.is_zipfile(source):

        with zipfile.ZipFile(source) as archive:

            for item in archive.infolist():

                mode = stat.S_IFMT(item.external_attr >> 16)

                if mode not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ValueError(f'Unsupported archive member: {item.filename}')

                if not item.is_dir():
                    extract(item.filename, item.file_size, archive.open(item))

    else:

        with tarfile.open(source, 'r:*') as archive:

            for item in archive:

                if item.isdir():
                    continue

                if not item.isfile():
                    raise ValueError(f'Unsupported archive member: {item.name}')

                extract(item.name, item.size, archive.extractfile(item))

    publish_collection(output, products)

########################################################################################################################

def checksum(source: pathlib.Path, output: pathlib.Path) -> None:
    """Write standard SHA-256 checksum lines in the input order."""

    paths = members(source)

    output.mkdir()
    destination = output / 'checksums.sha256'

    with destination.open('w', encoding = 'utf-8') as stream:

        for path, name in zip(paths, slots.filenames(paths)):

            if '\n' in name or '\r' in name or '\\' in name:
                raise ValueError('Invalid checksum filename')

            with path.open('rb') as file:
                digest = hashlib.file_digest(file, 'sha256').hexdigest()

            stream.write(f'{digest}  {name}\n')

    publish_collection(output, [destination])

########################################################################################################################

def link_file(source: pathlib.Path, output: pathlib.Path) -> None:
    """Link an immutable local product, falling back to a copy across devices."""

    try:
        output.hardlink_to(source)

    except OSError:
        shutil.copy2(source, output)

########################################################################################################################

def forward(source: pathlib.Path, output: pathlib.Path) -> None:
    """Forward an ordered file collection without unnecessary copies."""

    names = slots.read_collection(source, allow_references = True)

    if common.read_json(source / 'manifest.json')['schema_version'] == 2:
        publish_collection(output, [pathlib.Path(name) for name in names], references = True)

    else:

        products = []
        output.mkdir()

        for name in names:

            destination = output / name
            destination.parent.mkdir(parents = True, exist_ok = True)
            link_file(source / name, destination)
            products.append(destination)

        publish_collection(output, products)

########################################################################################################################

def merge(sources: list[pathlib.Path], output: pathlib.Path) -> None:
    """Concatenate input collections in slot order, preserving duplicates."""

    paths = []
    references = []

    for source in sources:

        members_ = slots.read_collection(source, allow_references = True)
        external = common.read_json(source / 'manifest.json')['schema_version'] == 2
        paths.extend(source / name for name in members_)
        references.extend([external] * len(members_))

    if references and all(references):
        publish_collection(output, paths, references = True)

    else:

        output.mkdir()
        products = []

        for path, name, external in zip(paths, slots.filenames(paths), references):

            destination = output / name

            if external:
                shutil.copy2(path, destination)
            else:
                link_file(path, destination)

            products.append(destination)

        publish_collection(output, products)

########################################################################################################################

def execute(task: dict, outputs: dict) -> None:
    """Execute a native file operation or synchronized forwarding step."""

    id = task['installation_id']
    parameters = task['parameters']
    inputs = {name: pathlib.Path(path) for name, path in task['bindings'].items()}
    outputs = {name: pathlib.Path(path) for name, path in outputs.items()}

    ####################################################################################################################
    # FILE OPERATIONS                                                                                                 #
    ####################################################################################################################

    if id in (COPY, RENAME):
        copy_files(inputs['source'], outputs['files'], parameters.get('name'),
                   parameters.get('extension', ''))

    elif id == ARCHIVE_CREATE:
        create_archive(inputs['source'], outputs['archive'], parameters['format'])

    elif id == ARCHIVE_EXTRACT:
        extract_archive(members(inputs['archive'])[0], outputs['files'], parameters['max_files'], parameters['max_size'])

    elif id == CHECKSUM:
        checksum(inputs['source'], outputs['checksums'])

    ####################################################################################################################
    # WORKFLOW CONTROL                                                                                                #
    ####################################################################################################################

    elif id == MERGE:
        merge([inputs[f'input_{index}'] for index in range(1, parameters['slots'] + 1)], outputs['files'])

    elif id in CONTROL:

        if id == DELAY:
            time.sleep(parameters['seconds'])

        for index in range(1, parameters['slots'] + 1):
            forward(inputs[f'input_{index}'], outputs[f'output_{index}'])

    else:
        raise ValueError(f'Unknown native PF: {id}')

########################################################################################################################

def collect(parameters: dict, output: pathlib.Path, roots: list[str], report = None,
            protected_root: pathlib.Path | None = None) -> None:
    """Publish the ordered original paths without opening or copying source files."""

    ####################################################################################################################
    # VALIDATE SOURCE DIRECTORY AND PATTERN                                                                            #
    ####################################################################################################################

    directory = pathlib.Path(parameters['directory'])
    pattern = pathlib.Path(parameters['pattern'])

    if not directory.is_absolute() or not directory.is_dir():
        raise ValueError('File Glob requires an existing absolute server directory')

    if any(item.is_symlink() for item in (directory, *directory.parents)):
        raise ValueError('Symbolic source directories are forbidden')

    directory = directory.resolve()

    if not any(directory.is_relative_to(pathlib.Path(root).resolve()) for root in roots):
        raise ValueError('File Glob directory is outside configured dataset_roots')

    if output.resolve().is_relative_to(directory):
        raise ValueError('File Glob source directory cannot contain its own output workspace')

    if protected_root is not None and (directory.is_relative_to(protected_root) or
                                      protected_root.is_relative_to(directory)):
        raise ValueError('File Glob source cannot overlap server storage')

    if pattern.is_absolute() or '..' in pattern.parts or not pattern.parts:
        raise ValueError('File Glob requires a relative pattern without parent traversal')

    ####################################################################################################################
    # DISCOVER AND REFERENCE FILES                                                                                     #
    ####################################################################################################################

    if report is not None:
        report(f'Searching {directory} with pattern {pattern}')

    paths = sorted(path for path in directory.glob(str(pattern)) if path.is_file())

    if not paths:
        raise ValueError('File Glob matched no files')

    if report is not None:
        report(f'Found {len(paths)} files; recording paths')

    members = []

    for path in paths:

        source = common.check_path(directory, path.relative_to(directory).as_posix())
        members.append(str(source))

    ####################################################################################################################
    # SORT AND LIMIT                                                                                                   #
    ####################################################################################################################

    order = parameters.get('sort', 'Name ascending')
    maximum = parameters.get('max_files')

    if order.startswith('Date '):
        members.sort(key = lambda name: pathlib.Path(name).stat().st_mtime_ns,
                     reverse = order == 'Date descending')

    elif order.startswith('Size '):
        members.sort(key = lambda name: pathlib.Path(name).stat().st_size,
                     reverse = order == 'Size descending')

    elif order == 'Name descending':
        members.reverse()

    if maximum is not None:
        members = members[:maximum]

    output.mkdir()
    common.write_json(output / 'manifest.json', dict(schema_version = 2, files = members))

    if report is not None:
        report(f'Referenced {len(members)} files')

########################################################################################################################

def finish(bindings: dict, output: pathlib.Path, root: pathlib.Path) -> None:
    """Record all terminal products after their parent completion receipts are verified."""

    products = [pathlib.Path(path).relative_to(root).as_posix() for path in bindings.values()]

    output.mkdir()
    destination = output / 'completion.json'
    common.write_json(destination, dict(schema_version = 1, products = products))
    publish_collection(output, [destination])

########################################################################################################################
