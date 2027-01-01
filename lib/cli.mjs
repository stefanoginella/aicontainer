// Entry point for the small host-side helpers that aic runs:
//
//   node lib/cli.mjs <subcommand> args...
//
// Each subcommand keeps the stdout, stderr, and exit-status contract of the
// aic function that calls it; the comments below name that function. The
// logic lives in the modules it imports, so the tests import it directly.
//
// One entry point that always runs, rather than a "run when main" check in
// each module: Node before 24 has no import.meta.main, so that check compares
// paths, and a module that silently did nothing would exit 0, which the volume
// and ownership callers read as a pass. An unknown subcommand or a wrong
// argument count exits 2. An unexpected error stays uncaught, so Node prints
// it and exits 1.
//
// lib/validate-cli.mjs stays separate: aic names it in its own MANAGED
// finding, and the validator must fail closed on its own.

import fs from 'node:fs';
import { worktrees } from './worktrees.mjs';

import { dockerfileBase } from './dockerfile-base.mjs';
import { volumeIsSafe, ownsSessionVolume, volumeUserIsOwner, containerIsOwned, isAuxiliaryContainer, socketProxyMode, bindMountReport } from './docker-inspect.mjs';
import { composeNameConflict, createGitControlFiles } from './project-identity.mjs';
import { hashValidationInputs } from './trust-hash.mjs';
import { composeServiceHasBuild, parseJsonc } from './validate.mjs';
import { vscodeSettingsBlock } from './vscode-settings.mjs';

// A docker inspect check: the first argument is the inspect JSON. Exit 0 when
// the check holds, 1 when it does not, 2 when the JSON does not parse.
const inspectCheck = check => (json, ...rest) => {
  let value;
  try { value = JSON.parse(json); } catch (_) { return 2; }
  return check(value, ...rest) ? 0 : 1;
};

const COMMANDS = {
  worktrees: [4, worktrees],
  // Report the final stage's literal pin, or atomically apply a reviewed bump.
  'dockerfile-base': [4, (...args) => {
    process.stdout.write(dockerfileBase(...args));
    return 0;
  }],
  // check_devcontainer_project_name: <expected> <managed>. Prints '' or the
  // conflicting source that composeNameConflict() returns.
  'compose-name-conflict': [2, (expected, managed) => {
    process.stdout.write(composeNameConflict(expected, process.env, managed));
    return 0;
  }],
  // ensure_git_control_paths: no output; non-zero when a file cannot be created.
  'git-control-files': [0, () => {
    createGitControlFiles();
    return 0;
  }],
  // Older projects can omit either selection. Ignore keys in editor settings.
  'selection': [1, key => {
    if (key !== 'AIC_TOOLS' && key !== 'AIC_SHELL') return 2;
    let config;
    try {
      config = parseJsonc(fs.readFileSync('.devcontainer/devcontainer.json', 'utf8')).value;
    } catch {
      return 1;
    }
    const value = config?.containerEnv?.[key];
    if (value === undefined) return 0;
    if (typeof value !== 'string' || /[\x00-\x1f]/.test(value)) return 1;
    process.stdout.write(value);
    return 0;
  }],
  // build_vscode_settings_block: the block on stdout, one warning per
  // ignored managed key on stderr, and the status of vscodeSettingsBlock().
  'vscode-settings': [2, (file, templateFile) => {
    const { status, block, ignored } = vscodeSettingsBlock(file, templateFile);
    for (const key of ignored) {
      process.stderr.write(`aic: ignoring vscode-settings.json key managed by aic: ${key}\n`);
    }
    process.stdout.write(block);
    return status;
  }],
  // hash_validation_inputs: the hex digest, with no newline.
  'trust-hash': [1, resolved => {
    process.stdout.write(hashValidationInputs(resolved));
    return 0;
  }],
  // build_devcontainer_image: <resolved Compose JSON file> <service>. Prints
  // `build` or `none` and exits 0. A file that does not parse exits 2 with no
  // output. The caller accepts only these two exact words with exit 0, so a
  // Node load error (exit 1) never reads as "no build".
  'service-has-build': [2, (file, service) => {
    let has;
    try { has = composeServiceHasBuild(fs.readFileSync(file, 'utf8'), service); } catch (_) { return 2; }
    process.stdout.write(has ? 'build' : 'none');
    return 0;
  }],
  // docker_volume_metadata_is_safe
  'volume-safe': [1, inspectCheck(volumeIsSafe)],
  'bind-mounts': [1, kind => {
    let rows;
    try { rows = bindMountReport(kind, JSON.parse(fs.readFileSync(0, 'utf8'))); } catch (_) { return 2; }
    if (rows === null) return 2;
    process.stdout.write(rows);
    return 0;
  }],
  // The proxy environment can contain private values. Read it on stdin and
  // emit only the bounded mode token.
  'socket-proxy-mode': [0, () => {
    let env;
    try { env = JSON.parse(fs.readFileSync(0, 'utf8')); } catch (_) { return 2; }
    process.stdout.write(socketProxyMode(env));
    return 0;
  }],
  // legacy_session_volume_owned_by_workspace: <json> <workspace> <project> <volume>
  'owns-session-volume': [4, inspectCheck(ownsSessionVolume)],
  'volume-user-is-owner': [4, inspectCheck(volumeUserIsOwner)],
  // stop_owned_stack_named: <json> <workspace> <project>, then <json> <project>
  'container-owned': [3, inspectCheck(containerIsOwned)],
  'auxiliary-container': [2, inspectCheck(isAuxiliaryContainer)],
};

const [subcommand, ...args] = process.argv.slice(2);
const command = Object.hasOwn(COMMANDS, subcommand ?? '') ? COMMANDS[subcommand] : null;
if (!command || args.length !== command[0]) {
  process.stderr.write(`aic: lib/cli.mjs: unknown subcommand or wrong argument count: ${String(subcommand)}\n`);
  process.exitCode = 2;
} else {
  process.exitCode = command[1](...args);
}
