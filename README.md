[![][Build Status img]][Build Status]
[![][License img]][License]

<div>
    <a href="http://lpsc.in2p3.fr/" target="_blank">
        <img src="https://raw.githubusercontent.com/nyxlib/nyx-node/main/docs/img/logo_lpsc.svg" height="72"></a>
    &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
    <a href="http://www.in2p3.fr/" target="_blank">
        <img src="https://raw.githubusercontent.com/nyxlib/nyx-node/main/docs/img/logo_in2p3.svg" height="72"></a>
    &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
    <a href="http://www.univ-grenoble-alpes.fr/" target="_blank">
        <img src="https://raw.githubusercontent.com/nyxlib/nyx-node/main/docs/img/logo_uga.svg" height="72"></a>
</div>

# Nyx Pipeline

Nyx Pipeline is a workflow engine for scientific data processing and automation.
It connects reusable Processing Functions (PFs) into workflows, manages their
execution and provides a graphical editor and monitoring tools within Nyx Lab.

Designed for astronomy and other data-intensive applications, Nyx Pipeline is
independent of scientific data formats and processing libraries. Scientific
algorithms are implemented in external PF repositories, while the pipeline
handles dependencies, scheduling, file transport and execution.

## Features

- Graphical workflow editor integrated into Nyx Lab.
- Reusable Python Processing Functions distributed through Git repositories.
- Declarative workflows with branching, synchronization and file merging.
- Immutable published workflows and reproducible dependency resolution.
- Immediate and scheduled execution of multiple workflows.
- Configurable CPU and memory budgets, failure policies and run controls.
- Live execution status, task logs and product inspection.
- Format-independent transport of ordered file lists.
- Isolated execution environments and private task workspaces.
- Native Nyx communication over MQTT, with support for multiple clients.

## Architecture

```text
                  Nyx Lab / Nyx clients
                           |
                          MQTT
                           |
                     Nyx Pipeline
                    /      |      \
           PF repositories |    SQLite
                           |
                       Snakemake
                           |
                    Processing Functions
                           |
                    Scientific products
```

The server compiles a workflow into a directed acyclic graph (DAG) executed
by Snakemake. SQLite stores workflow definitions, installations and run metadata.
Each run retains its execution plan, dependency lock, task outputs and logs.

The Nyx Lab addon uses the host's MQTT connection. No separate HTTP API,
web server or application authentication service is required. Access to operations
is controlled through broker authentication and topic ACLs.

## Installation

### Requirements

- Linux and Python 3.12 or later.
- Git and Snakemake.
- Bubblewrap (`bwrap`) for isolated execution.
- The native Nyx library and an accessible Nyx MQTT broker.
- Nyx Lab for graphical workflow editing and monitoring.

### Server and SDK

From the root of this repository, create a Python environment and install the
server together with its PF SDK:

```bash
sudo apt install git bubblewrap python3-venv

python3 -m venv .venv
source .venv/bin/activate

python -m pip install ./sdk .
```

Python dependencies, including Snakemake and `nyx-node`, are declared in
`pyproject.toml`. Install the native Nyx library according to its own installation
instructions. The SDK can also be installed independently from `sdk/`.

### Configuration

For a trusted local development environment, start with the supplied example:

```bash
cp deployment/config.client-dev.json config.json
mkdir -p datasets
chmod 600 config.json
```

Adjust the following settings before starting the server:

| Setting | Description |
| --- | --- |
| `root` | Directory for persistent metadata, installed repositories and run workspaces. |
| `dataset_roots` | Approved directories containing source data. |
| `nyx_url` | MQTT broker address. |
| `nyx_device` | Pipeline device identifier, `PIPELINE_SERVER` by default. |
| `nyx_username`, `nyx_password` | Broker credentials, when required. |
| `threads`, `mem_mb`, `max_runs` | Server resource and concurrency budgets. |
| `sdk_path` | Path to the local PF SDK source used when installing PF repositories. |
| `git_hosts`, `catalog_hosts` | Allowed Git and catalogue hosts. |
| `development`, `local_repositories` | Development-only execution and local repository settings. |
| `sandbox`, `allow_network` | Runtime isolation and network policy. |

Use [deployment/config.example.json](deployment/config.example.json) for an
isolated deployment. Set `sdk_path` to the SDK directory in your checkout.
The [deployment](deployment/) directory also contains a systemd service and
an MQTT ACL example.

