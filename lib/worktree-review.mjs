// The reader has no host mounts. The verifier has no repository mount.
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readCheckedFile } from './checked-file.mjs';

// Multi-platform release index for v0.16.2. Project images must never run here.
export const release = 'ghcr.io/stefanoginella/aicontainer@sha256:d027955b7fcd109f114a4ff0c10378041cbbac7dfc96748b3ffe5d5113eaeaf1';
const limit = 64 * 1024 * 1024;
const hash = data => createHash('sha256').update(data).digest('hex');
const oid = /^[0-9a-f]{40}$/;

function requireTrue(ok, message) {
  if (!ok) throw new Error(message);
}

function isolated(action, arg, record, input) {
  const script = fs.readFileSync(new URL('./worktree-transfer.py', import.meta.url), 'utf8');
  const reader = action === 'read';
  const args = ['run', '--rm', '-i', '--network=none', '--read-only', '--cap-drop=ALL',
    '--security-opt=no-new-privileges:true', '--pids-limit=64', '--memory=768m', '--memory-swap=768m',
    '--cpus=1', '--ulimit', 'fsize=268435456:268435456', '--log-driver=none',
    '--user', reader ? record.owner : '65534:65534', '--workdir=/tmp',
    '--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=384m,mode=1777'];
  if (reader) args.push('--mount', 'type=volume,readonly,volume-nocopy,src=' + record.volume + ',dst=/worktrees');
  args.push('--entrypoint=/usr/bin/timeout', release, '-k', '5', '90', '/usr/bin/python3', '-I', '-c', script, action, arg);
  const result = spawnSync('docker', args, { input, timeout: 120000, maxBuffer: limit });
  requireTrue(result.status === 0 && !result.error && result.stdout.length > 0 && result.stdout.length <= limit,
    'worktree ' + action + ' failed. Check the release image, history, base and transfer limits');
  return result.stdout;
}

function header(bundle) {
  const match = /^# v2 git bundle\n([a-f0-9]{40}) refs\/heads\/task\/([A-Za-z0-9][A-Za-z0-9_-]{0,63})\n\nPACK/
    .exec(bundle.subarray(0, 256).toString('latin1'));
  requireTrue(match, 'invalid worktree bundle');
  return { tip: match[1], name: match[2] };
}

function binding(record, bundle, base) {
  const { id, root, daemon, project, volume, git } = record;
  return { id, root, daemon, project, volume, git, ...header(bundle), base, digest: hash(bundle) };
}

export function review(dir, record, name, base, atomic) {
  requireTrue(oid.test(base) && /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(name), 'invalid base or task');
  const bundle = isolated('read', name, record);
  const meta = binding(record, bundle, base);
  requireTrue(meta.name === name, 'unexpected task ref');
  const file = path.join(dir, record.id + '-' + meta.tip);
  // A new review of this tip supersedes the last one, even if interrupted.
  fs.rmSync(file + '.json', { force: true });
  const report = isolated('review', base, record, bundle);
  requireTrue(report.toString().startsWith('Base ' + base + '\nTip ' + meta.tip + '\n') &&
    report.toString().endsWith('End of review ' + meta.tip + '\n'), 'incomplete review');
  atomic(file + '.bundle', bundle);
  for (let offset = 0; offset < report.length;) {
    const n = fs.writeSync(1, report, offset, report.length - offset);
    requireTrue(n > 0, 'incomplete review output');
    offset += n;
  }
  atomic(file + '.json', JSON.stringify(meta));
}

const info = file => fs.lstatSync(file, { throwIfNoEntry: false });
function checkTree(file, device) {
  const s = info(file);
  if (!s) return;
  requireTrue(s.dev === device && (s.isDirectory() || (s.isFile() && s.nlink === 1)),
    'redirected or unsafe Git storage: ' + file);
  if (s.isDirectory()) {
    for (const entry of fs.readdirSync(file)) checkTree(path.join(file, entry), device);
  }
}

export function checkStorage(root) {
  const dir = path.join(root, '.git');
  const s = info(dir);
  requireTrue(s?.isDirectory() && s.dev === info(root).dev, 'unsupported Git directory');
  for (const child of ['HEAD', 'objects', 'refs', 'logs', 'packed-refs', 'config', 'config.worktree', 'commondir']) {
    checkTree(path.join(dir, child), s.dev);
  }
  for (const child of ['objects', 'objects/pack', 'refs', 'refs/heads']) {
    requireTrue(info(path.join(dir, child))?.isDirectory(), 'unsupported Git storage layout');
  }
  for (const child of ['objects/info/alternates', 'objects/info/http-alternates', 'info/grafts',
    'shallow', 'reftable', 'refs/replace', 'worktrees']) {
    requireTrue(!info(path.join(dir, child)), 'unsupported Git storage: ' + child);
  }
  requireTrue(!fs.readdirSync(path.join(dir, 'objects/pack')).some(f => f.endsWith('.promisor')),
    'partial clones are unsupported');
  requireTrue(/^\.\n?$/.test(fs.readFileSync(path.join(dir, 'commondir'), 'utf8')), 'invalid Git commondir');
  return dir;
}

