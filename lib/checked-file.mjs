// Use bigint stats so that file IDs and change times keep their full precision.
import fs from 'node:fs';

export function checkUnchanged(before, after) {
  if (before.dev !== after.dev || before.ino !== after.ino ||
      before.mode !== after.mode || before.size !== after.size ||
      before.ctimeNs !== after.ctimeNs || before.mtimeNs !== after.mtimeNs) {
    throw new Error('File changed during validation');
  }
}

// Check the open file before reading any bytes. O_NONBLOCK keeps a replacement
// pipe from blocking the open. Never read more than the size we checked.
export function readCheckedFile(file, before) {
  if (!before.isFile()) throw new Error('Expected a regular file');
  // Keep the size limit of Node's whole-file reader.
  if (before.size > 0x7fffffffn) throw new Error('File is too large');
  const fd = fs.openSync(file, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK);
  try {
    checkUnchanged(before, fs.fstatSync(fd, { bigint: true }));
    const data = Buffer.alloc(Number(before.size));
    for (let offset = 0; offset < data.length;) {
      const count = fs.readSync(fd, data, offset, data.length - offset, null);
      if (!count) throw new Error('File ended during validation');
      offset += count;
    }
    checkUnchanged(before, fs.lstatSync(file, { bigint: true }));
    return data;
  } finally {
    fs.closeSync(fd);
  }
}
