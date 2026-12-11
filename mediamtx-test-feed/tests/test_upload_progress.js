// Run with: node --test tests/test_upload_progress.js
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

async function setup(fetchOverride) {
  const elements = {};
  const requests = [];
  const second = {};
  function element(store, selector) {
    return store[selector] ||= {
      value: '', disabled: false, hidden: true, files: ['video'], checked: false,
      options: [],
      replaceChildren() { this.options = []; }, add(option) { this.options.push(option); },
    };
  }
  const panels = ['birdtest', 'birdtest2'].map((stream, index) => ({
    dataset: {stream},
    querySelector(selector) {
      return element(index === 0 ? elements : second,
        selector.replace('.', '#').replace('#error-message', '#error'));
    },
  }));
  class XHR {
    constructor() { this.upload = {}; requests.push(this); }
    open(method, url) { assert.equal(method, 'POST'); assert.equal(url, '/api/upload'); }
    send(data) { this.data = data; }
  }
  panels.forEach(panel => panel.querySelector('.loop'));
  const context = {
    document: {
      querySelector: selector => element(elements, selector),
      querySelectorAll: () => panels,
    },
    XMLHttpRequest: XHR,
    FormData: class { append() {} },
    Option: function (text, value) { this.text = text; this.value = value; },
    confirm: () => true,
    setTimeout() {},
    fetch: fetchOverride || (async () => ({ok: true, json: async () => ({files: ['uploaded.mp4'], streams: {birdtest: {state: 'stopped'}, birdtest2: {state: 'stopped'}}})})),
  };
  const html = fs.readFileSync(path.join(__dirname, '../app/templates/index.html'), 'utf8');
  vm.runInNewContext(html.split('<script>')[1].split('</script>')[0], context);
  await new Promise(resolve => setImmediate(resolve));
  const submit = () => elements['#upload-form'].onsubmit({preventDefault() {}});
  return {elements, second, requests, submit, context};
}

test('measured progress, successful refresh/selection, and new-file reset', async () => {
  const {elements: e, requests, submit} = await setup();
  const done = submit();
  const xhr = requests[0];
  assert.equal(e['#upload'].disabled, true);
  assert.equal(e['#upload-progress-row'].hidden, false);
  assert.equal(e['#upload-percent'].textContent, '0%');
  xhr.upload.onprogress({lengthComputable: true, loaded: 37, total: 100});
  assert.equal(e['#upload-progress'].value, 37);
  assert.equal(e['#upload-percent'].textContent, '37%');
  xhr.upload.onprogress({lengthComputable: false, loaded: 90, total: 0});
  assert.equal(e['#upload-progress'].value, 37);
  xhr.status = 201; xhr.response = {filename: 'uploaded.mp4'}; xhr.onload();
  await done;
  assert.equal(e['#upload-progress'].value, 100);
  assert.equal(e['#video'].value, 'uploaded.mp4');
  assert.equal(e['#upload-status'].textContent, 'Uploaded uploaded.mp4.');
  assert.equal(e['#upload'].disabled, false);
  assert.equal(e['#upload-file'].disabled, false);
  e['#upload-file'].onchange();
  assert.equal(e['#upload-progress-row'].hidden, true);
  assert.equal(e['#upload-progress'].value, 0);
});

for (const failure of ['server', 'network', 'abort', 'timeout', 'invalid response']) {
  test(`${failure} failure resets progress and re-enables upload`, async () => {
    const {elements: e, requests, submit} = await setup();
    const done = submit();
    const xhr = requests[0];
    xhr.upload.onprogress({lengthComputable: true, loaded: 50, total: 100});
    if (failure === 'server' || failure === 'invalid response') {
      xhr.status = 409;
      xhr.response = failure === 'server' ? {error: 'File already exists.'} : null;
      xhr.onload();
    } else {
      xhr[{network: 'onerror', abort: 'onabort', timeout: 'ontimeout'}[failure]]();
    }
    await done;
    assert.equal(e['#upload-progress-row'].hidden, true);
    assert.equal(e['#upload-progress'].value, 0);
    assert.equal(e['#upload-status'].className, 'error');
    assert.equal(e['#upload-status'].textContent,
      failure === 'server' ? 'File already exists.' : 'Upload failed. Please retry.');
    assert.equal(e['#upload'].disabled, false);
    assert.equal(e['#upload-file'].disabled, false);
  });
}


