'use strict';
// Turns a work folder from discord.ps1 into preview.md and, with --notemind and --out, one .nm notepad.
// node build-notepad.cjs --work <folder> --title "<first line>" [--marks <file.json>] [--notemind <checkout> --out <new file.nm>]
// --marks: {"<message id>": ["~~", "**"]}, the Markdown marker of each formatted run in that message, in order.
const fs = require('node:fs'), path = require('node:path');
const options = {};
for (let at = 2; at < process.argv.length; at += 2) options[process.argv[at].replace(/^--/, '')] = process.argv[at + 1];
if (!options.work || !options.title || Boolean(options.notemind) !== Boolean(options.out)) { console.error('Usage: see the first lines of this file.'); process.exit(2); }
const work = path.resolve(options.work), marks = options.marks ? JSON.parse(fs.readFileSync(options.marks, 'utf8')) : {};
const children = node => node.k ? (Array.isArray(node.k) ? node.k : [node.k]) : [];
const walk = function* (node, skip = () => false) { yield node; for (const child of children(node)) if (!skip(child)) yield* walk(child, skip); };
const id = node => node.i || '', css = node => node.c || '';
const escape = text => text.replace(/[\\`*_~[\]<>]/g, '\\$&');
const block = line => line.replace(/^([#>+-]|\d+[.)])(?=\s|$)/, mark => mark.slice(0, -1) + '\\' + mark.slice(-1));
const isImage = node => node.t === 'Button' && css(node).startsWith('clickableWrapper_');
const formatted = new Set(), review = [], missing = [], order = [], assets = {};

function inline(node, message, runs) {
  let text = '';
  for (const child of children(node)) {
    if (css(child).startsWith('timestamp_')) continue;                                  // "(edited)"
    if (css(child).startsWith('emojiContainer')) text += child.n || '';
    else if (child.t === 'Hyperlink') text += child.v ? (child.n && child.n !== child.v ? '[' + escape(child.n) + '](' + child.v + ')' : child.v) : escape(child.n || '');
    else if (child.t === 'Text' && !child.k) text += escape(child.n || '');
    else {
      const mark = (marks[message] || [])[runs.count++] || '';
      if (!mark) formatted.add(message);
      text += mark + inline(child, message, runs) + mark;
    }
  }
  return text;
}

const raw = path.join(work, 'raw');
const messages = fs.readdirSync(raw).filter(name => /^\d+\.json$/.test(name)).map(name => ({ message: name.slice(0, -5), tree: JSON.parse(fs.readFileSync(path.join(raw, name), 'utf8').replace(/^\uFEFF/, '')) }))
  .sort((a, b) => BigInt(a.message) < BigInt(b.message) ? -1 : 1);
const slug = path.basename(options.out || 'image', '.nm').replace(/[^A-Za-z0-9-]+/g, '-');
const out = ['**' + escape(options.title) + '**'];
let day = '', clock = '', author = '', count = 0;
for (const { message, tree } of messages) {
  const nodes = [...walk(tree)];
  if (!nodes.some(node => /^message-(content|timestamp)-/.test(id(node)))) continue;    // the channel's start block
  count++;
  // A message id carries its own time, so the date does not depend on Discord's display settings.
  const when = new Date(Number((BigInt(message) >> 22n) + 1420070400000n));
  const date = when.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' });
  const time = when.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }).replace(/\u202f/g, ' ');
  if (date !== day) { day = date; clock = ''; out.push('## ' + date); }
  const named = nodes.find(node => node.t === 'Button' && css(node).startsWith('username_'));
  if (named && named.n) author = named.n;                                               // grouped messages repeat no name
  const body = nodes.find(node => id(node).startsWith('message-content-') && id(node).endsWith(message));
  const lines = (body ? inline(body, message, { count: 0 }) : '').split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  out.push((time !== clock ? time + ' — ' : '') + escape(author) + ' —' + (lines.length ? ' ' + lines[0] : ''), ...lines.slice(1).map(block));
  clock = time;
  const images = nodes.filter(isImage).length;
  for (let index = 0; index < images; index++) {
    const file = path.join(work, 'img', message + '-' + index + '.jpg');
    if (!fs.existsSync(file)) { missing.push(message + '-' + index); continue; }
    const name = 'assets/' + slug + '-' + (order.length + 1) + '.jpg';
    order.push(name); if (options.out) assets[name] = fs.readFileSync(file).toString('base64');
    out.push('![Image](' + name + ')');
  }
  // Anything besides text and pictures (video, file, embed, reply, sticker) is named for a person to place by hand.
  const known = /^(Modify Attachment|Remove Message Attachment|Delete)$/;
  const extras = nodes.filter(node => /^message-accessories-/.test(id(node))).flatMap(node => [...walk(node, child => isImage(child) || id(child).startsWith('message-reactions-'))]).filter(node => node.n && !known.test(node.n));
  if (extras.length || nodes.some(node => id(node).startsWith('message-reply-context-')) || (!lines.length && !images)) review.push(message);
}
const text = out.join('\n\n') + '\n';
fs.writeFileSync(path.join(work, 'preview.md'), text);
console.log(JSON.stringify({ messages: count, images: order.length, missingImages: missing, formattedRunsToCheck: [...formatted], otherContentToCheck: review }, null, 1));

(async () => {
  if (!options.out) return;
  const output = path.resolve(options.out);
  if (missing.length) throw Error('Images are missing; nothing was written.');
  if (fs.existsSync(output)) throw Error('The output file exists; nothing was written.');
  process.env.NOTEMIND_DATA = path.join(work, 'notemind-data');                         // never the app's own data
  const load = file => require(path.join(path.resolve(options.notemind), 'src', file));
  const notes = load('archive/nm-document.cjs'), { md } = load('document/document-renderer.cjs');
  await notes.write({ text, meta: {}, assets }, output);
  const back = await notes.read(output, { assets: 'all' }), shown = [];
  for (const token of md.parse(back.text, {})) for (const child of token.children || []) if (child.type === 'image') shown.push(child.attrGet('src'));
  const same = back.text === text && !back.problems.length && shown.length === order.length && order.every((name, at) => shown[at] === name && back.assets[name] === assets[name]);
  if (!same) throw Error('The written notepad does not read back the same.');
  console.log('written and read back: ' + (fs.statSync(output).size / 1048576).toFixed(1) + ' MB');
})().catch(error => { console.error(error.message); process.exit(1); });
