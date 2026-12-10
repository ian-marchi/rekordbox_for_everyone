const assert = require('node:assert/strict');
const {rev1StemLed} = require('./stems_led');
for (const status of [0x97, 0x99, 0x9b, 0x9d]) {
  for (const control of [0x30, 0x31, 0x32]) {
    assert.equal(rev1StemLed(status, control, 0), 127);
    assert.equal(rev1StemLed(status, control, 127), 0);
  }
}
for (const [status, control, value] of [[0x94, 0x30, 0], [0x97, 0x33, 0], [0x97, 0x30, 64]]) {
  assert.equal(rev1StemLed(status, control, value), null);
}
console.log('Inversao experimental de LED: testes passaram.');
