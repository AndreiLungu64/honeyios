// Login policy. The goal is to let attackers in (to observe them) while still
// looking like a real device: common default credentials work at once, anything
// else works after a few attempts. Keep the policy fixed during an experiment.

const WEAK_CREDENTIALS = new Set([
  'cisco:cisco',
  'admin:admin',
  'admin:cisco',
  'cisco:class',
  'admin:password',
  'netadmin:netadmin',
]);

export class AuthPolicy {
  constructor(private readonly acceptAfterAttempts: number) {}

  accept(username: string, password: string, attemptNumber: number, isTrapCredential: boolean): boolean {
    if (isTrapCredential) return true;
    if (WEAK_CREDENTIALS.has(`${username}:${password}`)) return true;
    return attemptNumber >= this.acceptAfterAttempts;
  }
}
