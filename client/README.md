# Nyx Pipeline — Nyx Lab addon

The addon uses the existing Nyx Lab MQTT provider through the host application's injection context (`addon.app.runWithContext`).
It must not create another Paho client or configure broker connections or
credentials. It uses `addConnectionCallback`, `addMessageCallback`, their
matching removal functions, `connected`, `subscribe`, `unsubscribe` and `emit`.
The provided host callback dispatches every incoming message to listeners;
the addon filters its own topics and correlation identifiers.

## Build and publish

The editor uses Vue Flow 2 (`@xyflow/vue`). Nyx Lab must provide Vue 3.5.27
or newer; the addon uses the host Vue runtime through the Nyx Webpack plugin.
VueUse 14 is installed as a peer dependency. The workflow canvas follows
the host window theme reactively, using the native Bootstrap palette and
Vue Flow color mode.

```bash
npm install
./deploy.sh
```

The deployment script builds the addon, copies only `dist/index.js` to
`vps:/var/www/addons.nyxlib.org/addons/nyx-pipeline/latest` and sounds the
terminal bell on success. Run it from the client directory. The remote
`latest` directory and its addon metadata must already exist; the script
does not publish the manifest or README and does not invalidate host caches.
Use `addon://nyx-pipeline/latest/` in Nyx Lab. No compiled bundle is included.

## Connect and use

1. Start the server using `deployment/config.client-dev.json` after adapting its
   broker URL, credentials (server side), dataset roots and resources.
2. Connect Nyx Lab to the same MQTT broker through its own connection UI. The
   existing broker ACLs must permit the relevant reader/operator/admin request
   topics and reads of reply/events topics (see `../deployment/mqtt.acl.example`).
3. In the Pipeline configuration panel, select only the server device ID,
   default `PIPELINE_SERVER`. There is no server HTTP URL or bearer token field.
4. Open Pipeline. Its native NavTabs are Workflows, Executions and Processing Functions. The addon uses `addon.nyxStore().isConnected` as the authoritative broker
   state, with no duplicate MQTT status or connection message. It displays
   only a Pipeline server diagnostic when the host is connected but the
   information probe fails. Inactive/offline panels are kept in memory using
   KeepAlive; no commands are issued while disconnected. Reconnect triggers
   fresh subscriptions and snapshots. Opening or reactivating the panel after
   connecting registers callbacks only once.
5. Follow the quick start in the root README to install PFs, author/publish a
   graph with File Glob and Pipeline End, and execute it. Try two independent Nyx Lab
   instances: open the same draft, save from one, then save from the other.
   The second stale revision must be rejected. Start distinct runs and verify
   that both clients see their states, without mixing replies.
6. Disconnect one client during a run. The server should continue processing.
   Reconnect it and inspect current run state, logs and artifacts. A command
   with an unknown outcome is not automatically repeated after disconnect.

Protocol: [technical specification](../docs/specification.pdf). Roles are enforced by broker ACLs plus operation
registry matching, not by application passwords. All user accounts sharing a
trusted realm may read reply topics in the provided ACL example; random client
IDs are not a confidentiality mechanism. Artifact downloads are limited to
128 MiB in the browser. Large scientific products remain on the server.

## Source organization

```text
src/plugin.js                  Nyx Lab registration and default device
src/confs/                     Device selector (no MQTT connection settings)
src/views/                     Native tabs and workflow/PF/run views (legacy dataset view retained)
src/components/                PF nodes, inspector, launch form, search and notices
src/utilities/mqtt.js          Host callbacks and subscriptions
src/utilities/request.js       Request correlation and retry
src/utilities/transfer.js      Artifact transfer and downloads
src/utilities/commands.js      Explicit command/role table
src/utilities/graph.js         Canonical graph adapter
src/utilities/environment.js   Environment binding validation
src/utilities/view.js          View actions and lifecycle-aware refresh
src/assets/pipeline.css        Layout constraints and Vue Flow integration
```

### Source conventions

- Four-space indentation; code and template section separators end at column 120.
- Vue setup scripts use clearly separated variable, computed, function, watcher
  and initialization sections as appropriate. Related local view data lives in
  a `reactive` state object, with nested groups for independent concerns in
  larger views and blank-line groupings in small forms. DOM refs and
  host/transport shallow refs remain separate. The Vue Flow store is still
  the only live node and edge store.
- File names are local to the addon and do not repeat the Nyx prefix. Vue
  template tags use kebab-case; local component bindings preserve their
  namespace where needed (for example, `<nyx-search>`).
- Reuse the host's Bootstrap 6 alpha 2 classes for ordinary layout, spacing,
  controls, alerts and shadows. `Search.vue` provides the shared native
  search adornment. Avoid new styling wrappers unless needed for actual layout.
- Use standard HTML and Bootstrap tables for execution summaries and details.
  A separate conditional row with a full-width cell contains the details;
  the selected summary uses `table-active` without automatic row striping.
  Tasks and Artifacts use ordinary Bootstrap tables.
