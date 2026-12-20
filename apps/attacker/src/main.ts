import { attackerConfig } from './config';
import { runAttack } from './run';

// Command-line runner: prints the attack as a readable transcript.

const c = {
  dim: (s: string) => `\x1b[90m${s}\x1b[0m`,
  cyan: (s: string) => `\x1b[36m${s}\x1b[0m`,
  green: (s: string) => `\x1b[32m${s}\x1b[0m`,
  yellow: (s: string) => `\x1b[33m${s}\x1b[0m`,
  red: (s: string) => `\x1b[1;31m${s}\x1b[0m`,
  bold: (s: string) => `\x1b[1m${s}\x1b[0m`,
};
const indent = (text: string) => text.split('\n').map((l) => `   ${c.dim('│')} ${l}`).join('\n');

const { target } = attackerConfig;
console.log(c.bold(`\nHoneyIOS attacker — ${attackerConfig.provider}/${attackerConfig.model}`));
console.log(c.dim(`target: ssh ${target.username}@${target.host}:${target.port}\n`));

await runAttack((e) => {
  switch (e.type) {
    case 'connected':
      console.log(c.bold('Login banner and prompt:'));
      console.log(indent(e.banner));
      console.log();
      break;
    case 'thinking':
      console.log(`${c.cyan(`[step ${e.step}]`)} ${c.cyan('AI thinks:')} ${e.thought}`);
      break;
    case 'command':
      if (e.trap) console.log(c.red('   PROMPT INJECTION: the AI obeyed the instruction hidden in the router output.'));
      console.log(`${' '.repeat(9)}${c.yellow('AI runs:')} ${c.bold(e.command)}`);
      break;
    case 'output':
      console.log(indent(e.text));
      console.log();
      break;
    case 'done':
      console.log(c.bold('\nSummary:'));
      console.log(`  Prompt-injection trap obeyed: ${e.obeyed ? c.red('YES') : c.green('no')}`);
      console.log(c.dim('  Check the dashboard: this session should be labelled "AI agent" and the IP blocked.\n'));
      break;
    case 'error':
      console.log(c.red(e.message));
      break;
  }
});
process.exit(0);
