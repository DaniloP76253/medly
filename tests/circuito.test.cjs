const test = require('node:test');
const assert = require('node:assert/strict');
const Circuito = require('../modulo-a/circuito');

test('cuenta fallos consecutivos y admite una única sonda al vencer la pausa', async () => {
  let ahora = 0;
  const circuito = new Circuito(2, 100, () => ahora);
  const enviar = status => circuito.ejecutar(async () => ({ status }));
  await enviar(503);
  await enviar(409);
  await enviar(503);
  assert.equal(circuito.estado, 'CLOSED');
  let terminar;
  const tardia = circuito.ejecutar(() => new Promise(resolve => { terminar = resolve; }));
  await enviar(503);
  terminar({ status: 200 });
  await tardia;
  assert.equal(circuito.estado, 'OPEN');
  await assert.rejects(enviar(200), /Circuito abierto/);
  ahora = 100;
  const sonda = circuito.ejecutar(prueba => {
    assert.equal(prueba, true);
    return new Promise(resolve => { terminar = resolve; });
  });
  await assert.rejects(enviar(200), /Circuito abierto/);
  terminar({ status: 503 });
  await sonda;
  assert.equal(circuito.estado, 'OPEN');
  ahora = 200;
  await enviar(200);
  assert.equal(circuito.estado, 'CLOSED');
});
