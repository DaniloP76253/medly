import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';

const api = process.env.API_URL || 'http://127.0.0.1:8081/api';
const key = randomUUID();
const payload = { paciente_id: 'TEST-' + key, medico_id: 'TEST', motivo: 'Prueba de idempotencia', fecha_hora: new Date().toISOString() };
const crear = body => fetch(api + '/citas', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
  body: JSON.stringify(body),
});
const respuestas = await Promise.all([crear(payload), crear(payload)]);
const ids = [];
for (const r of respuestas) {
  assert.equal(r.status, 201);
  assert.equal(r.headers.get('X-Audit-Status'), 'confirmed');
  ids.push((await r.json()).data.cita_id);
  console.log(r.headers.get('X-Node-Id'), r.headers.get('X-Domain-Node'), ids.at(-1));
}
assert.equal(ids[0], ids[1]);
assert.equal((await crear({ ...payload, motivo: 'Contenido distinto' })).status, 409);
const auditoria = await fetch(api + '/auditoria/eventos/cita/' + ids[0]);
assert.equal(auditoria.status, 200);
assert.equal((await auditoria.json()).data.length, 1);
console.log('Una creación, una auditoría y conflicto 409 verificados.');
