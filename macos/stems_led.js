/* Proposed REV1 stem LED polarity, independent of Frida. */
(function (root) {
  'use strict';
  function rev1StemLed(status, control, value) {
    if (![0x97, 0x99, 0x9b, 0x9d].includes(status) ||
        control < 0x30 || control > 0x32 || (value !== 0 && value !== 127)) return null;
    return value === 0 ? 127 : 0;
  }
  root.rev1StemLed = rev1StemLed;
  if (typeof module !== 'undefined' && module.exports) module.exports = {rev1StemLed};
})(globalThis);
