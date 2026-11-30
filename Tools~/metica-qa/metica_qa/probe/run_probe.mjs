// Game Probe plays the game for one metica-qa check, through Game Probe's own act.js (its safety guard, ad rescue,
// screenshots) and Claude CLI wrapper. Only the goal differs: show these ads, not learn the mechanics.
//
//   node run_probe.mjs --probe <gd-game-probe dir> --dir <session dir> --serial <adb serial> --package <pkg>
//                      --title <name> --minutes <n> --model sonnet|opus --goal <goal.md>
//
// Writes <dir>/session.json in the shape act.js reads, holds the phone lock like Game Probe does, and stops when the
// time is up or metica-qa sets endedAt in session.json (act.js then answers "done" and Claude ends its run).
// Prints JSON lines: {"started":true} ... {"done":true} or {"error":"..."}.
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const argv = process.argv.slice(2);
const arg = (n, def) => { const i = argv.indexOf(`--${n}`); return i > -1 ? argv[i + 1] : def; };
const out = o => console.log(JSON.stringify(o));
const probe = path.resolve(arg('probe', ''));
const dir = path.resolve(arg('dir', ''));
const serial = arg('serial');
const pkg = arg('package');
const title = arg('title', pkg);
const minutes = Math.max(1, Number(arg('minutes', 10)));
const model = arg('model', 'sonnet') === 'opus' ? 'opus' : 'sonnet';
const goal = fs.readFileSync(arg('goal'), 'utf8');
if (!fs.existsSync(path.join(probe, 'src', 'act.js'))) { out({ error: `no Game Probe checkout at ${probe}` }); process.exit(2); }
process.env.ANDROID_SERIAL = serial; // before device.js loads: every adb call goes to this phone
const imp = rel => import(pathToFileURL(path.join(probe, rel)).href);

const { runAgent } = await imp('src/claude.js');
const { lockPhone, unlockPhone, lockText } = await imp('src/phonelock.js');
const d = await imp('src/device.js');
const { load } = await imp('src/play-core.js');
const { playRules } = await load('rules.js');

// The phone controls, cut from Game Probe's own play prompt so they always match its act.js.
const play = fs.readFileSync(path.join(probe, 'prompts', 'play.md'), 'utf8');
const from = play.indexOf('Control the phone ONLY');
const to = play.indexOf('When it says done, stop.');
if (from < 0 || to < 0) { out({ error: 'Game Probe prompts/play.md changed: its phone controls section was not found' }); process.exit(2); }
const maxActions = Math.round(minutes * 12);
const controls = play.slice(from, to + 'When it says done, stop.'.length)
  .replaceAll('{{DIR}}', dir).replaceAll('{{MINUTES}}', String(minutes)).replaceAll('{{ACTIONS}}', String(maxActions))
  .replace('{{PLAY_RULES}}', playRules('probe'));
const prompt = `${goal.replaceAll('{{DIR}}', dir)}\n\n${controls}\n`;

const busy = lockPhone(serial, 'GD Metica QA', title);
if (busy) { out({ error: `${lockText(busy)}. Wait for it to finish.` }); process.exit(3); }
const sessionFile = path.join(dir, 'session.json');
const update = patch => {
  const s = JSON.parse(fs.readFileSync(sessionFile, 'utf8'));
  fs.writeFileSync(sessionFile, JSON.stringify({ ...s, ...patch }, null, 2));
};
fs.mkdirSync(dir, { recursive: true });
fs.writeFileSync(path.join(dir, 'prompt.md'), prompt);
fs.writeFileSync(sessionFile, JSON.stringify({
  tool: 'metica-qa', pkg, title, device: serial, platform: 'android', lockPid: process.pid, gameType: 'levels',
  screen: d.screenSize(), startedAt: Date.now(), maxSeconds: minutes * 60, maxActions,
}, null, 2));
const stop = () => { try { update({ endedAt: Date.now() }); } catch {} };
for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => { stop(); unlockPhone(serial); process.exit(130); });

out({ started: true, dir });
try {
  const notes = await runAgent(prompt, {
    model, cwd: probe, tools: ['Read', 'Bash(node src/act.js:*)'],
    maxTurns: maxActions * 2 + 20, timeoutMs: (minutes * 3 + 10) * 60_000,
  });
  fs.writeFileSync(path.join(dir, 'play-notes.txt'), notes || '');
  out({ done: true });
} catch (e) {
  out({ error: e.message });
  process.exitCode = 1;
} finally {
  stop();
  unlockPhone(serial);
}
