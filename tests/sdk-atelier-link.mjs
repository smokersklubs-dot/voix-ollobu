import test from 'node:test';
import assert from 'node:assert/strict';
import { readAtelierLink, applyAtelierLink } from '../demo/atelier-link.mjs';

test('atelier, modes et débits autorisés du studio', () => {
  for (const mode of ['call', 'preview', 'dictation']) {
    assert.deepEqual(readAtelierLink('#atelier=' + mode), {mode, voice:null, speed:1});
  }
  for (let n = 14; n <= 28; n++) {
    const speed = n / 20;
    assert.deepEqual(readAtelierLink('#atelier=preview&voice=ff_amelie&speed=' + speed.toFixed(2)),
      {mode:'preview', voice:'ff_amelie', speed});
  }
});

test('atelier, aucune instruction, destination ni identité dans le fragment', () => {
  for (const extra of ['key=x','consent=true','botId=other','autostart=1','pcAudio=true',
    'url=https://example.com','atelier=preview','speed=1.01','speed=.75','speed=1.45',
    'speed=NaN','speed=1e0','speed=1&speed=1','voice=a&voice=b','voice=a%26key%3Dx',
    'voice=%3Cscript%3E','voice=../','voice=', 'voice=' + 'a'.repeat(250)]) {
    assert.equal(readAtelierLink('#atelier=call&' + extra), null);
  }
  for (const hash of ['', undefined, '#deviceReport', '#atelier=unknown', '#atelier=auto']) {
    assert.equal(readAtelierLink(hash), null);
  }
});

function open(link) {
  const elements = {
    lang: {value:'fr', options:[{value:'fr'}, {value:'en'}, {value:'de', disabled:true}]},
    voice: {selectedIndex:0, value:'ff_siwis'}, speed: {value:'1'},
  };
  const ui = {
    $:id => { assert.ok(Object.hasOwn(elements,id)); return elements[id]; },
    catalog:[
      {id:'af_heart', lang:'en', available:true},
      {id:'fm_theo', lang:'fr', available:false},
      {id:'de_test', lang:'de', available:true}
    ],
    setMode(mode) { ui.mode = mode; },
    choices() { ui.changed = (ui.changed || 0) + 1; },
    configure() { ui.configured = true; },
    note(message) { ui.warning = message; },
  };
  applyAtelierLink(readAtelierLink(link), ui);
  return ui;
}

test('atelier, la langue vient de la voix active du catalogue et les choix A/B sont recalculés', () => {
  const ui = open('#atelier=preview&voice=af_heart&speed=1.15');
  assert.equal(ui.mode,'preview');
  assert.equal(ui.$('lang').value,'en');
  assert.equal(ui.$('voice').value,'af_heart');
  assert.equal(ui.$('speed').value,'1.15');
  assert.equal(ui.changed,2);
  assert.equal(ui.configured,true);
  assert.equal(ui.warning,undefined);
});

test('atelier, voix désactivée, absente ou interdite en appel sans substitution automatique', () => {
  for (const id of ['fm_theo','unknown','de_test']) {
    const ui = open('#atelier=call&speed=1.2&voice=' + id);
    assert.equal(ui.mode,'call');
    assert.equal(ui.$('voice').selectedIndex,-1);
    assert.equal(ui.$('speed').value,'1');
    assert.match(ui.warning,/Choisis une autre voix/);
  }
  const dictation = open('#atelier=dictation&voice=unknown');
  assert.equal(dictation.mode,'dictation');
  assert.match(dictation.warning,/langue de dictée/);
});
