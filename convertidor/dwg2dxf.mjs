// dwg2dxf ORIGEN.dwg DESTINO.dxf. LibreDWG (GPL-3.0) corre aquí, en su propio proceso.
import { readFileSync, writeFileSync } from "node:fs";
import createModule from "./node_modules/@mlightcad/libredwg-web/wasm/libredwg-web.js"; // el paquete no exporta esta ruta

const CRITICO = 128; // de aquí en adelante LibreDWG no pudo leer el dibujo; lo menor son avisos
const [origen, destino] = process.argv.slice(2);
const m = await createModule({ print: () => {}, printErr: () => {} });
m.FS.writeFile("e.dwg", readFileSync(origen));
const error = m.dwg_write_dxf("e.dwg", "s.dxf");
const datos = error < CRITICO && m.FS.analyzePath("s.dxf", false).exists ? m.FS.readFile("s.dxf") : null;
if (!datos?.length) {
  console.error(`LibreDWG: error ${error}`);
  process.exit(1);
}
writeFileSync(destino, datos, { flag: "wx" });