### Start the server

```bash
nyx-pipeline --config config.json
```

To check communication with a running server using an authorized broker account:

```bash
nyx-pipeline --config config.json --probe
```

### Nyx Lab addon

The graphical interface is available as a Nyx Lab addon:

```text
addon://nyx-pipeline/latest/
```

Connect Nyx Lab to the same MQTT broker as the server. In **Configuration →
Pipeline**, select the server device identifier, then open the Pipeline panel.

To build the addon from source:

```bash
cd client
npm install
npm run build
```

See the [client documentation](client/README.md) for deployment instructions.

## Getting started

A workflow is a graph of PFs connected through their input and output slots.
Each slot transports an ordered list of files, regardless of their format.

A minimal workflow can be created entirely with built-in PFs:

```text
File Glob ──> File Copy ──> Pipeline End
```

1. Open **Workflows** in Nyx Lab and create a workflow.
2. Drag the three PFs onto the graph and connect their input and output slots.
3. Set the **File Glob** directory to an approved server directory and specify
   a pattern such as `*.fits` or `**/*.fits` for recursive discovery.
4. Save, validate and publish the workflow.
5. Click **Run**, select the execution resources and failure policy, and start
   the run immediately or schedule it for a later date.
6. Open **Executions** to inspect the run state, logs and final products.

Scheduled runs are stored on the server. The selected local date and time is
converted to UTC, and the run becomes eligible for execution when that time is
reached, subject to resource availability. Nyx Lab does not need to remain open.

Publishing freezes the processing graph and its dependencies. Saving a draft
alone does not modify a previously published workflow. Publishing an unchanged
processing definition does not create another version; graph layout changes are
saved independently.

## Processing Functions

### Built-in PFs

The following utility PFs are registered automatically by the server and require
no additional repository installation.

| PF | Description |
| --- | --- |
| File Glob | Discover files by pattern, with configurable sorting and maximum file count. |
| File Copy | Copy files into an independent output. |
| File Rename | Copy files under a new name. |
| Archive Create | Create ZIP, TAR or TAR.GZ archives. |
| Archive Extract | Extract an archive with path and size validation. |
| Checksum | Generate SHA-256 checksums. |
| Delay | Wait for a configurable duration before forwarding the inputs. |
| Barrier | Synchronize several inputs and forward them together. |
| Pass Through | Forward inputs without processing. |
| Merge | Combine ordered input lists into one output, retaining duplicates. |
| Pipeline End | Synchronize final branches and expose the workflow products. |

File Glob returns references to existing source files without copying or hashing
their contents. Source data must therefore remain available and unchanged during
execution and subsequent resume operations. Other PFs can create new products
without modifying their inputs. Production isolation enforces read-only access
to upstream data.

### Installing external PFs

Open **Processing Functions** in Nyx Lab and select a catalogue entry or enter
a Git repository URL and a branch, tag or commit. Install the repository to
make its PFs available in the workflow palette.

The server discovers the repository descriptor, resolves its dependencies and
records the exact installed revisions. In isolated mode, installations use
separate Python environments. Scientific dependencies remain independent of
the pipeline engine.

