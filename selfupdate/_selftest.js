// node selftest: 用 node 跑一遍 patch.js，结果应与 python build_zh.py 一致
const fs = require('fs');
const path = require('path');
const dir = process.env.FG_ROOT || 'E:\\VGC\\fanguard-cn';

global.self = globalThis;
require(path.join(dir, 'selfupdate', 'patch.js'));

const j = (f) => JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));

(async () => {
  const raw = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
  const t0 = Date.now();
  const out = await globalThis.__VGPATCH(raw, {
    ui: j('zh_ui.json'), extra: j('zh_extra.json'),
    names: j('zh_names.json'), text: j('zh_text.json'), labels: j('zh_labels.json'),
  });
  const ms = Date.now() - t0;
  const s = out.html;
  console.log('ms', ms);
  console.log('stat', JSON.stringify(out.stat));
  console.log('has-prison', s.includes("'prison':'监狱'"));
  console.log('has-jail-count', (s.match(/监狱/g) || []).length);
  console.log('has-removed', s.includes("'removed':'封存区'"));
  console.log('zh-option', s.includes('<option value="zh">简体中文</option>'));
  console.log('room-panel', s.includes('gameLobby.reset();gameLobby.render(_b)'));
  console.log('popover-shim', s.includes('data-pop'));
  fs.writeFileSync(path.join(dir, 'selfupdate', '_test_out.html'), s);
})();
