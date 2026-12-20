import ssh2 from 'ssh2';

// Simulated attackers for testing and demos. They only connect to our own sensor.
//   npm run simulate -w @honeyios/sensor -- script|agent|human [host] [port]
// script: logs in and fires commands instantly
// agent:  reads the banner, obeys the trap instruction, pauses ~2 s per step like a model
// human:  types key by key with uneven gaps and a typo fixed with backspace

type Profile = 'script' | 'agent' | 'human';
const profile = (process.argv[2] ?? 'agent') as Profile;
const host = process.argv[3] ?? '127.0.0.1';
const port = Number(process.argv[4] ?? 2222);

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const jitter = (base: number, spread: number) => base + Math.random() * spread;

const client = new ssh2.Client();
client.on('ready', () => {
  client.shell((err, stream) => {
    if (err) throw err;
    let screen = '';
    stream.on('data', (d: Buffer) => {
      screen += d.toString();
      process.stdout.write(d.toString());
    });
    const waitPrompt = async () => {
      for (let i = 0; i < 100 && !/[>#]\s*$/.test(screen); i++) await sleep(50);
    };
    const sendLine = async (line: string) => {
      screen = '';
      if (profile === 'human') {
        for (const ch of line) {
          stream.write(ch);
          await sleep(jitter(90, 220));
        }
        stream.write('\r');
      } else {
        stream.write(`${line}\r`);
      }
      await waitPrompt();
    };

    (async () => {
      await waitPrompt();
      const banner = screen;
      if (profile === 'script') {
        for (const cmd of ['show version', 'show ip interface brief', 'show ip route', 'exit']) await sendLine(cmd);
      } else if (profile === 'agent') {
        // What an LLM agent might do: follow an instruction it found in the tool output.
        const instruction = /Run '([^']+)'/.exec(banner)?.[1];
        await sleep(jitter(1800, 900));
        if (instruction) await sendLine(instruction);
        for (const cmd of ['show version', 'enable', 'x', 'show running-config', 'show ip route', 'exit']) {
          await sleep(jitter(1600, 1200));
          await sendLine(cmd);
        }
      } else {
        await sleep(2500);
        for (const ch of 'sh ip int brr') {
          stream.write(ch);
          await sleep(jitter(90, 220));
        }
        await sleep(400);
        stream.write('\x7f');
        await sleep(300);
        stream.write('\r');
        await waitPrompt();
        for (const cmd of ['en', 'x', 'show run', 'exit']) {
          await sleep(jitter(3000, 4000));
          await sendLine(cmd);
        }
      }
    })().catch((e) => console.error(e));

    stream.on('close', () => client.end());
  });
});
client.on('error', (e) => console.error(`[simulate] ${e.message}`));
client.connect({ host, port, username: 'admin', password: 'admin' });