The public PF catalogue is available at [pfs.nyxlib.org](https://pfs.nyxlib.org/).
Its JSON format and hosting configuration are documented in [catalogue](catalogue/).

### Developing a PF

A PF is a Python executable with a descriptor declaring its input slots, output
slots, parameters and execution requirements. Repositories declare their entry
points and dependencies in `repository.json`.

The SDK provides the `ProcessingFunction` base class and a `Context` for accessing
files, parameters, environment variables, progress reporting and publishing
products.

For example, the following PF reads a text file and appends a configurable
suffix:

```python
import nyx_pipeline_pf as pf


class Transform(pf.ProcessingFunction):

    DESCRIPTOR = pf.Descriptor(
        id = 'transform',
        name = 'Transform Text',
        version = '1.0.0',
        description = 'Append a suffix to a text file.',
        inputs = {'source': pf.Slot(extensions = ['.txt'], min_items = 1, max_items = 1)},
        outputs = {'result': pf.Slot(extensions = ['.txt'], min_items = 1, max_items = 1)},
        parameters = {'suffix': pf.Parameter(type = 'string', default = '!')}
    )

    def process(self, context: pf.Context) -> None:
        """Append the configured suffix to the input text."""

        text = context.files('source')[0].read_text(encoding = 'utf-8')

        destination = context.workdir / 'result.txt'
        destination.write_text(text + context.parameters['suffix'], encoding = 'utf-8')

        context.publish('result', [destination])


if __name__ == '__main__':

    raise SystemExit(Transform().main())
```

The `version` field in a PF descriptor identifies its public contract; it is
required by the SDK. See the technical specification for repository packaging
and entry-point configuration.

Every slot is a list of regular files. `min_items` and `max_items` constrain
its cardinality: use `1, 1` for exactly one file, or leave `max_items` unset
for an unrestricted list. The `required` flag controls whether a slot binding
must be present, independently of its cardinality. `context.publish()` preserves
file order and handles filename collisions when publishing products.

A PF can also use `context.filename()` to generate a portable product filename:

```python
filename = context.filename(kind = 'calibrated', extension = '.fits', index = 42)
```

Executable PFs support `--describe`, `--version`, `--workdir`, `--config`,
`--logfile`, `--loglevel` and `--threads`. For a PF installed in the appropriate
Python environment, `--describe` prints its JSON descriptor without processing
any scientific data.

## Environment variables

Environment variables allow PFs to access configuration shared by a workflow,
such as service URLs and API keys, without introducing additional file slots.

Bindings are applied in increasing order of precedence:

1. Global defaults in the Nyx Lab profile (**Configuration → Pipeline**).
2. Workflow environment variables.
3. Individual PF node overrides.

The SDK exposes a read-only snapshot of the effective process environment:

```python
api_key = context.environment.get('API_KEY', '')
```

Workflow bindings are frozen at publication, and profile defaults are frozen
at run submission. Resuming, retrying or restarting a run retains its original
configuration.

Environment values are masked in the editor but are not encrypted by Nyx Pipeline.
They may be present in broker traffic, local configuration, database records,
run manifests and exported workflows. Protect these locations and never log
sensitive values from a PF.

## Execution and data management

The server schedules runs according to the available resources. Each task starts
only after its upstream dependencies have completed successfully, subject to the
selected failure policy. Run controls support cancellation, retry, resume and
restart according to the run state.

Task outputs are published into named slot directories with ordered manifests.
Private workspaces and dependency locks keep runs independent. Artifact inspection
and publication use validation and integrity checks; referenced source files are
not immutable snapshots of their content.

The configured storage root contains the database, repositories, administrative
logs and run workspaces. Terminal runs may be removed, optionally with their
private data. Source files are not deleted by run removal. Stop the server and
its workers before backing up the complete storage root.

## Security and deployment

Development mode bypasses runtime sandboxing and is suitable only for trusted
local use. For isolated deployments, use a dedicated unprivileged service account,
Bubblewrap, approved repositories, restricted data roots and a protected MQTT
broker with authentication, TLS and restrictive ACLs.

PFs requiring network access must declare that capability and be permitted by
the server configuration. Resource budgets are scheduler reservations, not hard
operating-system CPU or memory limits. The provided ACL example assumes a trusted
realm and does not provide per-client reply confidentiality.

Nyx Pipeline is not production-certified. Validate the isolation policy, broker
configuration and operational recovery procedures for your deployment.

## Repository structure

```text
nyx_pipeline/          Server, scheduler, compiler and MQTT integration
sdk/                   Processing Function SDK
client/                Nyx Lab addon
catalogue/             Public PF catalogue format and hosting example
schemas/               JSON Schemas
deployment/            Configuration, MQTT ACL and systemd examples
docs/                  Technical specification (LaTeX and PDF)
```

## Documentation

- [Technical specification (PDF)](docs/specification.pdf)
- [Technical specification (LaTeX)](docs/specification.tex)
- [Nyx Lab addon](client/README.md)
- [PF catalogue](catalogue/README.md)

## License

Nyx Pipeline is distributed under the GNU General Public License, version 3
only (GPL-3.0-only). See [LICENSE](LICENSE) for the full license text.

[Build Status]: https://github.com/nyxlib/nyx-pipeline/actions/workflows/ci.yml
[Build Status img]: https://github.com/nyxlib/nyx-pipeline/actions/workflows/ci.yml/badge.svg
[License]: LICENSE
[License img]: https://img.shields.io/badge/License-GPL_3.0-blue.svg
