// Checks on the JSON of `docker volume inspect` and `docker inspect`, for the
// managed-volume gate and the ownership proofs of the legacy session-volume
// and Compose-stack migration. The rules are in
// docs/contributing/project-identity.md.
//
// Each check takes the parsed inspect object and returns a boolean. aic
// passes the inspect output on argv; lib/cli.mjs exits 0 when the check
// holds, 1 when it does not, and 2 when the JSON does not parse.
//
// Only node: built-ins, no packages.

import { safeDiagnostic } from './validate.mjs';

// Select only direct bind mounts of the primary service. Both the configured
// model and the daemon can carry private data in other fields. A malformed
// record must not turn an unreadable report into an empty mount list.
export function bindMountReport(kind, input) {
  const compose = kind === 'compose';
  let mounts;
  if (compose) {
    const service = input?.services?.devcontainer;
    if (!service || typeof service !== 'object' || Array.isArray(service)) return null;
    mounts = service.volumes === undefined ? [] : service.volumes;
  } else if (kind === 'running') {
    mounts = input;
  }
  if (!Array.isArray(mounts)) return null;
  const rows = [];
  for (const mount of mounts) {
    const type = compose ? mount?.type : mount?.Type;
    if (typeof type !== 'string') return null;
    if (type !== 'bind') continue;
    const source = compose ? mount.source : mount.Source;
    const target = compose ? mount.target : mount.Destination;
    const access = compose ? mount.read_only : mount.RW;
    if (typeof source !== 'string' || !source || typeof target !== 'string' || !target ||
        (typeof access !== 'boolean' && !(compose && access === undefined))) return null;
    const writable = compose ? !access : access;
    rows.push(`      ${writable ? 'rw' : 'ro'}  ${safeDiagnostic(JSON.stringify(source))} -> ${safeDiagnostic(JSON.stringify(target))}`);
  }
  return rows.sort().join('\n') || '      (none)';
}

// The two paths where aicontainer mounts the session volume.
const SESSION_ROOTS = new Set([
  '/home/vscode/.claude-sessions',
  '/home/vscode/.aic-sessions',
]);

// The fixed managed sidecars. Only these may have no workspace label.
const AUXILIARY_SERVICES = new Set(['socket-proxy', 'aic-auth-sync', 'aic-seed-sanitizer']);

const labelsOf = container => container && container.Config && container.Config.Labels;

// Report the managed switches from the running proxy. A missing, duplicate or
// unexpected value must never be interpreted as "off".
export function socketProxyMode(env) {
  if (!Array.isArray(env)) return 'unknown';
  const values = new Map();
  for (const entry of env) {
    if (typeof entry !== 'string') return 'unknown';
    const at = entry.indexOf('=');
    const key = entry.slice(0, at);
    if (at < 1 || values.has(key)) return 'unknown';
    values.set(key, entry.slice(at + 1));
  }
  const reads = ['CONTAINERS', 'EVENTS', 'IMAGES', 'INFO', 'NETWORKS', 'VOLUMES'];
  const blocked = ['EXEC', 'AUTH', 'SECRETS', 'SWARM', 'SYSTEM', 'SERVICES', 'TASKS',
    'CONFIGS', 'PLUGINS', 'NODES', 'DISTRIBUTION', 'SESSION'];
  // These upstream switches default to off. A custom grant is outside the
  // three profiles, even if the eight switches aic changes match a profile.
  const extra = ['ALLOW_RESTARTS', 'ALLOW_START', 'ALLOW_STOP', 'ALLOW_PAUSE', 'ALLOW_UNPAUSE', 'COMMIT', 'GRPC'];
  if (values.get('PING') !== '1' || values.get('VERSION') !== '1' ||
      !blocked.every(key => values.get(key) === '0') ||
      extra.some(key => values.has(key) && values.get(key) !== '0')) return 'unknown';
  const post = values.get('POST');
  if (values.get('BUILD') !== post) return 'unknown';
  if (post === '0' && reads.every(key => values.get(key) === '0')) return 'none';
  if (reads.every(key => values.get(key) === '1')) {
    if (post === '0') return 'ro';
    if (post === '1') return 'rw';
  }
  return 'unknown';
}

// An ordinary local volume: Driver "local" and no driver options. A local
// volume with options such as type=none,o=bind is a host bind.
export function volumeIsSafe(volume) {
  const options = volume && volume.Options;
  const emptyOptions = options == null ||
    (typeof options === 'object' && !Array.isArray(options) && Object.keys(options).length === 0);
  if (!volume || volume.Driver !== 'local' || !emptyOptions) return false;
  return true;
}

// The container has the exact workspace label and the exact Compose project
// label, and mounts the named volume `name` at a session root.
export function ownsSessionVolume(container, workspace, project, name) {
  const labels = labelsOf(container);
  const mounts = container && container.Mounts;
  const owned = labels &&
    labels['devcontainer.local_folder'] === workspace &&
    labels['com.docker.compose.project'] === project &&
    Array.isArray(mounts) && mounts.some((mount) =>
      mount && mount.Type === 'volume' &&
      mount.Name === name && SESSION_ROOTS.has(mount.Destination));
  if (!owned) return false;
  return true;
}

// The container mounts the named volume `name` and has the exact workspace
// label and the exact Compose project label. A container that does not
// mount the volume as a named volume fails too, so the proof never rests on
// the Docker filter alone.
export function volumeUserIsOwner(container, workspace, project, name) {
  const labels = labelsOf(container);
  const mounts = container && container.Mounts;
  const usesVolume = Array.isArray(mounts) && mounts.some((mount) =>
    mount && mount.Type === 'volume' && mount.Name === name);
  if (!usesVolume) return false;
  const sameOwner = labels &&
    labels['devcontainer.local_folder'] === workspace &&
    labels['com.docker.compose.project'] === project;
  if (!sameOwner) return false;
  return true;
}

// The container has the exact workspace label and the exact Compose project
// label.
export function containerIsOwned(container, workspace, project) {
  const labels = labelsOf(container);
  const owned = labels &&
    labels['devcontainer.local_folder'] === workspace &&
    labels['com.docker.compose.project'] === project;
  if (!owned) return false;
  return true;
}

// The container is a managed sidecar of the Compose project: it has no
// workspace label, and its service is in AUXILIARY_SERVICES.
export function isAuxiliaryContainer(container, project) {
  const labels = labelsOf(container);
  const auxiliary = labels &&
    labels['com.docker.compose.project'] === project &&
    !labels['devcontainer.local_folder'] &&
    AUXILIARY_SERVICES.has(labels['com.docker.compose.service']);
  if (!auxiliary) return false;
  return true;
}