- Custom CSS is limited to shared flex sizing and multiline/scroll constraints,
  the nine-pixel graph grid, Vue Flow theme and handles, and responsive
  editor sizing. Repository card widths and toolbar select widths use
  native Bootstrap classes.

The addon no longer ships its previous Node test suite or publication
validator. Actual Webpack build, rendering and broker integration remain
necessary for deployment. The addon retains the Bootstrap 6 alpha 2 and native NavTabs
conventions from the preceding revision. Automatic metadata refresh runs without
disabling foreground controls or dismissing notifications. Notices are docked
at the bottom of their panel, outside the scrolling content.

## Diagnose a server that does not respond

With Nyx Lab connected, verify that the server uses the same broker and
matching case-sensitive device identifier. On a machine with Mosquitto CLI
tools, subscribe using the relevant broker credentials:

```bash
mosquitto_sub -h 127.0.0.1 -p 1883 -t 'nyx/pipeline/PIPELINE_SERVER/#' -v
```

Adapt the host, port, authentication and TLS to your broker. A server
heartbeat should arrive every two seconds on the `events` topic. Opening the
addon should also produce a reader `system.get_info` request and a correlated
reply. If heartbeats are absent, check the server connection and device name;
if requests or replies are absent, check broker ACLs and the native server
subscription. Use a diagnostic account authorized to read these topics.

### Native round-trip probe

Run the server with `nyx-pipeline --config config.json --debug-mqtt`. In a
second terminal, use `nyx-pipeline --config config.json --probe`. This opens
a separate temporary native Nyx node with the configured broker credentials
and tests the read-only information operation. Use a client account with
reader request publication and reply/event subscription rights if server
ACLs do not grant both directions to the server account. The probe reports
missing OPEN, missing heartbeat/reply, or a structured command response.
No data is modified. The browser console also traces subscription and probe
TX/RX topics; the server console traces OPEN, receive, reply and heartbeat
publish attempts. Native publish calls are not broker acknowledgements.

## Global and workflow environment

In **Configuration → Pipeline**, edit the device identifier and the global
variable table. Use the host's **Persist changes** or **Rollback changes**.
Global bindings are profile-scoped defaults, supplied at run submission or
compile preview. Workflow and node bindings take precedence. Existing runs
retain their original values. The SDK and MQTT topic layout are unchanged.
The global variable values are not encrypted; exported Nyx Lab configurations
include them. The editor keeps a fixed-width PF palette and uses the host's native Splitter
between the graph and inspector. The repository view uses native NavTabs in
card mode; selecting a catalogue entry opens the Git installation tab.


Click the graph background to edit workflow properties and shared environment
variables, or select a node to add optional overrides. Enter the values in
Nyx Lab, save and publish the workflow. No manual secret files are required.
Values are masked in the editor but persisted in the workflow configuration;
protect the MQTT broker, storage and exported workflow JSON. The graph background uses a 9-pixel dot grid.

Workflow actions, the execution filter and Refresh, and repository Refresh
are teleported to the native Nyx Lab toolbar by their owning views. Cached
inactive panels do not display toolbar actions. Archive is in the workflow
properties header. Export JSON downloads the workflow definition directly. Fetch catalogue, its filter
and Install remain in the native card NavTabs button slot. The graph inspector uses compact input groups for environment
bindings, with no empty input until Add is clicked.

The Processing Functions card offers a catalogue selector in the card body
and a filter beside Fetch catalogue in the card tab action slot. Use Browse refs next to the Git reference field; the Install action is
in the installation tab's action slot. No registered-origin selector is needed.

## Native Processing Functions

The PF palette shows only the semantic version. Eleven built-ins are registered
by the server, including Merge and configurable paired slots for Delay, Barrier
and Pass Through. All slots carry ordered file lists. The inspector resolves
slot counts and extensions and protects connected slots from removal.

## Public addon function: addPF

From any other Nyx Lab addon:

```javascript
addon.execFunction('nyx-pipeline', 'addPF', descriptor).then(result => {
    console.log(result);
}).catch(error => {
    console.error(error);
});
```

Pass the JSON object (or JSON string) produced by a PF's `--describe` command.
The optional envelope supports preconfigured parameters and an exact installation:

```javascript
addon.execFunction('nyx-pipeline', 'addPF', {
    descriptor,
    installation_id: installationId,
    parameters: {gain: 2.0},
}).then(result => {
    console.log(result);
}).catch(error => {
    console.error(error);
});
```

`installation_id` and `parameters` are optional. The promise resolves to
`null` on cancellation or `{pipeline_id, node_id, installed, draft_revision}`
on successful insertion. The native modal is opened independently of the active
Nyx Lab panel and uses the host MQTT connection. It does not navigate away from
that panel, install software or publish the workflow. Missing PFs are editable
pending nodes; a unique matching ready descriptor resolves automatically, or
an exact installation can be selected in the inspector if multiple match.
