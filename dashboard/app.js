// Renders data.json. All numbers are computed by the Python code; nothing is calculated here
// except the simulator, whose formula is a straight line described in the same file.
const $ = (tag, attrs = {}, ...kids) => {
  const svg = ['svg', 'g', 'path', 'line', 'rect', 'circle', 'text'].includes(tag);
  const el = svg ? document.createElementNS('http://www.w3.org/2000/svg', tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k.startsWith('on') ? el.addEventListener(k.slice(2), v) : el.setAttribute(k, v);
  el.append(...kids.filter(k => k !== null && k !== undefined));
  return el;
};
const color = i => `var(--s${i + 1})`;
const fmt = (v, f = {}) => v === null || v === undefined ? '–'
  : typeof v === 'string' ? v
  : (f.pre || '') + v.toLocaleString('en-US', { minimumFractionDigits: f.d ?? 0, maximumFractionDigits: f.d ?? 0 }) + (f.suf || '');
const tip = document.getElementById('tip');
const show = (e, title, rows) => {
  tip.replaceChildren($('div', {}, title), ...rows.map(([k, v]) => $('div', {}, k ? k + ' ' : '', $('b', {}, v))));
  tip.hidden = false;
  const r = tip.getBoundingClientRect();
  tip.style.left = Math.max(8, Math.min(e.clientX + 14, innerWidth - r.width - 8)) + 'px';
  tip.style.top = Math.max(8, e.clientY - r.height - 12) + 'px';
};
const hide = () => { tip.hidden = true; };
const ticks = (lo, hi, n = 5) => {
  const raw = (hi - lo) / n || 1, p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * p).find(s => s >= raw);
  const out = [];
  for (let t = Math.ceil(lo / step - 1e-9) * step; t <= hi + step * 1e-9; t += step) out.push(+t.toPrecision(12));
  return out;
};
const tickFmt = (t, all, f) => {
  const step = all.length > 1 ? all[1] - all[0] : 1;
  return fmt(t, { ...f, d: Math.max(0, Math.min(4, -Math.floor(Math.log10(step) + 1e-9) + (String(step).replace('.', '').endsWith('25') ? 1 : 0))) });
};
const legend = names => names.length < 2 ? null : $('div', { class: 'legend' },
  ...names.map((n, i) => $('span', {}, $('i', { style: `background:${color(i)}` }), n)));

