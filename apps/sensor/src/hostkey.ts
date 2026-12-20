import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { generateKeyPairSync } from 'node:crypto';
import { DATA_DIR } from './config';

// The SSH host key is created once and reused, so the decoy keeps the same
// fingerprint across restarts (a changing fingerprint would look suspicious).
export function loadHostKey(): Buffer {
  const path = `${DATA_DIR}host_rsa_key.pem`;
  if (!existsSync(path)) {
    const { privateKey } = generateKeyPairSync('rsa', {
      modulusLength: 2048,
      privateKeyEncoding: { type: 'pkcs1', format: 'pem' },
      publicKeyEncoding: { type: 'pkcs1', format: 'pem' },
    });
    writeFileSync(path, privateKey, { mode: 0o600 });
  }
  return readFileSync(path);
}
