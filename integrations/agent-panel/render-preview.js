// Pure rendering from a verified snapshot; no layout, routing or output writes.
const fs = require('node:fs');
const crypto = require('node:crypto');
const {pathToFileURL} = require('node:url');
(async()=>{
const [input, expectedHash, kind, renderer] = process.argv.slice(2);
if (!['pcb', 'schematic'].includes(kind)) throw Error('Unknown preview kind');
const bytes = fs.readFileSync(input);
if (crypto.createHash('sha256').update(bytes).digest('hex') !== expectedHash) throw Error('Circuit changed');
const module = await import(pathToFileURL(renderer).href);
const circuit = JSON.parse(bytes.toString('utf8'));
if (!Array.isArray(circuit)) throw Error('Invalid circuit');
const options = {width: 1800, height: 1200, includeVersion: false};
const svg = kind === 'pcb' ? module.convertCircuitJsonToPcbSvg(circuit, options)
  : module.convertCircuitJsonToSchematicSvg(circuit, options);
process.stdout.write(svg);

})().catch(()=>{process.exitCode=1;});