test('dropdown sizes, compact metadata, and server-selected mode', async () => {
  const {elements: e, context} = await setup(async url => ({ok: true, json: async () =>
    url === '/api/videos' ? {files: ['bird.mp4'], sizes: {'bird.mp4': 18400000}} :
    url === '/api/streams' ? {streams: {birdtest: {state: 'streaming', filename: 'bird.mp4', mode: 'Transcoding'}, birdtest2: {state: 'stopped'}}} :
    {width: 1280, height: 720, codec: 'h264', fps: 25, duration: 12.5}}));
  assert.equal(e['#video'].options[0].text, 'bird.mp4 (18.4 MB)');
  assert.equal(e['#video'].options[0].value, 'bird.mp4');
  assert.equal(e['#metadata'].textContent, '1280×720 · h264 · 25.00 FPS · 12.5 s');
  assert.equal(e['#mode'].textContent, 'Transcoding');
  vm.runInContext("feeds[0].show({state: 'streaming', mode: 'Stream copy'})", context);
  assert.equal(e['#mode'].textContent, 'Stream copy');
  vm.runInContext("feeds[0].show({state: 'stopped', mode: 'Idle'})", context);
  assert.equal(e['#mode'].textContent, 'Idle');
});

test('deletion requires confirmation, refreshes selection, and handles refusal', async () => {
  let files = ['first.mp4', 'second.mp4'];
  let deletes = 0;
  let refused = false;
  const {elements: e, context} = await setup(async (url, options) => {
    if (options?.method === 'DELETE') {
      deletes++;
      assert.equal(url, `/api/videos/${files[0]}`);
      if (refused) return {ok: false, json: async () => ({error: 'Stop it first.'})};
      files.shift();
      return {ok: true, json: async () => ({})};
    }
    return {ok: true, json: async () => url === '/api/videos' ? {files} : {codec: 'h264'}};
  });
  context.confirm = () => false;
  await e['#delete-video'].onclick();
  assert.equal(deletes, 0);
  context.confirm = () => true;
  await e['#delete-video'].onclick();
  assert.equal(deletes, 1);
  assert.equal(e['#video'].value, 'second.mp4');
  assert.match(e['#metadata'].textContent, /h264/);
  assert.equal(e['#delete-status'].textContent, 'Deleted first.mp4.');
  refused = true;
  await e['#delete-video'].onclick();
  assert.equal(e['#delete-status'].textContent, 'Stop it first.');
  assert.equal(e['#delete-status'].className, 'delete-status error');
  assert.equal(e['#delete-video'].disabled, false);
  refused = false;
  await e['#delete-video'].onclick();
  assert.equal(e['#video'].value, '');
  assert.equal(e['#metadata'].textContent, 'No video selected');
  assert.equal(e['#delete-video'].disabled, true);
});

test('late metadata response cannot replace the current selection details', async () => {
  const {elements: e, context} = await setup();
  let finishOld;
  context.fetch = () => new Promise(resolve => { finishOld = resolve; });
  e['#video'].value = 'old.mp4';
  const old = e['#video'].onchange();
  context.fetch = async () => ({ok: true, json: async () => ({codec: 'vp9'})});
  e['#video'].value = 'new.mp4';
  await e['#video'].onchange();
  finishOld({ok: true, json: async () => ({codec: 'h264'})});
  await old;
  assert.match(e['#metadata'].textContent, /vp9/);
});

test('feed controls, selections, loop and busy state are independent', async () => {
  const {elements: first, second, context} = await setup();
  const calls = [];
  let finishFirst;
  context.fetch = async (url, options) => {
    calls.push({url, data: JSON.parse(options.body)});
    if (url === '/api/streams/birdtest/start') {
      return new Promise(resolve => { finishFirst = resolve; });
    }
    return {ok: true, json: async () => ({state: 'stopped', mode: 'Idle'})};
  };
  first['#video'].value = 'first.mp4';
  first['#loop'].checked = true;
  second['#video'].value = 'second.mp4';
  second['#loop'].checked = false;
  const starting = first['#start'].onclick();
  assert.equal(first['#start'].disabled, true);
  assert.equal(second['#start'].disabled, false);
  await second['#start'].onclick();
  await second['#stop'].onclick();
  assert.deepEqual(calls, [
    {url: '/api/streams/birdtest/start', data: {filename: 'first.mp4', loop: true}},
    {url: '/api/streams/birdtest2/start', data: {filename: 'second.mp4', loop: false}},
    {url: '/api/streams/birdtest2/stop', data: {}},
  ]);
  finishFirst({ok: true, json: async () => ({state: 'streaming', filename: 'first.mp4',
    loop: true, mode: 'Stream copy'})});
  await starting;
  assert.match(first['#status'].textContent, /first.mp4 · Loop on/);
  assert.equal(first['#mode'].textContent, 'Stream copy');
  assert.equal(second['#mode'].textContent, 'Idle');
  assert.equal(second['#video'].value, 'second.mp4');
});

