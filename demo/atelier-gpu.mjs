// Only the ASCII report produced by scripts.pc_report. No upload or inference.
export async function readGpuReport(file) {
  function requireValid(ok) {
    if (!ok) throw new TypeError('Rapport GPU Ollobu invalide ou incohérent.');
  }
  function fields(row, names) {
    requireValid(row && typeof row === 'object' && !Array.isArray(row) &&
      Object.keys(row).length === names.length && names.every(k => Object.hasOwn(row,k)));
  }
  requireValid(Number.isSafeInteger(file?.size) && file.size > 0 && file.size <= 32768);
  const raw = await file.text();
  requireValid(typeof raw === 'string' && raw.length === file.size && /^[\x00-\x7f]+$/.test(raw));
  let doc;
  try {
    doc = JSON.parse(raw);
    // Duplicate keys, rounded numeric literals and escaped aliases cannot survive
    // this round trip. Python may print an integral even-sample median as N.0.
    const normalized = raw.replace(/[ \t\r\n]/g,'').replace(
      /("(?:medianFirstTextUs|medianCompleteUs)":\d+)\.0(?=[,}])/g,'$1'
    );
    requireValid(normalized === JSON.stringify(doc));
  } catch { throw new TypeError('Le fichier doit contenir un diagnostic GPU Ollobu valide.'); }

  const models = [
    ['qwen3:0.6b','7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435'],
    ['qwen3:1.7b','8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7'],
    ['qwen3:4b-instruct','0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0']
  ];
  fields(doc,['schema','source','measurement','audioMeasured','deadlineUs','models']);
  requireValid(doc.schema === 'ollobu.pc.text.v1' && doc.source === 'ollama-loopback' &&
    doc.measurement === 'text-only' && doc.audioMeasured === false && doc.deadlineUs === 550000 &&
    Array.isArray(doc.models) && doc.models.length === models.length);
  for (const [i,row] of doc.models.entries()) {
    requireValid(row?.model === models[i][0]);
    if (['absent','incompatible','unavailable','unconfirmed'].includes(row.status)) {
      fields(row,['model','status']);
      continue;
    }
    fields(row,['model','status','manifestSha256','ollamaPs','trials','summary']);
    fields(row.ollamaPs,['size','size_vram']);
    requireValid(row.status === 'measured' && row.manifestSha256 === models[i][1] &&
      Number.isSafeInteger(row.ollamaPs.size) && row.ollamaPs.size > 0 &&
      row.ollamaPs.size === row.ollamaPs.size_vram &&
      Array.isArray(row.trials) && row.trials.length === 9);
    const first = [], total = [];
    let recognized = 0, timely = 0;
    for (const [j,trial] of row.trials.entries()) {
      requireValid(trial?.trial === j+1 && trial.lang === ['fr','en','zh'][Math.floor(j/3)]);
      if (trial.score === 'failed') {
        fields(trial,['trial','lang','score']);
        continue;
      }
      fields(trial,['trial','lang','score','firstTextUs','completeUs']);
      const {score,firstTextUs,completeUs} = trial;
      requireValid(['exact','equivalent','unrecognized'].includes(score) &&
        Number.isSafeInteger(firstTextUs) && Number.isSafeInteger(completeUs) &&
        firstTextUs >= 0 && completeUs >= firstTextUs && completeUs < 2**52);
      first.push(firstTextUs);
      total.push(completeUs);
      if (score !== 'unrecognized') {
        recognized++;
        if (completeUs < doc.deadlineUs) timely++;
      }
    }
    function median(values) {
      values.sort((a,b) => a-b);
      const n = values.length;
      return n ? (values[(n-1)>>1] + values[n>>1])/2 : null;
    }
    const expected = {
      attempts:9, confirmed:total.length, recognized, recognizedBeforeDeadline:timely,
      medianFirstTextUs:median(first), medianCompleteUs:median(total),
      p95CompleteUs:total.length ? Math.max(...total) : null
    };
    fields(row.summary,Object.keys(expected));
    requireValid(Object.entries(expected).every(([k,v]) => row.summary[k] === v));
  }
  return doc;
}
