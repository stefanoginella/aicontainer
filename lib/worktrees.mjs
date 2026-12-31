// Host-only worktree storage. Never infer ownership from a Compose name.
import fs from 'node:fs';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { readCheckedFile } from './checked-file.mjs';
import { release, review, importReview } from './worktree-review.mjs';
import { volumeIsSafe } from './docker-inspect.mjs';

const busybox = 'busybox@sha256:fd8d9aa63ba2f0982b5304e1ee8d3b90a210bc1ffb5314d980eb6962f1a9715d';
const isolation = ['--rm', '--network=none', '--read-only', '--cap-drop=ALL',
  '--security-opt=no-new-privileges:true', '--pids-limit=64'];
const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const projectPattern = /^aic-[a-z0-9_-]{1,32}-[a-f0-9]{12}$/;

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function docker(...args) {
  const result = spawnSync('docker', args, { timeout: 120000, encoding: 'utf8' });
  check(result.status === 0, 'Docker could not complete ' + args[0] + ' ' + args[1]);
  return result.stdout.trim();
}

function atomic(file, data) {
  const tmp = file + '.' + randomUUID();
  fs.writeFileSync(tmp, data, { mode: 0o600, flag: 'wx', flush: true });
  fs.renameSync(tmp, file);
}

const stat = p => fs.lstatSync(p, { throwIfNoEntry: false });
function gitIdentity() {
  const info = fs.lstatSync('.git', { bigint: true });
  check(info.isDirectory(), 'a real Git directory is required');
  return [info.dev, info.ino, info.birthtimeNs].join(':');
}

function stateDir(create, external) {
  const home = process.env.XDG_STATE_HOME || path.join(process.env.HOME, '.local/state');
  const dir = path.join(home, 'aicontainer/worktrees');
  check(path.isAbsolute(dir), 'use an absolute host state directory');
  let parent = dir;
  while (!stat(parent)) parent = path.dirname(parent);
  const actual = path.resolve(fs.realpathSync.native(parent), path.relative(parent, dir));
  check((external || !within(actual, process.cwd())) && !within(actual, path.resolve(process.env.HOME, '.config/aicontainer')),
    'keep worktree state outside agent mounts');
  if (create) fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  const info = stat(dir);
  if (info) check(info.isDirectory() && info.uid === process.getuid() && !(info.mode & 0o077),
    'worktree state must be a private host directory');
  return dir;
}

function within(file, parent) {
  return parent === '/' || file === parent || file.startsWith(parent + '/');
}

function readRecord(file, project) {
  const info = fs.lstatSync(file, { bigint: true, throwIfNoEntry: false });
  if (!info) return null;
  check(info.isFile() && info.nlink === 1n && info.size <= 65536n, 'unsafe worktree state file');
  const r = JSON.parse(readCheckedFile(file, info));
  check(typeof r.root === 'string' && path.isAbsolute(r.root) &&
    typeof r.git === 'string' && typeof r.daemon === 'string' &&
    r.project === project && projectPattern.test(project) && uuid.test(r.id) &&
    r.volume === project + '_aic-worktrees' && /^[1-9]\d*:\d+$/.test(r.owner),
    'invalid worktree record');
  return r;
}

function daemonID() {
  const id = docker('info', '--format', '{{.ID}}');
  check(/^[a-zA-Z0-9:-]+$/.test(id), 'cannot identify the Docker daemon');
  return id;
}

function present(volume) {
  return docker('volume', 'ls', '--filter', 'name=' + volume, '--format', '{{.Name}}')
    .split('\n').includes(volume);
}

export function matchesVolume(v, r) {
  return volumeIsSafe(v) && Object.hasOwn(v, 'Options') && v.Name === r.volume &&
    v.Labels?.['io.aicontainer.project'] === r.project &&
    v.Labels?.['io.aicontainer.worktrees'] === r.id;
}

function verify(r) {
  check(r.daemon === daemonID(), 'select the original Docker daemon for ' + r.id);
  check(present(r.volume), 'missing worktree storage. Check Docker, then use aic worktree reset ' + r.id);
  const v = JSON.parse(docker('volume', 'inspect', '--format', '{{json .}}', r.volume));
  check(matchesVolume(v, r), 'unsafe or replaced worktree volume. Preserve it and check aic worktree list');
}

function verifyCheckout(r) {
  check(r.root === process.cwd() && r.git === gitIdentity(),
    'checkout identity changed. Use aic worktree recover ' + r.id);
}

