import test from 'node:test';
import assert from 'node:assert/strict';
import {dialogueLabel} from '../demo/pc.mjs';

test('le studio rend uniquement le matériel du flux retenu',()=>{
  const entry = {llmBackend:'cpu',llmProfile:'qwen3:1.7b',llmFallback:'cuda_unavailable'};
  assert.match(dialogueLabel(entry),/1,7B · Serveur CPU · Repli, CUDA indisponible/);
  assert.match(dialogueLabel({...entry,llmBackend:'cuda',llmFallback:null}),/GPU CUDA$/);
  assert.equal(dialogueLabel({...entry,llmFallback:'raw error'}),'');
  assert.equal(dialogueLabel({...entry,llmBackend:'cuda'}),'');
  assert.equal(dialogueLabel({llmProfile:'qwen3:1.7b'}),'');
  assert.equal(dialogueLabel({}),'');
  assert.equal(dialogueLabel({...entry,pcRoute:'answer'}),'Dialogue sur le PC · Ollama');
});