const draw = {
  // {x:[labels], series:[{name, y:[...], lo?, hi?}], ref?:{y,label}, zero?}
  line(c, d, width) {
    const W = width, H = 300, L = 60, R = 14, T = 10, B = 28, f = c.format;
    const all = d.series.flatMap(s => [...s.y, ...(s.lo || []), ...(s.hi || [])]).filter(v => v !== null);
    if (d.ref) all.push(d.ref.y);
    let lo = Math.min(...all), hi = Math.max(...all);
    if (c.zero !== false) lo = Math.min(0, lo);
    const pad = (hi - lo) * .05 || 1; hi += pad; if (lo !== 0) lo -= pad;
    const n = d.x.length, X = i => L + (n < 2 ? .5 : i / (n - 1)) * (W - L - R), Y = v => T + (hi - v) / (hi - lo) * (H - T - B);
    const svg = $('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': c.title });
    const ts = ticks(lo, hi);
    ts.forEach(t => svg.append($('line', { x1: L, x2: W - R, y1: Y(t), y2: Y(t), stroke: 'var(--grid)' }),
      $('text', { x: L - 8, y: Y(t) + 4, 'text-anchor': 'end' }, tickFmt(t, ts, f))));
    const k = Math.max(1, Math.ceil(n / Math.floor((W - L) / 128)));
    d.x.forEach((x, i) => i % k === 0 && svg.append($('text', { x: X(i), y: H - 6, 'text-anchor': i ? (i === d.x.length - 1 ? 'end' : 'middle') : 'start' }, x)));
    const path = (ys, back) => { let s = '', pen = false; ys.forEach((v, i) => { if (v === null) { pen = false; return; } s += `${pen || back ? 'L' : 'M'}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; pen = true; }); return s; };
    d.series.forEach((s, j) => {
      if (s.lo) {
        const idx = s.lo.map((v, i) => i).filter(i => s.lo[i] !== null && s.hi[i] !== null);
        if (idx.length) svg.append($('path', { d: 'M' + idx.map(i => `${X(i)},${Y(s.hi[i])}`).join('L') + 'L' + idx.reverse().map(i => `${X(i)},${Y(s.lo[i])}`).join('L') + 'Z', fill: color(j), opacity: .12 }));
      }
    });
    if (d.ref) svg.append($('line', { x1: L, x2: W - R, y1: Y(d.ref.y), y2: Y(d.ref.y), stroke: 'var(--ink2)', 'stroke-width': 1.5, 'stroke-dasharray': '6 4' }),
      $('text', { x: W - R, y: Y(d.ref.y) - 6, 'text-anchor': 'end' }, d.ref.label));
    d.series.forEach((s, j) => {
      svg.append($('path', { d: path(s.y), fill: 'none', stroke: color(j), 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
      if (n <= 24) s.y.forEach((v, i) => v !== null && svg.append($('circle', { cx: X(i), cy: Y(v), r: 4, fill: color(j), stroke: 'var(--surface)', 'stroke-width': 2 })));
    });
    const cross = $('line', { y1: T, y2: H - B, stroke: 'var(--ink2)', visibility: 'hidden' });
    svg.append(cross, $('rect', { x: L, y: T, width: W - L - R, height: H - T - B, fill: 'transparent',
      onpointermove: e => {
        const b = svg.getBoundingClientRect(), i = Math.max(0, Math.min(n - 1, Math.round(((e.clientX - b.left) * W / b.width - L) / (W - L - R) * (n - 1))));
        cross.setAttribute('x1', X(i)); cross.setAttribute('x2', X(i)); cross.setAttribute('visibility', 'visible');
        show(e, d.x[i], d.series.map(s => [s.name, fmt(s.y[i], f) + (s.lo ? ` (${fmt(s.lo[i], f)} to ${fmt(s.hi[i], f)})` : '')]));
      }, onpointerleave: () => { hide(); cross.setAttribute('visibility', 'hidden'); } }));
    return [legend(d.series.map(s => s.name)), svg];
  },
  // {rows:[{label, v:[...], lo?, hi?, note?}], names?:[...], ref?}
  bar(c, d, width) {
    const f = c.format, m = d.rows[0].v.length, bh = m > 1 ? 11 : 16, rh = m * (bh + 2) + 10, W = width, T = 4;
    const L = Math.min(W * .42, 18 + 6.9 * Math.max(...d.rows.map(r => r.label.length))), R = 62;
    const all = d.rows.flatMap(r => [...r.v, r.lo ?? null, r.hi ?? null]).filter(v => v !== null);
    if (d.ref) all.push(d.ref.y);
    const lo = Math.min(0, ...all), hi = Math.max(0, ...all), L2 = lo < 0 ? L + 48 : L;
    const X = v => L2 + (v - lo) / (hi - lo || 1) * (W - L2 - R), H = T + rh * d.rows.length + (d.ref ? 20 : 4);
    const svg = $('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': c.title });
    d.rows.forEach((r, i) => {
      const y0 = T + i * rh + 5, max = Math.floor((L - 10) / 6.4);
      svg.append($('text', { x: L - 8, y: y0 + (rh - 10) / 2 + 4, 'text-anchor': 'end' }, r.label.length > max ? r.label.slice(0, max - 1) + '…' : r.label));
      r.v.forEach((v, j) => {
        if (v === null) return;
        const x0 = X(0), x1 = X(v), w = Math.abs(x1 - x0), y = y0 + j * (bh + 2), q = 0, s = v < 0 ? -1 : 1;
        svg.append($('path', { d: `M${x0},${y}H${x1 - s * q}q${s * q},0 ${s * q},${q}V${y + bh - q}q0,${q} ${-s * q},${q}H${x0}Z`, fill: v < 0 && m === 1 && c.diverging ? color(7) : color(j) }));
        const end = r.lo !== undefined && r.lo !== null ? (v < 0 ? X(r.lo) : X(r.hi)) : x1;
        if (r.lo !== undefined && r.lo !== null) svg.append($('line', { x1: X(r.lo), x2: X(r.hi), y1: y + bh / 2, y2: y + bh / 2, stroke: 'var(--ink)', 'stroke-width': 1.5 }));
        svg.append($('text', { class: 'v', x: end + s * 6, y: y + bh / 2 + 4, 'text-anchor': v < 0 ? 'end' : 'start' }, fmt(v, f)));
      });
      svg.append($('rect', { x: 0, y: y0 - 4, width: W, height: rh, fill: 'transparent',
        onpointermove: e => show(e, r.label, [...r.v.map((v, j) => [d.names ? d.names[j] : '', fmt(v, f)]), ...(r.lo !== undefined && r.lo !== null ? [['95% interval', `${fmt(r.lo, f)} to ${fmt(r.hi, f)}`]] : []), ...(r.note ? [['', r.note]] : [])]), onpointerleave: hide }));
    });
    svg.append($('line', { x1: X(0), x2: X(0), y1: T, y2: T + rh * d.rows.length, stroke: 'var(--grid)' }));
    if (d.ref) svg.append($('line', { x1: X(d.ref.y), x2: X(d.ref.y), y1: T, y2: H - 18, stroke: 'var(--ink2)', 'stroke-width': 1.5, 'stroke-dasharray': '6 4' }),
      $('text', { x: X(d.ref.y), y: H - 4, 'text-anchor': 'middle' }, d.ref.label));
    return [legend(d.names || []), svg];
  },
  // {rows:[labels], cols:[labels], z:[[...]]}
  heat(c, d, width) {
    const W = width, L = 18 + 6.9 * Math.max(...d.rows.map(r => r.length)), T = 20, ch = Math.max(16, Math.min(26, 420 / d.rows.length));
    const cw = (W - L) / d.cols.length, H = T + ch * d.rows.length, vals = d.z.flat().filter(v => v !== null);
    const lo = c.min ?? Math.min(...vals), hi = c.max ?? Math.max(...vals);
    const svg = $('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': c.title });
    const k = Math.ceil(34 / cw);
    d.cols.forEach((x, j) => j % k === 0 && svg.append($('text', { x: L + (j + .5) * cw, y: 13, 'text-anchor': 'middle' }, x)));
    d.rows.forEach((r, i) => {
      svg.append($('text', { x: L - 8, y: T + (i + .5) * ch + 4, 'text-anchor': 'end' }, r));
      d.z[i].forEach((v, j) => svg.append($('rect', { x: L + j * cw, y: T + i * ch, width: Math.max(1, cw - 2), height: ch - 2,
        fill: v === null ? 'var(--neutral)' : `color-mix(in oklab, var(--s1) ${Math.round(6 + 94 * Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1))))}%, var(--surface))`,
        onpointermove: e => show(e, `${r}, ${d.cols[j]}`, [['', fmt(v, c.format)]]), onpointerleave: hide })));
    });
    return [svg];
  },
  // one tile per Brazilian state, in roughly its place: {values:{SP:..}, notes?:{SP:".."}}
  brazil(c, d, width) {
    const at = { RR: [2, 0], AP: [4, 0], AM: [1, 1], PA: [3, 1], MA: [4, 1], CE: [5, 1], RN: [6, 1], AC: [0, 2], RO: [1, 2], TO: [3, 2], PI: [4, 2], PE: [5, 2], PB: [6, 2],
      MT: [2, 3], GO: [3, 3], BA: [4, 3], SE: [5, 3], AL: [6, 3], MS: [2, 4], DF: [3, 4], MG: [4, 4], ES: [5, 4], SP: [3, 5], RJ: [4, 5], PR: [3, 6], SC: [3, 7], RS: [2, 7] };
    const s = Math.min(62, width / 7.2), x0 = (width - 7 * s) / 2, vals = Object.values(d.values).filter(v => v !== null), lo = c.min ?? Math.min(...vals), hi = c.max ?? Math.max(...vals);
    const svg = $('svg', { viewBox: `0 0 ${width} ${8 * s}`, role: 'img', 'aria-label': c.title });
    for (const [uf, [cx, cy]] of Object.entries(at)) {
      const v = d.values[uf] ?? null, p = v === null ? 0 : Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1)));
      const style = v !== null && p > .55 ? 'fill:#fff' : 'fill:var(--ink)';
      svg.append($('g', { onpointermove: e => show(e, uf, [['', fmt(v, c.format)], ...(d.notes?.[uf] ? [['', d.notes[uf]]] : [])]), onpointerleave: hide },
        $('rect', { x: x0 + cx * s, y: cy * s, width: s - 3, height: s - 3, fill: v === null ? 'var(--neutral)' : `color-mix(in oklab, var(--s1) ${Math.round(8 + 92 * p)}%, var(--surface))` }),
        $('text', { x: x0 + (cx + .5) * s - 1.5, y: (cy + .42) * s, 'text-anchor': 'middle', style: style + ';font-weight:600' }, uf),
        $('text', { x: x0 + (cx + .5) * s - 1.5, y: (cy + .72) * s, 'text-anchor': 'middle', style: style + ';font-size:11px' }, fmt(v, c.format))));
    }
    return [svg];
  },
  // {cols:[names], rows:[[...]], formats?:[...]}
  table(c, d) {
    return [$('div', { class: 'scroll', tabindex: 0 }, $('table', {}, $('thead', {}, $('tr', {}, ...d.cols.map(h => $('th', {}, h)))),
      $('tbody', {}, ...d.rows.map(r => $('tr', {}, ...r.map((v, j) => $('td', {}, fmt(v, (d.formats || [])[j] || {}))))))))];
  },
  // {slider:{label,min,max,step,value,format}, outputs:[{label, a, b, format}]}: output = a + b * slider
  calc(c, d) {
    const outs = d.outputs.map(o => $('output', {})), val = $('b', {});
    const input = $('input', { type: 'range', min: d.slider.min, max: d.slider.max, step: d.slider.step, value: d.slider.value, 'aria-label': d.slider.label });
    const run = () => { val.textContent = fmt(+input.value, d.slider.format); d.outputs.forEach((o, i) => { outs[i].textContent = fmt(o.a + o.b * input.value, o.format); }); };
    input.addEventListener('input', run); run();
    return [$('div', { class: 'calc' }, $('label', {}, d.slider.label + ': ', val, input), ...d.outputs.map((o, i) => $('div', {}, $('div', { class: 'sub' }, o.label), outs[i])))];
  },
};
const asTable = (c, d) => {
  const f = c.format;
  if (c.type === 'line') return { cols: ['', ...d.series.flatMap(s => s.lo ? [s.name, 'low', 'high'] : [s.name])], rows: d.x.map((x, i) => [x, ...d.series.flatMap(s => s.lo ? [s.y[i], s.lo[i], s.hi[i]] : [s.y[i]])]), formats: [{}, ...d.series.flatMap(s => s.lo ? [f, f, f] : [f])] };
  if (c.type === 'bar') { const ci = d.rows.some(r => r.lo !== undefined); return { cols: ['', ...(d.names || ['Value']), ...(ci ? ['low', 'high'] : [])], rows: d.rows.map(r => [r.label, ...r.v, ...(ci ? [r.lo, r.hi] : [])]), formats: [{}, ...d.rows[0].v.map(() => f), f, f] }; }
  if (c.type === 'heat') return { cols: ['', ...d.cols], rows: d.rows.map((r, i) => [r, ...d.z[i]]), formats: [{}, ...d.cols.map(() => f)] };
  return { cols: ['State', 'Value'], rows: Object.entries(d.values).sort((a, b) => b[1] - a[1]), formats: [{}, f] };
};

const card = (c, state) => {
  const body = $('div', {}), el = $('section', { class: 'card' + (c.wide ? ' wide' : '') });
  let table = false;
  const render = () => {
    const d = c.by ? c.data[state[c.by]] : c.data;
    const w = Math.max(280, el.clientWidth);
    body.replaceChildren(...(d ? (table ? draw.table(c, asTable(c, d)) : draw[c.type](c, d, w)) : [$('p', { class: 'note' }, 'No data for this choice.')]).filter(Boolean));
  };
  const toggle = ['table', 'calc'].includes(c.type) ? null : $('button', { type: 'button', 'aria-pressed': 'false', onclick: e => { table = !table; e.target.textContent = table ? 'Chart' : 'Table'; e.target.setAttribute('aria-pressed', table); render(); } }, 'Table');
  el.append($('div', { class: 'head' }, $('h2', {}, c.title), toggle), $('p', { class: 'sub' }, c.subtitle || ''), body, c.note ? $('p', { class: 'note' }, c.note) : '');
  el.render = render;
  return el;
};

fetch('data.json').then(r => { if (!r.ok) throw Error(r.status); return r.json(); }).then(D => {
  const app = document.getElementById('app'), state = {};
  const cards = D.charts.map(c => card(c, state)), draws = () => cards.forEach(c => c.render());
  const filters = (D.filters || []).map(f => {
    state[f.key] = f.value ?? f.options[0];
    const s = $('select', { onchange: e => { state[f.key] = e.target.value; draws(); } }, ...f.options.map(o => $('option', { value: o, ...(o === state[f.key] ? { selected: '' } : {}) }, o)));
    return $('label', {}, f.label, s);
  });
  app.replaceChildren(
    $('header', { class: 'top' }, $('b', {}, 'Miguel Amaral'), $('nav', {}, $('a', { href: 'https://amaral-code.github.io/' }, 'All projects'), $('a', { href: D.repo }, 'Code and method'))),
    $('h1', {}, D.title), $('p', { class: 'lede' }, D.question),
    $('section', { class: 'answer' }, $('h2', {}, 'In short'), $('p', {}, D.answer)),
    $('div', { class: 'kpis' }, ...D.kpis.map(k => $('div', { class: 'kpi' }, $('span', {}, k.label), $('b', {}, k.value), $('small', {}, k.note || '')))),
    filters.length ? $('div', { class: 'filters' }, ...filters) : '', $('div', { class: 'grid' }, ...cards),
    $('footer', {}, D.source + ' ', $('a', { href: D.repo }, 'Code and method')));
  draws();
  let last = innerWidth;
  addEventListener('resize', () => { if (innerWidth !== last) { last = innerWidth; draws(); } });
}).catch(() => { document.getElementById('app').textContent = 'The dashboard data could not be loaded.'; });
