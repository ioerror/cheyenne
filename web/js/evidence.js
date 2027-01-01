const names = ['context.json', 'reports.json', 'revisions.json', 'settings.json', 'track.geojson'];
const manifest = 'manifest.json';
const limit = 16 * 1024 * 1024;

function check(ok) {
  if (!ok) throw Error('Invalid flight ZIP.');
}

async function unpack(input, method, size) {
  if (method === 0) {
    check(input.length === size);
    return input;
  }
  check(method === 8);
  const chunks = new Blob([input]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
  const output = new Uint8Array(size);
  let position = 0;
  try {
    for (;;) {
      const { done, value } = await chunks.read();
      if (done) break;
      check(position + value.length <= size);
      output.set(value, position);
      position += value.length;
    }
  } finally { await chunks.cancel(); }
  check(position === size);
  return output;
}

async function digest(bytes) {
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  return Array.from(hash, n => n.toString(16).padStart(2, '0')).join('');
}

export async function verifyPackage(file, crc32) {
  check(file.size >= 22 && file.size <= limit + 65536);
  const buffer = await file.arrayBuffer();
  const view = new DataView(buffer);
  const u16 = at => view.getUint16(at, true);
  const u32 = at => view.getUint32(at, true);
  const bytes = (at, length) => new Uint8Array(buffer, at, length);
  const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
  const end = buffer.byteLength - 22;
  const count = names.length + 1;
  check(u32(end) === 0x06054b50 && u32(end + 4) === 0 && u16(end + 20) === 0);
  check(u16(end + 8) === count && u16(end + 10) === count);
  const start = u32(end + 16);
  check(start + u32(end + 12) === end);
  const missing = new Set([...names, manifest]);
  const hashes = {};
  let meta, pos = start, offset = 0, total = 0;
  for (let i = 0; i < count; i++) {
    check(u32(pos) === 0x02014b50 && u16(pos + 34) === 0 && u32(pos + 42) === offset);
    const method = u16(pos + 10), flags = u16(pos + 8), crc = u32(pos + 16);
    const packed = u32(pos + 20), size = u32(pos + 24), length = u16(pos + 28);
    const name = decoder.decode(bytes(pos + 46, length));
    check(missing.delete(name) && !(flags & ~0x800));
    total += size;
    check(total <= limit + 4096 && (name !== manifest || size <= 4096));
    check(u32(offset) === 0x04034b50 && u16(offset + 6) === flags && u16(offset + 8) === method);
    check(u32(offset + 14) === crc && u32(offset + 18) === packed && u32(offset + 22) === size);
    check(u16(offset + 26) === length && decoder.decode(bytes(offset + 30, length)) === name);
    const data = offset + 30 + length + u16(offset + 28);
    offset = data + packed;
    check(offset <= start);
    const raw = await unpack(bytes(data, packed), method, size);
    check(crc32(raw) === crc);
    if (name === manifest) meta = JSON.parse(decoder.decode(raw));
    else hashes[name] = await digest(raw);
    pos += 46 + length + u16(pos + 30) + u16(pos + 32);
  }
  check(pos === end && offset === start && meta?.format === 'cheyenne-case-1');
  check(meta.sha256 && Object.keys(meta.sha256).length === names.length);
  for (const name of names) {
    if (hashes[name] !== meta.sha256[name]) throw Error('Digest mismatch for ' + name);
  }
  return names.slice();
}
