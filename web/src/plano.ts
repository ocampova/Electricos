import type { Dibujo, Nivel, Punto } from "./api";

export const NOMBRES: Record<string, string> = {
  "sala-comedor": "Sala comedor", "sala-tv": "Sala de TV", "cuarto-pilas": "Cuarto de pilas", closet: "Clóset", bano: "Baño",
  cocina: "Cocina", desayunador: "Desayunador", comedor: "Comedor", dormitorio: "Dormitorio", sala: "Sala", oficina: "Oficina",
  "cuarto-maquinas": "Cuarto de máquinas", bodega: "Bodega", cochera: "Cochera", gradas: "Gradas", pasillo: "Pasillo",
  terraza: "Terraza", balcon: "Balcón", corredor: "Corredor", patio: "Patio", jardin: "Jardín", otro: "Otro",
};
export const COMUN = "SC";
export const nombreUnidad = (u: string) => (u === COMUN ? "Áreas comunes" : `Apartamento ${u}`);
/** El apartamento de un tablero o un circuito: TA y CA3 son del A. Null en una casa. */
export const unidadDe = (id: string) => /^[TC](SC|[A-Z])\d*$/.exec(id)?.[1] ?? null;
/** Como se escribe un tablero: TA y TB los de una casa, que por dentro son T1 y T2. */
export const rotulo = (id: string) => {
  const n = Number(/^T([1-9]\d*)$/.exec(id)?.[1] ?? 0);
  return n >= 1 && n <= 26 ? `T${String.fromCharCode(64 + n)}` : id;
};
/** Los apartamentos en uso, y al final las áreas comunes. Vacío en una casa. */
export const unidadesDe = (recintos: { unidad: string | null }[]) =>
  [...new Set(recintos.flatMap((x) => x.unidad ?? []))].sort((a, b) => Number(a === COMUN) - Number(b === COMUN) || a.localeCompare(b));
export const nombreTipo = (t: string | null) => (t ? (NOMBRES[t] ?? t) : "Sin nombre");

export const distancia = (a: Punto, b: Punto) => Math.hypot(a[0] - b[0], a[1] - b[1]);

export function area(p: Punto[]) {
  let s = 0;
  for (let i = 0; i < p.length; i++) {
    const [a, b] = [p[i], p[(i + 1) % p.length]];
    s += a[0] * b[1] - b[0] * a[1];
  }
  return Math.abs(s) / 2;
}

export function contiene(p: Punto[], [x, y]: Punto) {
  let dentro = false;
  for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
    const [[xi, yi], [xj, yj]] = [p[i], p[j]];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) dentro = !dentro;
  }
  return dentro;
}

export function alSegmento(p: Punto, a: Punto, b: Punto) {
  const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1)));
  return distancia(p, [a[0] + t * dx, a[1] + t * dy]);
}

/** El punto interior más alejado de los lados, para poner el nombre. */
export function centro(p: Punto[]): Punto {
  const [xs, ys] = [p.map((q) => q[0]), p.map((q) => q[1])];
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  let mejor: Punto = p[0];
  let d = -Infinity;
  for (let i = 1; i < 12; i++)
    for (let j = 1; j < 12; j++) {
      const q: Punto = [x0 + ((x1 - x0) * i) / 12, y0 + ((y1 - y0) * j) / 12];
      if (!contiene(p, q)) continue;
      // A igual distancia de los lados, gana el más centrado.
      const lejos = Math.min(...p.map((a, k) => alSegmento(q, a, p[(k + 1) % p.length]))) - distancia(q, [(x0 + x1) / 2, (y0 + y1) / 2]) * 0.05;
      if (lejos > d + 1e-9) [mejor, d] = [q, lejos];
    }
  return mejor;
}

export interface Marco {
  aDibujo(p: Punto): Punto;
  aMetros(p: Punto): Punto;
}

/** De los metros del nivel a las unidades del dibujo, y al revés. `origen` es la esquina superior izquierda de la vista. */
export function marco(n: Nivel, dibujo: Dibujo, origen: Punto): Marco | null {
  const f = n.metros_por_unidad.valor;
  if (!f) return null;
  const u = dibujo.por_unidad;
  const [x0, y0] = n.origen_archivo;
  return {
    aDibujo: ([x, y]) => [(x0 + x / f - origen[0]) * u, (origen[1] - y0 - y / f) * u],
    aMetros: ([x, y]) => [(x / u + origen[0] - x0) * f, (origen[1] - y / u - y0) * f],
  };
}

const MURO = 0.15; // m: de la cara interior de una pared a la de afuera

/** Pega un punto a la pared más cercana. El giro deja el símbolo mirando hacia el lado del punto. */
export function pegar(q: Punto, recintos: { exterior: boolean; poligono: Punto[] }[]): { posicion: Punto; giro: number } | null {
  const dentro = recintos.filter((r) => !r.exterior && contiene(r.poligono, q)).sort((a, b) => area(a.poligono) - area(b.poligono))[0];
  let mejor: { posicion: Punto; giro: number } | null = null;
  let d = Infinity;
  for (const r of dentro ? [dentro] : recintos.filter((x) => !x.exterior))
    r.poligono.forEach((v, i) => {
      const w = r.poligono[(i + 1) % r.poligono.length];
      const largo = distancia(v, w);
      const e = alSegmento(q, v, w);
      if (largo < 0.01 || e >= d) return;
      const u: Punto = [(w[0] - v[0]) / largo, (w[1] - v[1]) / largo];
      const t = Math.max(0, Math.min(largo, (q[0] - v[0]) * u[0] + (q[1] - v[1]) * u[1]));
      // El cuarto queda a la izquierda de la dirección (cos, sen) del giro; afuera, la fachada queda a la izquierda.
      const lado = Math.sign(u[0] * (q[1] - v[1]) - u[1] * (q[0] - v[0])) || 1;
      const fuera = dentro ? 0 : MURO;
      d = e;
      mejor = {
        posicion: [v[0] + u[0] * t - u[1] * lado * fuera, v[1] + u[1] * t + u[0] * lado * fuera],
        giro: ((Math.atan2(u[1] * lado, u[0] * lado) * 180) / Math.PI + 360) % 360,
      };
    });
  return mejor;
}

const BASE = 2 ** 20;
/** Busca el extremo de línea del plano más cercano a un punto. */
export function extremos(dibujo: Dibujo) {
  const todos: number[] = [];
  for (const c of dibujo.capas)
    for (const t of c.trazos)
      for (const l of t.lineas) if (l.length <= 40 && todos.length < 400_000) for (let i = 0; i < l.length; i += 2) todos.push(l[i] * BASE + l[i + 1]);
  const orden = Float64Array.from(todos).sort();
  return ([x, y]: Punto, tolerancia: number): Punto | null => {
    let [a, b] = [0, orden.length];
    const desde = (x - tolerancia) * BASE;
    while (a < b) {
      const m = (a + b) >> 1;
      if (orden[m] < desde) a = m + 1;
      else b = m;
    }
    let mejor: Punto | null = null;
    for (let d = tolerancia; a < orden.length && orden[a] <= (x + tolerancia + 1) * BASE; a++) {
      const q: Punto = [Math.floor(orden[a] / BASE), orden[a] % BASE];
      const e = distancia(q, [x, y]);
      if (e < d) [mejor, d] = [q, e];
    }
    return mejor;
  };
}