function initialize(file, project, owner) {
  check(/^[1-9]\d*:\d+$/.test(owner), 'invalid worktree owner');
  let r = readRecord(file, project);
  if (!r) {
    const volume = project + '_aic-worktrees';
    check(!present(volume), 'unrecognized worktree volume. Restore host records before startup');
    r = { project, volume, owner, root: process.cwd(), git: gitIdentity(), daemon: daemonID(), id: randomUUID() };
    // Persist the intent first. A failed create cannot adopt another volume.
    atomic(file, JSON.stringify(r));
    docker('volume', 'create', '--driver', 'local', '--label', 'io.aicontainer.project=' + project,
      '--label', 'io.aicontainer.worktrees=' + r.id, volume);
  }
  verifyCheckout(r);
  verify(r);
  const repair = r.owner !== owner;
  if (repair) check(!docker('ps', '-aq', '--filter', 'volume=' + r.volume),
    'stop all worktree users with aic down before changing the runtime user');
  docker('run', ...isolation, '--cap-add=CHOWN', '--cap-add=FOWNER', '--cap-add=DAC_OVERRIDE',
    '--mount', 'type=volume,volume-nocopy,src=' + r.volume + ',dst=/v', busybox,
    'sh', '-ec', repair
      ? 'chown -hR "$1" /v && chmod 700 /v && test "$(stat -c %u:%g /v)" = "$1"'
      : 'chown "$1" /v && chmod 700 /v', 'sh', owner);
  if (repair) atomic(file, JSON.stringify({ ...r, owner }));
}


// A managed start can still create a container after its initializer exits.
// Keep the launcher PID until the OS confirms that the process is gone.
function reserve(file, pid, editor) {
  check(/^[1-9]\d*$/.test(pid), 'cannot identify the start process');
  if (editor) {
    // Dev Containers can put one or more sh processes around initialize.
    for (let depth = 0; depth < 12; depth++) {
      const probe = spawnSync('/bin/ps', ['-o', 'ppid=', '-o', 'comm=', '-p', pid], { encoding: 'utf8' });
      const row = probe.stdout?.trim().match(/^(\d+)\s+(.+)$/);
      if (!row || !/\/(?:ba|da|z)?sh$|^(?:ba|da|z)?sh$/.test(row[2]) || row[1] === '1') break;
      pid = row[1];
    }
  }
  atomic(file + '.start-' + pid, pid);
}

function noStart(file) {
  const prefix = path.basename(file) + '.start-';
  for (const entry of fs.readdirSync(path.dirname(file))) {
    if (!entry.startsWith(prefix)) continue;
    const pid = Number(entry.slice(prefix.length));
    check(Number.isSafeInteger(pid) && pid > 1, 'uncertain editor startup');
    try {
      process.kill(pid, 0);
    } catch (error) {
      if (error.code !== 'ESRCH') throw error;
      fs.unlinkSync(path.join(path.dirname(file), entry));
      continue;
    }
    throw new Error('managed startup pending. Wait for Dev Containers to exit');
  }
}