test('one aggregate status poll updates both feeds without probing metadata', async () => {
  const {elements: first, second, context} = await setup();
  const calls = [];
  context.fetch = async url => {
    calls.push(url);
    return {ok: true, json: async () => ({streams: {
      birdtest: {state: 'streaming', filename: 'first.mp4', loop: true, mode: 'Stream copy'},
      birdtest2: {state: 'stopped', mode: 'Idle', error: 'FFmpeg exited with code 1.'},
    }})};
  };
  await vm.runInContext('poll()', context);
  assert.deepEqual(calls, ['/api/streams']);
  assert.equal(first['#mode'].textContent, 'Stream copy');
  assert.equal(first['#error'].textContent, '');
  assert.equal(second['#error'].textContent, 'FFmpeg exited with code 1.');
  assert.equal(second['#status'].textContent, 'Stopped');
});

test('upload refresh preserves the second selection and never starts feeds', async () => {
  const {elements: first, second, requests, submit, context} = await setup();
  const calls = [];
  second['#video'].value = 'second.mp4';
  context.fetch = async url => {
    calls.push(url);
    return {ok: true, json: async () => url === '/api/videos'
      ? {files: ['uploaded.mp4', 'second.mp4']} : {codec: 'h264'}};
  };
  const done = submit();
  requests[0].status = 201;
  requests[0].response = {filename: 'uploaded.mp4'};
  requests[0].onload();
  await done;
  assert.equal(first['#video'].value, 'uploaded.mp4');
  assert.equal(second['#video'].value, 'second.mp4');
  assert.equal(calls.filter(url => url === '/api/videos').length, 1);
  assert.equal(calls.some(url => url.includes('/start')), false);
});

test('initial status restores each running feed without later overwriting pending choices', async () => {
  const streams = {
    birdtest: {state: 'streaming', filename: 'second.mp4', loop: true, mode: 'Stream copy'},
    birdtest2: {state: 'streaming', filename: 'first.mp4', loop: false, mode: 'Stream copy'},
  };
  const {elements: first, second, context} = await setup(async url => ({ok: true, json: async () =>
    url === '/api/videos' ? {files: ['first.mp4', 'second.mp4']} :
    url === '/api/streams' ? {streams} : {codec: 'h264'}}));
  assert.equal(first['#video'].value, 'second.mp4');
  assert.equal(first['#loop'].checked, true);
  assert.equal(second['#video'].value, 'first.mp4');
  assert.equal(second['#loop'].checked, false);
  first['#video'].value = 'first.mp4';
  await first['#video'].onchange();
  first['#loop'].checked = false;
  first['#loop'].onchange();
  second['#video'].value = 'second.mp4';
  await second['#video'].onchange();
  second['#loop'].checked = true;
  second['#loop'].onchange();
  await vm.runInContext('poll()', context);
  assert.equal(first['#video'].value, 'first.mp4');
  assert.equal(first['#loop'].checked, false);
  assert.equal(second['#video'].value, 'second.mp4');
  assert.equal(second['#loop'].checked, true);
  assert.match(first['#status'].textContent, /second.mp4 · Loop on/);
});

test('a delayed initial status does not replace selections already edited by the user', async () => {
  let finishStatus;
  const {elements: first} = await setup(async url => {
    if (url === '/api/streams') return new Promise(resolve => { finishStatus = resolve; });
    return {ok: true, json: async () => url === '/api/videos'
      ? {files: ['first.mp4', 'second.mp4']} : {codec: 'h264'}};
  });
  first['#video'].value = 'second.mp4';
  await first['#video'].onchange();
  first['#loop'].checked = false;
  first['#loop'].onchange();
  finishStatus({ok: true, json: async () => ({streams: {
    birdtest: {state: 'streaming', filename: 'first.mp4', loop: true},
    birdtest2: {state: 'stopped'},
  }})});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(first['#video'].value, 'second.mp4');
  assert.equal(first['#loop'].checked, false);
  assert.match(first['#status'].textContent, /first.mp4/);
});
