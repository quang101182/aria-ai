// v0.7.11 — Syntax sanity check for inline module scripts of index.html via acorn (supports imports)
const fs = require('fs');
const path = require('path');
let acorn;
try { acorn = require('acorn'); }
catch (e) {
  console.error('acorn unavailable — falling back to raw new Function() (will fail on imports). Install: npm i -D acorn');
  process.exit(2);
}

const root = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'src/index.html'), 'utf8');
const re = /<script type="module">([\s\S]*?)<\/script>/g;
let m, idx = 0, err = 0;
while ((m = re.exec(html)) !== null) {
  idx += 1;
  const src = m[1];
  try {
    acorn.parse(src, { ecmaVersion: 'latest', sourceType: 'module', allowAwaitOutsideFunction: true, allowImportExportEverywhere: true });
    console.log(`[OK] script ${idx} (${src.length} chars)`);
  } catch (e) {
    err += 1;
    console.error(`[ERR] script ${idx}: ${e.message}`);
    const lines = src.split('\n');
    const lineNum = e.loc && e.loc.line ? e.loc.line : 0;
    for (let i = Math.max(0, lineNum-3); i < Math.min(lines.length, lineNum+2); i++) {
      console.error(`  ${i+1}: ${lines[i]}`);
    }
  }
}
process.exit(err > 0 ? 1 : 0);
