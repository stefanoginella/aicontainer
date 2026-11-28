// Locate the final stage's literal release pin. Preserve the original bytes,
// including CRLF, whitespace, comments and the absence of a final newline.
import fs from 'node:fs';

const from = /^[ \t]*FROM[ \t]+(?:--platform=\S+[ \t]+)?(\S+)(?:[ \t]+AS[ \t]+[\w.-]+)?[ \t]*$/id;
const imagePrefix = 'ghcr.io/stefanoginella/aicontainer:';
const versionTag = /^v\d+\.\d+\.\d+$/;

// BuildKit takes here-document markers from whole shell words of these
// instructions. Keep quoted strings together so their contents stay data.
function heredocs(instruction) {
  if (!instruction.includes('<<') || !/^\s*(?:ONBUILD\s+)?(?:RUN|ADD|COPY)\s/i.test(instruction)) return [];
  const docs = [];
  const words = /[ \t]+|(?:[^ "'\\\t]+|\\.|"(?:[^"\\]|\\.)*"|'[^']*')+/gy;
  while (words.lastIndex < instruction.length) {
    const word = words.exec(instruction)?.[0];
    if (!word) return null;
    if (!/^\d*<</.test(word)) continue;
    const marker = /^\d*<<(-?)(['"]?)([\w.-]+)\2$/.exec(word);
    if (!marker) return null;
    docs.push({ stripTabs: marker[1] === '-', end: marker[3] });
  }
  return docs;
}

function finalPin(source) {
  const lines = [...source.matchAll(/([^\n]*?)(?:\r?\n|$)/g)];
  let escape = '\\';
  let directives = true;
  let pin = null;
  for (let i = 0; i < lines.length; i++) {
    const first = lines[i];
    const bom = i === 0 && first[1].startsWith('\xEF\xBB\xBF') ? 3 : 0;
    const line = first[1].slice(bom);
    if (directives && /^\s*#\s*(?:syntax|escape|check)\s*=/i.test(line)) {
      const directive = /^\s*#\s*escape\s*=\s*([\\\x60])\s*$/i.exec(line);
      if (directive) escape = directive[1];
      continue;
    }
    directives = false;
    if (/^\s*(?:#|$)/.test(line)) continue;
    let instruction = line;
    const parts = [{ logical: 0, physical: first.index + bom }];
    let last = line.replace(/[ \t]+$/, '');
    while (last.endsWith(escape) && !last.endsWith(escape + escape)) {
      instruction = instruction.replace(/[ \t]+$/, '').slice(0, -1);
      do { i++; } while (i < lines.length && /^\s*(?:#|$)/.test(lines[i][1]));
      if (i === lines.length) return null;
      parts.push({ logical: instruction.length, physical: lines[i].index });
      instruction += lines[i][1];
      last = lines[i][1].replace(/[ \t]+$/, '');
    }
    if (/^\s*FROM\b/i.test(instruction)) {
      pin = null;
      const match = from.exec(instruction);
      const tag = match?.[1].startsWith(imagePrefix) ? match[1].slice(imagePrefix.length) : '';
      if (tag === 'latest' || versionTag.test(tag)) {
        const start = match.indices[1][0] + imagePrefix.length;
        const part = parts.findLastIndex(p => p.logical <= start);
        // A version split across a continuation is not a literal tag in the file.
        if (!parts[part + 1] || start + tag.length <= parts[part + 1].logical) {
          pin = { tag, at: parts[part].physical + start - parts[part].logical };
        }
      }
    }
    const docs = heredocs(instruction);
    if (!docs) return { manual: true };
    for (const doc of docs) {
      do { i++; } while (i < lines.length && (doc.stripTabs ? lines[i][1].replace(/^\t+/, '') : lines[i][1]) !== doc.end);
      if (i === lines.length) return { manual: true };
    }
  }
  return pin;
}

// An empty replacement only reports the tag. For an edit, re-read the file
// after the prompt and verify the old tag before staging the replacement.
export function dockerfileBase(file, expected, replacement, output) {
  const fd = fs.openSync(file, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK);
  try {
    const stat = fs.fstatSync(fd);
    if (!stat.isFile()) throw new Error('Dockerfile.project must be a regular file');
    const source = fs.readFileSync(fd, 'latin1');
    const pin = finalPin(source);
    if (!replacement) return pin?.manual ? 'manual' : (pin?.tag ?? '');
    if (pin?.tag !== expected || !versionTag.test(replacement)) {
      throw new Error('Dockerfile.project base changed or the new release tag is invalid');
    }
    const updated = source.slice(0, pin.at) + replacement + source.slice(pin.at + expected.length);
    const staged = fs.openSync(output, 'wx', 0o600);
    try {
      fs.writeFileSync(staged, updated, 'latin1');
      fs.fchmodSync(staged, stat.mode & 0o777);
    } finally {
      fs.closeSync(staged);
    }
    const current = fs.lstatSync(file);
    if (current.dev !== stat.dev || current.ino !== stat.ino || current.ctimeMs !== stat.ctimeMs) {
      throw new Error('Dockerfile.project changed during the update');
    }
    fs.renameSync(output, file);
    return '';
  } finally {
    fs.closeSync(fd);
  }
}
