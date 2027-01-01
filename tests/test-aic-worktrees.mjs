import test from 'node:test';
import assert from 'node:assert/strict';
import { matchesVolume } from '../lib/worktrees.mjs';
import { importReview, installPack, checkStorage } from '../lib/worktree-review.mjs';
import { execFileSync, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { fileURLToPath } from 'node:url';

test('worktree volume requires exact ownership and local storage', () => {
  const record = { project: 'project', volume: 'volume', id: 'random' };
  const good = { Driver: 'local', Name: 'volume', Options: null,
    Labels: { 'io.aicontainer.project': 'project', 'io.aicontainer.worktrees': 'random' } };
  assert.ok(matchesVolume(good, record));
  for (const change of [{ Driver: 'other' }, { Name: 'another' }, { Options: { device: '/' } },
    { Labels: {} }, { Labels: { ...good.Labels, 'io.aicontainer.project': 'other' } },
    { Labels: { ...good.Labels, 'io.aicontainer.worktrees': 'other' } }]) {
    assert.equal(matchesVolume({ ...good, ...change }, record), false);
  }
});

function project(t) {
  const parent = fs.mkdtempSync(path.join(os.tmpdir(), 'aic-review-'));
  t.after(() => fs.rmSync(parent, { recursive: true, force: true }));
  const root = path.join(parent, 'repo');
  fs.mkdirSync(root);
  const git = (...args) => execFileSync('git', ['-c', 'user.name=Test', '-c', 'user.email=a@b',
    '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', ...args], { cwd: root });
  git('init', '-q');
  fs.writeFileSync(root + '/.git/commondir', '.\n');
  fs.writeFileSync(root + '/.git/config.worktree', '');
  git('commit', '-qm', 'base', '--allow-empty');
  const base = git('rev-parse', 'HEAD').toString().trim();
  return { root, git, base, temp: () => fs.mkdtempSync(path.join(parent, 'temp-')) };
}

test('import creates only a new branch and ignores hostile host settings', t => {
  const { root, git, base, temp } = project(t);
  git('commit', '-qm', 'another host branch also has this commit', '--allow-empty');
  const tip = git('rev-parse', 'HEAD').toString().trim();
  const pack = git('pack-objects', '--stdout', '--revs', '--all');
  const index = fs.readFileSync(root + '/.git/index');
  git('config', 'core.hooksPath', root);
  fs.writeFileSync(root + '/reference-transaction', '#!/bin/sh\nexit 1\n', { mode: 0o755 });
  const create = branch => installPack(root, temp(), base, tip, branch, pack, () => {});
  assert.throws(() => installPack(root, temp(), base, tip, 'review/interrupted', pack, () => {
    throw new Error('conflicting writer');
  }), /conflicting writer/);
  assert.equal(fs.existsSync(root + '/.git/refs/heads/review/interrupted'), false);
  create('review/task');
  assert.equal(git('rev-parse', 'review/task').toString().trim(), tip);
  assert.throws(() => create('review/task'));
  assert.throws(() => create('bad/../path'));
  assert.deepEqual(fs.readFileSync(root + '/.git/index'), index);
});

test('import refuses an unborn destination even through a symbolic branch', t => {
  const { root, git, base, temp } = project(t);
  const pack = git('pack-objects', '--stdout', '--all');
  const attempt = () => installPack(root, temp(), base, base, 'review/new', pack, () => {});
  git('symbolic-ref', 'HEAD', 'refs/heads/review/new');
  assert.throws(attempt, /checked out/);
  git('symbolic-ref', 'refs/heads/current-alias', 'refs/heads/review/new');
  git('symbolic-ref', 'HEAD', 'refs/heads/current-alias');
  assert.throws(attempt, /indirect host HEAD/);
  assert.equal(fs.existsSync(root + '/.git/refs/heads/review/new'), false);
});

test('reject redirected objects, refs, logs and alternate storage', t => {
  const { root } = project(t);
  for (const leaf of ['objects/pack', 'refs/heads', 'logs/refs']) {
    const file = path.join(root, '.git', leaf);
    fs.renameSync(file, file + '.old');
    fs.symlinkSync(file + '.old', file);
    assert.throws(() => checkStorage(root), /unsafe/);
    fs.unlinkSync(file);
    fs.renameSync(file + '.old', file);
  }
  fs.writeFileSync(root + '/.git/objects/info/alternates', '/tmp');
  assert.throws(() => checkStorage(root), /unsupported/);
});

function storage(t) {
  const { root, temp } = project(t);
  const name = 'aic-test-0123456789ab';
  const state = temp();
  const file = path.join(state, 'aicontainer/worktrees', name + '.json');
  const volume = state + '/physical';
  const cli = fileURLToPath(new URL('../lib/cli.mjs', import.meta.url));
  fs.writeFileSync(state + '/docker', `#!/usr/bin/env node
const fs = require('node:fs');
const volume = process.env.XDG_STATE_HOME + '/physical';
const args = process.argv.slice(2);
switch (args.slice(0, 2).join(' ')) {
  case 'info --format': console.log('local'); break;
  case 'volume ls': if (fs.existsSync(volume)) console.log(args[3].slice(5)); break;
  case 'volume create':
    if (process.env.INTERRUPT) process.exit(1);
    fs.writeFileSync(volume, JSON.stringify({ Driver: 'local', Name: args.at(-1), Options: null,
      Labels: Object.fromEntries([args[5], args[7]].map(label => label.split('='))) }));
    break;
  case 'volume inspect': console.log(fs.readFileSync(volume, 'utf8')); break;
  case 'run --rm': console.log('empty'); break;
  default: process.exit(1);
}
`, { mode: 0o700 });
  const call = (action, arg = '', extra = '', env = {}) =>
    spawnSync(process.execPath, [cli, 'worktrees', action, name, arg, extra], {
      cwd: root, encoding: 'utf8',
      env: { ...process.env, XDG_STATE_HOME: state, PATH: state + ':' + process.env.PATH, ...env },
    });
  return { root, state, file, volume, call };
}

test('storage resists path reuse, missing data, interrupted creation and concurrent starts', t => {
  const { root, file, volume, call } = storage(t);
  assert.equal(call('status').status, 0);
  assert.equal(fs.existsSync(path.dirname(file)), false);
  assert.equal(call('initialize', '1000:1000', '', { INTERRUPT: '1' }).status, 1);
  const lost = JSON.parse(fs.readFileSync(file)).id;
  assert.match(call('initialize', '1000:1000').stderr, /reset/);
  assert.equal(call('reset', lost).status, 0);
  assert.equal(call('initialize', '1000:1000').status, 0);
  const id = JSON.parse(fs.readFileSync(file)).id;
  assert.notEqual(id, lost);
  assert.equal(call('reset', id).status, 1);
  fs.renameSync(root + '/.git', root + '/old');
  fs.mkdirSync(root + '/.git');
  assert.match(call('initialize', '1000:1000').stderr, /recover/);
  fs.rmdirSync(root + '/.git');
  fs.renameSync(root + '/old', root + '/.git');
  assert.equal(call('reserve', String(process.pid), 'cli').status, 0);
  assert.match(call('begin', '1', '123').stderr, /startup pending/);
  assert.match(call('import', 'a'.repeat(40), 'review').stderr, /startup pending/);
  fs.writeFileSync(volume, fs.readFileSync(volume, 'utf8').replace(id, lost));
  assert.match(call('initialize', '1000:1000').stderr, /replaced/);
  assert.equal(JSON.parse(fs.readFileSync(file)).id, id);
});

test('a remount keeps the checkout identity but a copied marker cannot replace the checkout', t => {
  const { root, state, call } = storage(t);
  assert.equal(call('initialize', '1000:1000').status, 0);
  const probe = state + '/remount.mjs';
  fs.writeFileSync(probe, `
    import fs from 'node:fs';
    const stat = fs.lstatSync;
    fs.lstatSync = (file, options) => {
      const info = stat(file, options);
      if (file === '.git' && options?.bigint) info.dev++;
      return info;
    };
  `);
  assert.equal(call('initialize', '1000:1000', '', { NODE_OPTIONS: '--import=' + probe }).status, 0);
  fs.renameSync(root + '/.git', root + '/old');
  fs.mkdirSync(root + '/.git/hooks', { recursive: true });
  fs.copyFileSync(root + '/old/hooks/.aic-checkout', root + '/.git/hooks/.aic-checkout');
  assert.match(call('initialize', '1000:1000').stderr, /recover/);
});

test('upgrading preview storage requires the full original checkout identity', t => {
  const { root, file, call } = storage(t);
  assert.equal(call('initialize', '1000:1000').status, 0);
  const record = JSON.parse(fs.readFileSync(file));
  const info = fs.lstatSync(root + '/.git', { bigint: true });
  const marker = root + '/.git/hooks/.aic-checkout';
  fs.unlinkSync(marker);
  const legacy = dev => fs.writeFileSync(file, JSON.stringify({
    ...record, git: [dev, info.ino, info.birthtimeNs].join(':'),
  }));
  legacy(info.dev + 1n);
  assert.match(call('initialize', '1000:1000').stderr, /identity changed/);
  assert.equal(fs.existsSync(marker), false);
  legacy(info.dev);
  assert.equal(call('initialize', '1000:1000').status, 0);
  assert.equal(JSON.parse(fs.readFileSync(file)).id, record.id);
  assert.ok(fs.existsSync(marker));
});

test('startup and destroy records belong to one process instance', t => {
  const { file, call } = storage(t);
  const pid = String(process.pid);
  const marker = file + '.start-' + pid;
  assert.equal(call('reserve', pid, 'cli').status, 0);
  fs.writeFileSync(marker, pid);
  assert.match(call('begin', '0', pid).stderr, /startup pending/);
  for (const change of [{ start: 'earlier' }, { boot: '00000000-0000-0000-0000-000000000000' }]) {
    assert.equal(call('reserve', pid, 'cli').status, 0);
    const owner = JSON.parse(fs.readFileSync(marker));
    assert.match(call('begin', '0', pid).stderr, /startup pending/);
    fs.writeFileSync(marker, JSON.stringify({ ...owner, ...change }));
    assert.equal(call('begin', '0', pid).status, 0);
    assert.equal(fs.existsSync(marker), false);
    assert.match(call('reserve', pid, 'cli').stderr, /operation in progress/);
    assert.equal(call('abort', pid).status, 0);
  }
  assert.equal(call('reserve', pid, 'cli').status, 0);
  assert.equal(call('release', pid).status, 0);
  assert.equal(fs.existsSync(marker), false);
});

test('an interrupted helper releases its lock without displacing a live operation', t => {
  const { state, file, call } = storage(t);
  const pid = String(process.pid);
  const probe = state + '/interrupt.mjs';
  fs.writeFileSync(probe, `
    import fs from 'node:fs';
    const rename = fs.renameSync;
    fs.renameSync = (from, to) => {
      rename(from, to);
      if (to.endsWith('.lock')) process.exit(86);
    };
  `);
  assert.equal(call('initialize', '1000:1000', '', { NODE_OPTIONS: '--import=' + probe }).status, 86);
  const lock = file + '.lock';
  assert.equal(fs.readdirSync(lock).length, 1);
  assert.equal(call('reserve', pid, 'cli').status, 0);
  fs.mkdirSync(lock);
  const owner = lock + '/00000000-0000-0000-0000-000000000001';
  fs.copyFileSync(file + '.start-' + pid, owner);
  assert.match(call('initialize', '1000:1000').stderr, /operation in progress/);
  assert.ok(fs.existsSync(owner));
});

test('incomplete and redirected reviews cannot authorize an import', t => {
  const { root, base } = project(t);
  const record = { id: 'test' };
  const file = path.join(root, 'test-' + base);
  fs.writeFileSync(file + '.bundle', 'incomplete');
  const attempt = () => importReview(root, record, base, 'review/task', () => {});
  assert.throws(attempt, /no complete review/);
  fs.symlinkSync(file + '.bundle', file + '.json');
  assert.throws(attempt, /no complete review/);
  fs.unlinkSync(file + '.json');
  fs.linkSync(file + '.bundle', file + '.json');
  assert.throws(attempt, /no complete review/);
});
