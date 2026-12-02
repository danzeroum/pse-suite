// Valida e renderiza os .bpmn (bpmn-js) e .dmn (dmn-js) no Chromium. Uso: node render.cjs <pasta>
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const dir = path.resolve(process.argv[2]);
const lib = path.join(__dirname, 'lib', 'node_modules');
const bpmnJs = fs.readFileSync(path.join(lib, 'bpmn-js/dist/bpmn-navigated-viewer.production.min.js'), 'utf8');
const dmnJs = fs.readFileSync(path.join(lib, 'dmn-js/dist/dmn-viewer.production.min.js'), 'utf8');
const css = ['bpmn-js/dist/assets/diagram-js.css', 'bpmn-js/dist/assets/bpmn-js.css', 'bpmn-js/dist/assets/bpmn-font/css/bpmn-embedded.css',
  'dmn-js/dist/assets/dmn-js-shared.css', 'dmn-js/dist/assets/dmn-js-decision-table.css', 'dmn-js/dist/assets/dmn-font/css/dmn-embedded.css']
  .map(f => fs.readFileSync(path.join(lib, f), 'utf8')).join('\n');
let falhas = 0;
(async () => {
  const b = await chromium.launch();
  for (const f of fs.readdirSync(dir).filter(f => /\.(bpmn|dmn)$/.test(f)).sort()) {
    const xml = fs.readFileSync(path.join(dir, f), 'utf8');
    const isB = f.endsWith('.bpmn');
    const p = await b.newPage({ viewport: { width: 2600, height: 1500 }, deviceScaleFactor: 1 });
    const erros = []; p.on('pageerror', e => erros.push(String(e)));
    await p.setContent(`<html><head><style>${css} body{margin:0;background:#fff;font-family:Arial} #c{width:2600px;height:1500px}</style></head><body><div id="c"></div></body></html>`);
    await p.addScriptTag({ content: isB ? bpmnJs : dmnJs });
    const r = await p.evaluate(async ({ xml, isB }) => {
      try {
        if (isB) {
          const v = new BpmnJS({ container: '#c' });
          const { warnings } = await v.importXML(xml);
          v.get('canvas').zoom('fit-viewport');
          const { svg } = await v.saveSVG();
          const reg = v.get('elementRegistry').getAll().length;
          return { ok: true, warnings: warnings.map(w => w.message), svg, n: reg };
        }
        const v = new DmnJS({ container: '#c' });
        const { warnings } = await v.importXML(xml);
        const views = v.getViews(); const dt = views.find(x => x.type === 'decisionTable');
        if (dt) await v.open(dt);
        const rows = document.querySelectorAll('.tjs-table tbody tr').length;
        return { ok: true, warnings: warnings.map(w => w.message), n: rows };
      } catch (e) { return { ok: false, err: String(e) }; }
    }, { xml, isB });
    if (!r.ok || r.warnings.length || erros.length) falhas++;
    console.log(`${r.ok && !r.warnings.length && !erros.length ? 'ok   ' : 'FALHA'} ${f}: ${r.ok ? (isB ? r.n + ' elementos' : r.n + ' regras') : r.err}${r.warnings && r.warnings.length ? ' | avisos: ' + r.warnings.join(' / ') : ''}${erros.length ? ' | erros: ' + erros.join(' / ') : ''}`);
    const base = path.join(dir, f.replace(/\.(bpmn|dmn)$/, ''));
    if (r.ok && isB) fs.writeFileSync(base + '.svg', r.svg);
    await p.screenshot({ path: base + '.png', fullPage: !isB });
    await p.close();
  }
  await b.close();
  console.log(falhas ? `${falhas} arquivo(s) com problema` : 'Todos os arquivos abrem no bpmn-js/dmn-js sem aviso.');
  process.exit(falhas ? 1 : 0);
})();
