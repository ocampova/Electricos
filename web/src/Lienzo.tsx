import { Maximize, Minus, Plus, Ruler } from "lucide-react";
import { type PointerEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Dibujo, Punto, Zona } from "./api";

interface Vista {
  x: number; // esquina superior izquierda, en unidades del dibujo
  y: number;
  k: number; // píxeles por unidad del dibujo
}

/** Algo editable sobre el plano. Los puntos van en unidades del dibujo; `px` es cuánto mide un píxel. */
export interface Encima {
  pintar(g: CanvasRenderingContext2D, aPx: (p: Punto) => Punto): void;
  /** true si va a arrastrar algo; si no, se mueve el plano. */
  baja(p: Punto, px: number): boolean;
  mueve(p: Punto, px: number, arrastrando: boolean): void;
  suelta(): void;
  toca(p: Punto, px: number): void;
  marcando: boolean;
}

/** Los colores muy oscuros (azul puro, por ejemplo) no se ven sobre el fondo: se aclaran. */
function legible(hex: string) {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const luz = (0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]) / 255;
  const mezcla = luz < 0.56 ? (0.56 - luz) / (1 - luz) : 0;
  return `rgb(${c.map((v) => Math.round(v + (255 - v) * mezcla)).join(" ")})`;
}

function trazar(ruta: Path2D, p: number[], cerrar: boolean) {
  ruta.moveTo(p[0], p[1]);
  for (let i = 2; i < p.length; i += 2) ruta.lineTo(p[i], p[i + 1]);
  if (cerrar) ruta.closePath();
}

const unir = (zs: Zona[]): Zona => [
  Math.min(...zs.map((z) => z[0])),
  Math.min(...zs.map((z) => z[1])),
  Math.max(...zs.map((z) => z[2])),
  Math.max(...zs.map((z) => z[3])),
];

/** La medida redonda (1, 2 o 5 por potencia de 10) más grande que cabe en `max`. */
function redonda(max: number) {
  const p = 10 ** Math.floor(Math.log10(max));
  return [5, 2, 1].map((n) => n * p).find((n) => n <= max) ?? p;
}

const largo = (v: number, unidad: string) =>
  `${v.toLocaleString("es-CR", { maximumFractionDigits: v < 10 ? 2 : 1 })} ${unidad}`;