function stopped(file, r) {
  noStart(file);
  verifyCheckout(r);
  verify(r);
  check(!docker('ps', '-aq', '--filter', 'label=com.docker.compose.project=' + r.project),
    'run aic down before import');
  const containers = docker('ps', '-aq');
  for (const cid of containers.split('\n').filter(Boolean)) {
    const mounts = JSON.parse(docker('inspect', '--format', '{{json .Mounts}}', cid));
    for (const mount of mounts) {
      let source = mount.Source?.replace(/^\/(?:host_mnt|run\/desktop\/mnt\/host)\//, '/');
      if (mount.Type === 'bind') {
        check(path.isAbsolute(source), 'unknown bind source');
        if (stat(source)) source = fs.realpathSync.native(source);
      }
      check(mount.Name !== r.volume &&
        !(mount.Type === 'bind' && (within(r.root, source) || within(source, r.root))),
        'another container mounts the checkout or private storage');
    }
  }
}

function projects(dir) {
  if (!stat(dir)) return [];
  return fs.readdirSync(dir).filter(name => name.endsWith('.json') && projectPattern.test(name.slice(0, -5)))
    .map(name => readRecord(path.join(dir, name), name.slice(0, -5)));
}

function recover(r) {
  verify(r);
  const result = spawnSync('docker', ['run', ...isolation, process.stdin.isTTY ? '-it' : '-i',
    '--user', r.owner, '--memory=512m', '--cpus=1', '--workdir=/worktrees',
    '--mount', 'type=volume,readonly,volume-nocopy,src=' + r.volume + ',dst=/worktrees',
    '--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=128m', '--entrypoint=/usr/bin/env', release,
    '-i', 'HOME=/tmp', 'PATH=/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM=1', 'GIT_ALLOW_PROTOCOL=', '/bin/sh'],
  { stdio: 'inherit' });
  check(result.status === 0, 'worktree recovery failed');
}

function clearRecord(file, r) {
  const dir = path.dirname(file);
  for (const entry of fs.readdirSync(dir)) {
    if (entry.startsWith(r.id + '-') && /^[a-f0-9]{40}\.(json|bundle)$/.test(entry.slice(r.id.length + 1))) {
      fs.unlinkSync(path.join(dir, entry));
    }
  }
  fs.unlinkSync(file);
}

function fingerprint(r, discard) {
  const args = ['run', ...isolation, '--user', r.owner,
    '--mount', 'type=volume,readonly,volume-nocopy,src=' + r.volume + ',dst=/v'];
  const empty = docker(...args, busybox, 'sh', '-ec', `
    cd /v
    test -r . && test -x .
    for entry in * .[!.]* ..?*; do
      if test -e "$entry" || test -L "$entry"; then echo data; exit 0; fi
    done
    echo empty`);
  if (empty === 'empty') return empty;
  check(empty === 'data' && discard,
    'private worktree data exists. Review it first or add --discard-worktrees');
  // Include ignored files, dotfiles and unregistered data. Never follow links.
  const digest = docker(...args, '--memory=256m', '--entrypoint=/usr/bin/timeout', release,
    '90', '/usr/bin/python3', '-I', '-c', `
import hashlib, os, stat
h = hashlib.sha256()
def visit(name):
    s = os.lstat(name)
    h.update(repr((name, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)).encode())
    if stat.S_ISDIR(s.st_mode):
        for entry in sorted(os.listdir(name)):
            visit(os.path.join(name, entry))
    elif stat.S_ISREG(s.st_mode):
        with open(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            h.update(hashlib.file_digest(f, "sha256").digest())
    elif stat.S_ISLNK(s.st_mode):
        h.update(repr(os.readlink(name)).encode())
visit("/v")
print(h.hexdigest())`);
  check(/^[0-9a-f]{64}$/.test(digest), 'cannot verify private worktree contents');
  return digest;
}

function beginDestroy(file, project, discard, pid) {
  noStart(file);
  const r = readRecord(file, project);
  if (!r) {
    let exists;
    try {
      exists = present(project + '_aic-worktrees');
    } catch {
      throw new Error(`could not verify removal of project volumes '${project}_aic-sessions' and '${project}_aic-sanitized-seed'. Docker volume listing failed before teardown`);
    }
    check(!exists, 'unrecognized worktree volume. Restore host records');
    return { pid };
  }
  verifyCheckout(r);
  verify(r);
  return { pid, id: r.id, before: fingerprint(r, discard) };
}

function finishDestroy(file, project, pending) {
  const r = readRecord(file, project);
  check(r?.id === pending.id, 'worktree storage changed during destroy');
  if (!r) return;
  verifyCheckout(r);
  verify(r);
  check(!docker('ps', '-aq', '--filter', 'volume=' + r.volume), 'another container still uses the task volume');
  check(fingerprint(r, true) === pending.before, 'task files changed during destroy. Storage preserved');
  verify(r);
  docker('volume', 'rm', r.volume);
  check(!present(r.volume), 'could not verify worktree deletion');
  clearRecord(file, r);
}

export function worktrees(action, project, arg, extra) {
  try {
    const external = ['list', 'recover', 'reset'].includes(action);
    const dir = stateDir(!['status', 'list', 'recover'].includes(action), external);
    if (action === 'list') {
      for (const r of projects(dir)) console.log(r.id, r.volume, JSON.stringify(r.root));
      return 0;
    }
    if (external) {
      const matches = projects(dir).filter(r => r.id === arg);
      check(uuid.test(arg) && matches.length === 1, 'unknown or ambiguous storage ID. Run aic worktree list');
      project = matches[0].project;
    }
    check(projectPattern.test(project), 'invalid worktree project');
    const file = path.join(dir, project + '.json');
    if (action === 'status') {
      console.log(readRecord(file, project)?.id || '');
      return 0;
    }
    const lock = file + '.lock';
    const pending = path.join(lock, 'destroy');
    if (action === 'abort' || action === 'finish') {
      const data = JSON.parse(readCheckedFile(pending, fs.lstatSync(pending, { bigint: true })));
      check(data.pid === arg, 'another process owns the destroy lock');
      if (action === 'finish') finishDestroy(file, project, data);
      fs.unlinkSync(pending);
      fs.rmdirSync(lock);
      return 0;
    }
    check(!stat(lock), 'worktree operation in progress. Check ' + lock);
    fs.mkdirSync(lock, { mode: 0o700 });
    let keep = false;
    try {
      if (action === 'initialize') initialize(file, project, arg);
      else if (action === 'reserve') reserve(file, arg, extra === 'editor');
      else if (action === 'begin') {
        const data = beginDestroy(file, project, arg === '1', extra);
        atomic(pending, JSON.stringify(data));
        keep = true;
      } else {
        const r = readRecord(file, project);
        check(r, 'no private storage. Run aic up first');
        if (external) {
          check(r.id === arg, 'storage ID changed');
          if (action === 'recover') recover(r);
          else {
            noStart(file);
            check(r.daemon === daemonID() && !present(r.volume), 'reset requires missing storage on the original daemon');
            clearRecord(file, r);
          }
        } else {
          verifyCheckout(r);
          verify(r);
          if (action === 'review') review(dir, r, arg, extra, atomic);
          else if (action === 'import') {
            stopped(file, r);
            importReview(dir, r, arg, extra, () => stopped(file, r));
          } else throw new Error('unknown worktree operation');
        }
      }
    } finally {
      if (!keep) fs.rmdirSync(lock);
    }
    return 0;
  } catch (error) {
    console.error('aic: ' + JSON.stringify(error.message));
    return 1;
  }
}
