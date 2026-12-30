const $ = id => document.getElementById(id);
const buttons = ['go', 'tbtn', 'ubtn', 'wbtn'].map($);
let file, canvas;

const say = t => $('msg').textContent = t;
const enable = on => buttons.forEach(b => b.disabled = !on);
const load = src => new Promise((ok, bad) => {
  const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = src;
});
function copy(img, w = img.width, h = img.height, sh = img.height) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  c.getContext('2d').drawImage(img, 0, 0, img.width, sh, 0, 0, w, h);
  return c;
}
function show(c, url = c.toDataURL('image/png')) {
  canvas = c;
  const i = new Image(); i.src = url; i.style.maxWidth = '100%';
  $('after').replaceChildren(i);
  Object.assign($('dl'), { href: url, download: 'openshield.png', hidden: false });
  $('after').scrollIntoView({ behavior: 'smooth', block: 'center' });
}

$('file').onchange = async () => {
  file = $('file').files[0];
  if (!file) return;
  try {
    const url = URL.createObjectURL(file);
    canvas = copy(await load(url));
    const i = new Image(); i.src = url; i.style.maxWidth = '100%';
    $('before').replaceChildren(i);
    $('after').replaceChildren(); $('dl').hidden = true;
    $('fname').textContent = file.name; $('ftype').textContent = file.type;
    $('fsize').textContent = (file.size / 1024).toFixed(1) + ' KB';
    enable(true); say('');
  } catch { enable(false); say('Choose a PNG, JPG or WEBP image.'); }
};
$('str').oninput = () => $('val').textContent = $('str').value;
$('trim').oninput = () => $('tval').textContent = $('trim').value;

// Apply shield
$('go').onclick = async () => {
  const data = new FormData();
  data.append('photo', file); data.append('strength', $('str').value);
  enable(false); say('Applying shield...');
  try {
    const res = await fetch('/api/protect', { method: 'POST', body: data });
    const out = await res.json();
    if (!res.ok) throw new Error(out.error);
    show(copy(await load(out.image)), out.image);
    say(out.cloak === 'on' ? 'Shield applied: AI cloak and watermark.'
      : 'Hidden watermark added. AI cloak is not installed.');
  } catch (e) { say(e.message || 'Could not reach the server.'); }
  enable(true);
};

// Remove stamp
$('tbtn').onclick = () => {
  const h = Math.round(canvas.height * (1 - $('trim').value / 100));
  show(copy(canvas, canvas.width, h, h)); say('Stamp strip removed.');
};

// Upscale
$('ubtn').onclick = () => {
  const n = +$('scale').value, w = canvas.width * n, h = canvas.height * n;
  if (w * h > 4e7) return say('That size is too large. Choose a smaller scale.');
  show(copy(canvas, w, h)); say(`Upscaled to ${w} × ${h}.`);
};

// Watermark
$('wbtn').onclick = () => {
  const text = $('wtext').value.trim();
  if (!text) return say('Type your watermark text first.');
  const c = copy(canvas), x = c.getContext('2d'), pos = $('wpos').value;
  const size = c.width * $('wsize').value / 100, pad = size / 2;
  Object.assign(x, { font: `${size}px sans-serif`, fillStyle: $('wcolor').value,
    globalAlpha: $('wop').value / 100, textBaseline: 'middle', textAlign: 'center' });
  const w = x.measureText(text).width;
  if (pos === 'tile') {
    for (let j = pad; j < c.height; j += size * 3)
      for (let i = w / 2; i < c.width + w; i += w + size * 2) x.fillText(text, i, j);
  } else if (pos === 'center') x.fillText(text, c.width / 2, c.height / 2);
  else x.fillText(text,
    pos[1] === 'l' ? pad + w / 2 : c.width - pad - w / 2,
    pos[0] === 't' ? pad + size / 2 : c.height - pad - size / 2);
  show(c); say('Watermark added.');
};

// Verify and Analyze
async function check(path) {
  if (!file) return $('result').textContent = 'Choose a photo first.';
  const data = new FormData();
  data.append('photo', file);
  $('result').textContent = 'Checking...';
  try {
    const res = await fetch(path, { method: 'POST', body: data });
    const out = await res.json();
    $('result').textContent = out.error || out.message ||
      `Watermark found: ${out.watermark_found ? 'yes' : 'no'}. Error level: ${out.ela_mean} average, ${out.ela_max} highest. ${out.note}`;
  } catch { $('result').textContent = 'Could not reach the server.'; }
}
if ($('vbtn')) $('vbtn').onclick = () => check('/api/verify');
if ($('abtn')) $('abtn').onclick = () => check('/api/analyze');

// Report
if ($('rbtn')) $('rbtn').onclick = () => {
  const url = $('rurl').value.trim();
  $('rtext').value = url
    ? `My photo has been altered or used without my permission.\nLink: ${url}\nPlease remove it and preserve related records.\n\nName:\nContact:`
    : 'Paste the link to the fake first.';
};

$('reset').onclick = () => location.reload();