export function Lienzo(props: {
  dibujo: Dibujo;
  ocultas: Set<string>;
  resaltada: string | null;
  marcas: Zona[];
  /** Cuánto mide una unidad del dibujo, y en qué unidad. */
  medida: { valor: number; unidad: string };
  encima?: Encima;
  /** Zona a la que se lleva la vista cuando cambia. */
  foco?: Zona;
}) {
  const { dibujo, ocultas, resaltada, marcas, medida, encima, foco } = props;
  const lienzo = useRef<HTMLCanvasElement>(null);
  const vista = useRef<Vista | null>(null);
  const punteros = useRef(new Map<number, Punto>());
  const cuadro = useRef(0);
  const vuelo = useRef(0);
  const [regla, setRegla] = useState({ px: 0, texto: "" });
  const [midiendo, setMidiendo] = useState(false);
  const [puntos, setPuntos] = useState<Punto[]>([]);
  const cursor = useRef<Punto | null>(null);
  const movido = useRef(false);
  const arrastrando = useRef(false);

  const capas = useMemo(
    () =>
      dibujo.capas.map((c) => ({
        nombre: c.nombre,
        trazos: c.trazos.map((t) => {
          const lineas = new Path2D();
          const areas = new Path2D();
          for (const l of t.lineas) trazar(lineas, l, false);
          for (const a of t.areas) for (const contorno of a) trazar(areas, contorno, true);
          return { color: legible(t.color), lineas, areas };
        }),
      })),
    [dibujo],
  );

  const pintar = useCallback(() => {
    const c = lienzo.current;
    const v = vista.current;
    const g = c?.getContext("2d");
    if (!c || !v || !g) return;
    const d = devicePixelRatio;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, c.width, c.height);
    g.setTransform(v.k * d, 0, 0, v.k * d, -v.x * v.k * d, -v.y * v.k * d);
    g.lineWidth = 1 / v.k;
    g.lineJoin = "round";
    for (const capa of capas) {
      if (ocultas.has(capa.nombre)) continue;
      g.globalAlpha = resaltada && resaltada !== capa.nombre ? 0.15 : encima ? 0.6 : marcas.length ? 0.45 : 1;
      for (const t of capa.trazos) {
        g.fillStyle = g.strokeStyle = t.color;
        g.fill(t.areas, "evenodd");
        g.stroke(t.lineas);
      }
    }
    g.globalAlpha = 1;
    // Las marcas y la medida se dibujan en píxeles, para que no cambien de grosor.
    g.setTransform(d, 0, 0, d, 0, 0);
    const aPx = ([x, y]: Punto): Punto => [(x - v.x) * v.k, (y - v.y) * v.k];
    encima?.pintar(g, aPx);
    g.strokeStyle = "#ffb84d";
    g.fillStyle = "rgb(255 184 77 / 0.16)";
    g.lineWidth = 2;
    for (const [x0, y0, x1, y1] of marcas) {
      const [a, b] = aPx([x0, y0]);
      const [e, f] = aPx([x1, y1]);
      g.beginPath();
      g.roundRect(a - 5, b - 5, e - a + 10, f - b + 10, 4);
      g.fill();
      g.stroke();
    }
    const tramo = puntos.length === 1 && cursor.current ? [puntos[0], cursor.current] : puntos;
    if (tramo.length) {
      const [a, b = a] = tramo.map(aPx);
      g.strokeStyle = g.fillStyle = "#7ce0d3";
      g.beginPath();
      g.moveTo(...a);
      g.lineTo(...b);
      g.stroke();
      for (const p of [a, b]) {
        g.beginPath();
        g.arc(...p, 4, 0, 7);
        g.fill();
      }
      if (tramo.length === 2) {
        const texto = largo(Math.hypot(tramo[1][0] - tramo[0][0], tramo[1][1] - tramo[0][1]) * medida.valor, medida.unidad);
        g.font = "600 14px 'Archivo Variable', sans-serif";
        const ancho = g.measureText(texto).width + 16;
        const [x, y] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 22];
        g.beginPath();
        g.roundRect(x - ancho / 2, y - 14, ancho, 26, 5);
        g.fill();
        g.fillStyle = "#0f262b";
        g.textAlign = "center";
        g.fillText(texto, x, y + 4);
      }
    }
    const m = redonda((130 / v.k) * medida.valor);
    const px = Math.round((m / medida.valor) * v.k);
    setRegla((r) => (r.px === px ? r : { px, texto: largo(m, medida.unidad) }));
  }, [capas, ocultas, resaltada, marcas, medida, puntos, encima]);

  const pedirCuadro = useCallback(() => {
    cancelAnimationFrame(cuadro.current);
    cuadro.current = requestAnimationFrame(pintar);
  }, [pintar]);
  useEffect(pedirCuadro, [pedirCuadro]);

  const encuadrar = useCallback((z: Zona): Vista => {
    const c = lienzo.current!;
    const [w, h] = [z[2] - z[0] || 1, z[3] - z[1] || 1];
    // Se deja libre el espacio de las herramientas, arriba, y de la regla, abajo.
    // En pantallas angostas la barra de dibujo pasa abajo.
    const [arriba, abajo] = [72, encima && c.clientWidth < 700 ? 112 : 52];
    const alto = Math.max(80, c.clientHeight - arriba - abajo);
    const k = Math.min((c.clientWidth - 32) / w, alto / h);
    return { k, x: (z[0] + z[2]) / 2 - c.clientWidth / 2 / k, y: (z[1] + z[3]) / 2 - (arriba + alto / 2) / k };
  }, [!encima]);
  const todo = useMemo<Zona>(
    () => foco ?? (dibujo.marcas.plantas?.length ? unir(dibujo.marcas.plantas) : [0, 0, dibujo.ancho, dibujo.alto]),
    [dibujo, foco],
  );

  const pintarRef = useRef(pedirCuadro);
  pintarRef.current = pedirCuadro;
  /** Lleva la vista a `fin`; el movimiento ayuda a no perder el lugar. */
  const volar = useCallback((fin: Vista) => {
    cancelAnimationFrame(vuelo.current);
    const ini = vista.current;
    const inicio = performance.now();
    if (!ini || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      vista.current = fin;
      return pintarRef.current();
    }
    const c = lienzo.current!;
    const centro = (v: Vista): Punto => [v.x + c.clientWidth / 2 / v.k, v.y + c.clientHeight / 2 / v.k];
    const [a, b] = [centro(ini), centro(fin)];
    const paso = (ahora: number) => {
      const t = Math.min(1, (ahora - inicio) / 240);
      const s = 1 - (1 - t) ** 4;
      const k = ini.k * (fin.k / ini.k) ** s;
      vista.current = {
        k,
        x: a[0] + (b[0] - a[0]) * s - c.clientWidth / 2 / k,
        y: a[1] + (b[1] - a[1]) * s - c.clientHeight / 2 / k,
      };
      pintarRef.current();
      if (t < 1) vuelo.current = requestAnimationFrame(paso);
    };
    vuelo.current = requestAnimationFrame(paso);
  }, []);

  useEffect(() => {
    const c = lienzo.current!;
    let ajustada = !!vista.current;
    if (ajustada) volar(encuadrar(todo));
    const o = new ResizeObserver(() => {
      c.width = c.clientWidth * devicePixelRatio;
      c.height = c.clientHeight * devicePixelRatio;
      if (!ajustada && c.clientWidth) {
        vista.current = encuadrar(todo);
        ajustada = true;
      }
      pintarRef.current();
    });
    o.observe(c);
    return () => {
      o.disconnect();
      cancelAnimationFrame(vuelo.current);
    };
  }, [encuadrar, todo, volar]);

  useEffect(() => {
    if (marcas.length) {
      const [x0, y0, x1, y1] = unir(marcas);
      const m = Math.max(x1 - x0, y1 - y0) * 0.08; // algo de contexto alrededor
      volar(encuadrar([x0 - m, y0 - m, x1 + m, y1 + m]));
    };
  }, [marcas, volar, encuadrar]);

  const acercar = useCallback(
    (factor: number, px: number, py: number) => {
      const v = vista.current;
      if (!v) return;
      cancelAnimationFrame(vuelo.current);
      const base = encuadrar(todo).k;
      const k = Math.min(base * 400, Math.max(base / 8, v.k * factor));
      vista.current = { k, x: v.x + px / v.k - px / k, y: v.y + py / v.k - py / k };
      pintarRef.current();
    },
    [encuadrar, todo],
  );
  const mover = (dx: number, dy: number) => {
    const v = vista.current;
    if (!v) return;
    cancelAnimationFrame(vuelo.current);
    vista.current = { ...v, x: v.x - dx / v.k, y: v.y - dy / v.k };
    pedirCuadro();
  };
  const alCentro = (factor: number) =>
    acercar(factor, lienzo.current!.clientWidth / 2, lienzo.current!.clientHeight / 2);

  useEffect(() => {
    const c = lienzo.current!;
    const rueda = (e: WheelEvent) => {
      e.preventDefault(); // React registra la rueda como pasiva y no deja evitar el desplazamiento
      acercar(Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0015)), e.offsetX, e.offsetY);
    };
    c.addEventListener("wheel", rueda, { passive: false });
    return () => c.removeEventListener("wheel", rueda);
  }, [acercar]);

  const lugar = (e: PointerEvent): Punto => {
    const r = lienzo.current!.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  };
  const alDibujo = ([x, y]: Punto): Punto => [vista.current!.x + x / vista.current!.k, vista.current!.y + y / vista.current!.k];

  const baja = (e: PointerEvent<HTMLCanvasElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    punteros.current.set(e.pointerId, lugar(e));
    movido.current = punteros.current.size > 1;
    if (movido.current && arrastrando.current) encima?.suelta(); // dos dedos: acercar, no arrastrar
    arrastrando.current = !movido.current && !midiendo && !!vista.current && !!encima?.baja(alDibujo(lugar(e)), 1 / vista.current.k);
  };
  const mueve = (e: PointerEvent) => {
    const p = lugar(e);
    const antes = punteros.current.get(e.pointerId);
    if (antes) {
      const otro = [...punteros.current].find(([id]) => id !== e.pointerId)?.[1];
      if (otro) {
        const d = (a: Punto) => Math.hypot(a[0] - otro[0], a[1] - otro[1]);
        acercar(d(p) / (d(antes) || 1), (p[0] + otro[0]) / 2, (p[1] + otro[1]) / 2);
        mover((p[0] - antes[0]) / 2, (p[1] - antes[1]) / 2);
      } else if (movido.current || Math.hypot(p[0] - antes[0], p[1] - antes[1]) > 4) {
        movido.current = true;
        if (arrastrando.current) encima?.mueve(alDibujo(p), 1 / vista.current!.k, true);
        else mover(p[0] - antes[0], p[1] - antes[1]);
      } else return;
      punteros.current.set(e.pointerId, p);
    }
    if (!antes && !midiendo && vista.current) encima?.mueve(alDibujo(p), 1 / vista.current.k, false);
    if (midiendo && puntos.length === 1 && vista.current) {
      cursor.current = alDibujo(p);
      pedirCuadro();
    }
  };
  const sube = (e: PointerEvent) => {
    punteros.current.delete(e.pointerId);
    if (arrastrando.current) encima?.suelta();
    arrastrando.current = false;
    if (!midiendo && !movido.current && e.type === "pointerup" && vista.current) encima?.toca(alDibujo(lugar(e)), 1 / vista.current.k);
    if (midiendo && !movido.current && e.type === "pointerup" && vista.current) {
      const p = alDibujo(lugar(e));
      cursor.current = p;
      setPuntos((v) => (v.length === 1 ? [v[0], p] : [p]));
    }
  };
  const tecla = (e: React.KeyboardEvent) => {
    const accion = {
      "+": () => alCentro(1.4),
      "=": () => alCentro(1.4),
      "-": () => alCentro(1 / 1.4),
      "0": () => volar(encuadrar(todo)),
      ArrowLeft: () => mover(60, 0),
      ArrowRight: () => mover(-60, 0),
      ArrowUp: () => mover(0, 60),
      ArrowDown: () => mover(0, -60),
      Escape: () => alternarMedir(false),
    }[e.key];
    if (accion) {
      e.preventDefault();
      accion();
    }
  };
  const alternarMedir = (si: boolean) => {
    setMidiendo(si);
    setPuntos([]);
  };

  return (
    <div className="lienzo">
      <canvas ref={lienzo} tabIndex={0} role="img" className={midiendo || encima?.marcando ? "midiendo" : undefined}
        aria-label="Plano. Flechas para mover, más y menos para acercar, cero para verlo completo."
        onPointerDown={baja} onPointerMove={mueve} onPointerUp={sube} onPointerCancel={sube} onKeyDown={tecla}
        onDoubleClick={(e) => !midiendo && !encima && acercar(2, e.nativeEvent.offsetX, e.nativeEvent.offsetY)}
      />
      <div className="herramientas" role="toolbar" aria-label="Herramientas del plano">
        <button onClick={() => alCentro(1.5)} aria-label="Acercar" title="Acercar (+)">
          <Plus aria-hidden />
        </button>
        <button onClick={() => alCentro(1 / 1.5)} aria-label="Alejar" title="Alejar (-)">
          <Minus aria-hidden />
        </button>
        <button onClick={() => volar(encuadrar(todo))} aria-label="Ver todo" title="Ver todo (0)">
          <Maximize aria-hidden />
        </button>
        <button onClick={() => alternarMedir(!midiendo)} aria-pressed={midiendo} title="Medir entre dos puntos">
          <Ruler aria-hidden />
          Medir
        </button>
      </div>
      {midiendo && puntos.length !== 2 && (
        <p className="guia" role="status">
          {puntos.length ? "Marque el segundo punto" : "Marque el primer punto, por ejemplo un lado de una puerta"}
        </p>
      )}
      <div className="regla" aria-label={`Escala: el tramo mide ${regla.texto}`}>
        <span>{regla.texto}</span>
        <i style={{ width: regla.px }} />
      </div>
    </div>
  );
}
