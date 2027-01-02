'use strict';

// Shared slot names for the existing explicit cross-platform CI.
const platforms = ['ubuntu-latest', 'ubuntu-24.04-arm', 'macos-15-intel', 'macos-15'];
const py = ['3.11', '3.12', '3.13', '3.14'];
const expectedSlots = py.flatMap(version => platforms.map(os => version + '|' + os));
module.exports={expectedSlots};