// Use a clean Git directory so no host repository configuration, remotes,
// attributes, hooks, index or working files participate in the import.
export function installPack(root, temp, base, tip, branch, pack, recheck) {
  const dir = checkStorage(root);
  const ref = 'refs/heads/' + branch;
  requireTrue(/^[A-Za-z0-9_][A-Za-z0-9_.\/-]*$/.test(branch), 'invalid branch name');
  const env = { PATH: '/usr/bin:/bin', HOME: temp, LC_ALL: 'C', GIT_CONFIG_GLOBAL: '/dev/null',
    GIT_CONFIG_NOSYSTEM: '1', GIT_ALLOW_PROTOCOL: '', GIT_TERMINAL_PROMPT: '0',
    GIT_NO_REPLACE_OBJECTS: '1', GIT_NO_LAZY_FETCH: '1', GIT_OPTIONAL_LOCKS: '0' };
  function git(args, input) {
    const result = spawnSync('git', ['-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
      '-c', 'gc.auto=0', '-c', 'maintenance.auto=false', '-c', 'core.logAllRefUpdates=false', ...args],
    { input, env, cwd: temp, timeout: 90000, maxBuffer: limit });
    requireTrue(result.status === 0 && !result.error, 'host Git refused ' + args[0]);
    return result.stdout.toString().trim();
  }
  git(['init', '--bare', '--template=', '-q', '.']);
  git(['check-ref-format', ref]);
  for (const config of ['config', 'config.worktree']) {
    const keys = git(['config', '--no-includes', '--file', path.join(dir, config), '--name-only', '--list']);
    requireTrue(!/^(?:include(?:if)?\.|extensions\.(?!worktreeconfig$)|remote\..*\.promisor)/im.test(keys),
      'unsupported Git storage configuration');
  }
  function checkDestination() {
    requireTrue(!info(path.join(dir, ref)), 'branch already exists');
    const head = fs.readFileSync(path.join(dir, 'HEAD'), 'utf8').trim();
    if (oid.test(head)) return;
    const current = /^ref:\s*(refs\/heads\/\S+)$/.exec(head)?.[1];
    requireTrue(current, 'unsupported host HEAD');
    git(['check-ref-format', current]);
    requireTrue(current.toLowerCase() !== ref.toLowerCase(), 'branch is checked out');
    // A second symbolic ref can point to an unborn destination.
    const file = path.join(dir, current);
    if (info(file)) requireTrue(oid.test(fs.readFileSync(file, 'utf8').trim()), 'indirect host HEAD');
  }
  checkDestination();
  const packed = path.join(dir, 'packed-refs');
  if (info(packed)) fs.copyFileSync(packed, path.join(temp, 'packed-refs'));
  env.GIT_OBJECT_DIRECTORY = path.join(dir, 'objects');
  requireTrue(git(['cat-file', '-t', base]) === 'commit', 'base missing on host');
  git(['index-pack', '--stdin', '--strict'], pack);
  git(['merge-base', '--is-ancestor', base, tip]);
  git(['fsck', '--strict', '--full', '--no-reflogs', '--no-dangling', tip]);
  recheck();
  checkStorage(root);
  checkDestination();
  // Only this freshly created, trusted link joins the two repositories.
  // Git locks the real destination. Its expected old value must be absent.
  const heads = path.join(temp, 'refs/heads');
  fs.rmdirSync(heads);
  fs.symlinkSync(path.join(dir, 'refs/heads'), heads);
  git(['update-ref', '--no-deref', ref, tip, '']);
}

function snapshot(file, maximum) {
  const stat = fs.lstatSync(file, { bigint: true, throwIfNoEntry: false });
  requireTrue(stat?.isFile() && stat.nlink === 1n && stat.size <= maximum,
    'no complete review for this commit. Run aic worktree review first');
  return readCheckedFile(file, stat);
}

export function importReview(dir, record, tip, branch, recheck) {
  requireTrue(oid.test(tip), 'use the full reviewed commit ID');
  const file = path.join(dir, record.id + '-' + tip);
  const meta = JSON.parse(snapshot(file + '.json', 65536));
  const bundle = snapshot(file + '.bundle', limit);
  requireTrue(meta.tip === tip && oid.test(meta.base) && bundle.length <= limit &&
    JSON.stringify(meta) === JSON.stringify(binding(record, bundle, meta.base)), 'review snapshot changed');
  const pack = isolated('transfer', meta.base, record, bundle);
  const temp = fs.mkdtempSync(path.join(dir, 'import-'));
  try {
    recheck();
    installPack(record.root, temp, meta.base, tip, branch, pack, recheck);
  } finally {
    fs.rmSync(temp, { recursive: true, force: true });
  }
  fs.unlinkSync(file + '.json');
  fs.unlinkSync(file + '.bundle');
  console.log('Created refs/heads/' + branch + ' at ' + tip);
}
