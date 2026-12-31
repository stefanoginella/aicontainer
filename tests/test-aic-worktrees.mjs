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

test('storage resists path reuse, missing data, interrupted creation and concurrent starts', t => {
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
  case 'run --rm': break;
  default: process.exit(1);
}
`, { mode: 0o700 });
  const call = (action, arg = '', extra = '', env = {}) =>
    spawnSync(process.execPath, [cli, 'worktrees', action, name, arg, extra], {
      cwd: root, encoding: 'utf8',
      env: { ...process.env, XDG_STATE_HOME: state, PATH: state + ':' + process.env.PATH, ...env },
    });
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
