import { CircleCheck, Copy, Gauge, Lightbulb, Minus, MousePointer2, Plug, Plus, RotateCw, SendHorizontal, ToggleRight, Trash2, TriangleAlert, Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { type Diseno, ErrorApi, pedir, type Pedido, type Proyecto, type Punto, type TipoDispositivo, type Zona } from "./api";
import { Alerta, type Asunto, Atras, Mas, Opcion, Plantas, PorRevisar, contar, fecha, mensaje } from "./comun";
import { type Encima, Lienzo } from "./Lienzo";
import { COMUN, contiene, distancia, marco, nombreTipo, nombreUnidad, pegar, rotulo, unidadDe } from "./plano";
import { Aprobar, nuevoId, useDibujo } from "./Recintos";

interface Pieza {
  id: string;
  nivel_id: string;
  tipo: string;
  posicion: Punto;
  rotacion_grados: number;
  altura_m: number | null;
  circuito_id: string | null;
  controla: string[];
}

const TABLERO = "tablero"; // un tablero se edita como una pieza más
const PANEL = "PM"; // está donde está el medidor
/** El primero de cada vivienda: T1 en una casa, TA en el apartamento A. No se puede quitar. */
const esPrincipal = (id: string) => /^T(1|SC|[A-Z])$/.test(id);
/** Al que está conectado un segundo tablero. */
const raizDe = (id: string) => (unidadDe(id) ? `T${unidadDe(id)}` : "T1");
const COLOR: Record<TipoDispositivo["clase"], string> = {
  toma: "#7ee0a0", luz: "#ffe08a", apagador: "#7fd6f5", equipo: "#ffb27a", detector: "#ffc48f", telecom: "#e2a6f0", servicio: "#ff9a8c", tablero: "#ff9a8c",
};
/** Las mismas dos láminas del plano. El tablero sale en ambas. */
const VISTAS: Record<string, [string, (clase: TipoDispositivo["clase"]) => boolean]> = {
  todo: ["Todo", () => true],
  luces: ["Luces", (c) => ["luz", "apagador", "tablero", "servicio"].includes(c)],
  tomas: ["Tomas", (c) => !["luz", "apagador"].includes(c)],
};
/** Los circuitos de una casa, por lo que alimentan: cuatro renglones en vez de veinte. */
const CLASES: [string, (c: Diseno["circuitos"][0]) => boolean][] = [
  ["Luces", (c) => c.uso === "iluminacion" || c.uso === "humo"],
  ["Tomacorrientes", (c) => c.volts === 120 && !["iluminacion", "humo", "prevista"].includes(c.uso)],
  ["Equipos de 240 V", (c) => c.volts !== 120 && c.uso !== "prevista"],
  ["Previstas", (c) => c.uso === "prevista"],
];
const enCurso = (k?: Pedido) => k?.estado === "pendiente" || k?.estado === "en_curso";
const SIN_OCULTAS = new Set<string>();
const SIN_MARCAS: Zona[] = [];
const LADO = 18; // px: lo mínimo que mide un símbolo en pantalla
const numero = (v: number, d = 1) => v.toLocaleString("es-CR", { maximumFractionDigits: d });
const cable = (c: string) => (Number(c) >= 250 ? `${c} kcmil` : `${c} AWG`);

const aPiezas = (d: Diseno): Pieza[] => [
  ...d.dispositivos.map((x) => ({ id: x.id, nivel_id: x.nivel_id, tipo: x.tipo, posicion: x.posicion, rotacion_grados: x.rotacion_grados, altura_m: x.altura_m.valor, circuito_id: x.circuito_id, controla: x.controla })),
  ...d.tableros.flatMap((t) => (t.posicion && t.id !== PANEL ? [{ id: t.id, nivel_id: t.nivel_id, tipo: TABLERO, posicion: t.posicion, rotacion_grados: t.rotacion_grados, altura_m: null, circuito_id: null, controla: [] }] : [])),
];

/** Un punto a `s` metros de la pared, hacia donde mira la pieza. */
const cuerpoEn = (x: Pieza, s: number): Punto => {
  const g = (x.rotacion_grados * Math.PI) / 180;
  return [x.posicion[0] - Math.sin(g) * s, x.posicion[1] + Math.cos(g) * s];
};

function Vacia({ p, d, proponer, ocupado, error }: { p: Proyecto; d: Diseno; proponer: () => void; ocupado: boolean; error: string | null }) {
  return (
    <main className="pagina angosta">
      <h1>Instalación eléctrica</h1>
      {d.recintos_aprobados ? (
        <>
          <p className="suave">
            El programa ubica tomacorrientes, luces, apagadores, equipos y tablero según los cuartos, las puertas y los muebles del plano. Después usted corrige lo que haga falta.
          </p>
          <Alerta>{error}</Alerta>
          <button className="principal" onClick={proponer} disabled={ocupado}>{ocupado ? "Ubicando…" : "Proponer la instalación"}</button>
        </>
      ) : (
        <>
          <p className="suave">La propuesta sale de los cuartos, así que primero hay que aprobarlos.</p>
          <a className="boton principal" href={`#/proyecto/${p.id}/recintos`}>Revisar los cuartos</a>
        </>
      )}
    </main>
  );
}

/** El símbolo tal como sale en el plano. */
function Dibujo({ t }: { t: TipoDispositivo }) {
  const ruta = (l: number[]) => l.reduce((s, v, i) => s + (i % 2 ? ` ${-v}` : `${i ? "L" : "M"}${v}`), "");
  const { lineas, circulos, rellenos, texto, texto_en, texto_alto } = t.simbolo;
  const puntos = [...lineas, ...rellenos].flatMap((l) => l.reduce<Punto[]>((s, v, i) => (i % 2 ? [...s.slice(0, -1), [s[s.length - 1][0], v]] : [...s, [v, 0]]), []))
    .concat(circulos.flatMap(([a, b, c]): Punto[] => [[a - c, b - c], [a + c, b + c]]), texto ? [[texto_en[0] - texto_alto * 0.8, texto_en[1] - texto_alto * 0.6], [texto_en[0] + texto_alto * 0.8, texto_en[1] + texto_alto * 0.6]] : []);
  const [xs, ys] = [puntos.map((q) => q[0]), puntos.map((q) => -q[1])];
  const lado = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0.3) * 1.25;
  const [cx, cy] = [(Math.max(...xs) + Math.min(...xs)) / 2, (Math.max(...ys) + Math.min(...ys)) / 2];
  return (
    <svg viewBox={`${cx - lado / 2} ${cy - lado / 2} ${lado} ${lado}`} aria-hidden stroke={COLOR[t.clase]} fill="none">
      {lineas.map((l, i) => <path key={i} d={ruta(l)} />)}
      {circulos.map(([a, b, c], i) => <circle key={i} cx={a} cy={-b} r={c} />)}
      {rellenos.map((l, i) => <path key={i} d={ruta(l)} fill={COLOR[t.clase]} />)}
      {texto && <text x={texto_en[0]} y={-texto_en[1] + texto_alto * 0.42} fontSize={texto_alto * 1.15} textAnchor="middle" fill={COLOR[t.clase]} stroke="none" fontWeight="700">{texto}</text>}
    </svg>
  );
}

export function Instalacion({ p, admin, cargar, fallo }: { p: Proyecto; admin: boolean; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
  const [r, setR] = useState<Diseno | null>(null);
  const [ed, setEd] = useState<Pieza[]>([]);
  const [pasado, setPasado] = useState<Pieza[][]>([]);
  const [nivelId, setNivelId] = useState<string | null>(null);
  const [elegido, setElegido] = useState<string | null>(null);
  const [vista, setVista] = useState("todo");
  const [circuito, setCircuito] = useState<string | null>(null);
  const [agregar, setAgregar] = useState<string | null>(null); // tipo que se está poniendo
  const [enlazando, setEnlazando] = useState(false); // eligiendo las luces de un apagador
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [aprobando, setAprobando] = useState(false);
  const [especial, setEspecial] = useState(false);
  const [unidad, setUnidad] = useState<string | null>(null); // el apartamento que se está viendo
  const [charla, setCharla] = useState(false); // la pestaña del asistente
  const arrastre = useRef<string | null>(null);
  const movio = useRef(false);

  const traer = useCallback(async () => {
    const nuevo = await pedir<Diseno>("GET", `/proyectos/${p.id}/diseno`);
    setR(nuevo);
    setEd(nuevo.propuesto ? aPiezas(nuevo) : []);
    setPasado([]);
    setAgregar(null);
    setEnlazando(false);
    return nuevo;
  }, [p.id]);
  const mostrar = useCallback((e: unknown) => (e instanceof ErrorApi && e.estado === 401 ? fallo(e) : setError(mensaje(e))), [fallo]);
  useEffect(() => {
    traer().catch(mostrar);
  }, [traer, mostrar]);

  // Se espera aunque la persona esté en la otra pestaña.
  const esperando = enCurso(r?.pedidos?.at(-1));
  const alTerminar = useRef(cargar);
  alTerminar.current = cargar;
  useEffect(() => {
    if (!esperando) return;
    const t = setInterval(async () => {
      try {
        const k = await pedir<Pedido>("GET", `/proyectos/${p.id}/pedidos/ultimo`);
        if (enCurso(k)) return;
        clearInterval(t);
        if (k.revision !== null) {
          await traer();
          await alTerminar.current();
        } else setR((x) => x && { ...x, pedidos: [...x.pedidos.filter((y) => y.id !== k.id), k] }); // sin tocar lo que se esté corrigiendo
      } catch (e) {
        mostrar(e);
      }
    }, 2000);
    return () => clearInterval(t);
  }, [esperando, p.id, traer, mostrar]);

  // Mientras se repasa, la propuesta puede cambiar: se muestra cuando está lista.
  const repasando = !!r?.repasando;
  useEffect(() => {
    if (!repasando) return;
    const t = setInterval(() => traer().then((x) => (x.repasando ? undefined : alTerminar.current())).catch(mostrar), 4000);
    return () => clearInterval(t);
  }, [repasando, traer, mostrar]);

  const listo = !!r?.propuesto;
  const sucio = listo && JSON.stringify(aPiezas(r)) !== JSON.stringify(ed);
  useEffect(() => {
    if (!sucio) return;
    const avisar = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", avisar);
    return () => removeEventListener("beforeunload", avisar);
  }, [sucio]);

  const nivel = listo ? (r.niveles.find((n) => n.id === nivelId) ?? r.niveles[0]) : undefined;
  const { d, error: errorPlano } = useDibujo(nivel?.archivo_id, fallo);
  const m = useMemo(() => (nivel && d ? marco(nivel, d.dibujo, d.origen) : null), [nivel, d]);
  const recintos = useMemo(
    () => (listo ? r.recintos.filter((x) => x.nivel_id === nivel?.id).map((x) => ({ tipo: x.tipo.valor, exterior: !!x.exterior.valor, unidad: x.unidad.valor, poligono: x.poligono })) : []),
    [r, listo, nivel],
  );
  const piezas = useMemo(() => ed.filter((x) => x.nivel_id === nivel?.id), [ed, nivel]);
  const pieza = ed.find((x) => x.id === elegido && x.nivel_id === nivel?.id);
  const tipoDe = (x: Pieza) => r!.tipos[x.tipo];

  const foco = useMemo<Zona | undefined>(() => {
    // Los dispositivos de afuera también tienen que verse.
    const puntos = m ? [...recintos.flatMap((x) => x.poligono), ...piezas.map((x) => cuerpoEn(x, 0.4))].map(m.aDibujo) : [];
    if (!puntos.length) return;
    const [xs, ys] = [puntos.map((q) => q[0]), puntos.map((q) => q[1])];
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    // Solo al cambiar de planta: mientras se edita, la vista no se mueve.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nivel?.id, d, !m]);
  const medida = useMemo(() => ({ valor: (nivel?.metros_por_unidad.valor ?? 1) / (d?.dibujo.por_unidad ?? 1), unidad: "m" }), [nivel, d]);

  if (!r || !nivel || repasando)
    return r && !r.propuesto ? (
      <Vacia p={p} d={r} ocupado={ocupado} error={error} proponer={() => proponer()} />
    ) : (
      <main className="pagina" aria-busy={!error}>
        {error ? <Alerta>{error}</Alerta> : <p role="status">{repasando ? "Ubicando tomacorrientes, luces y equipos. Puede tardar unos minutos." : "Cargando la instalación…"}</p>}
        <a href={`#/proyecto/${p.id}`}>Volver al proyecto</a>
      </main>
    );

  async function intentar(f: () => Promise<void>) {
    setOcupado(true);
    setError(null);
    try {
      await f();
    } catch (e) {
      mostrar(e);
    }
    setOcupado(false);
  }
  function proponer() {
    if (listo && !confirm("Se reemplaza toda la instalación por una propuesta nueva. ¿Continuar?")) return;
    intentar(async () => {
      await pedir("POST", `/proyectos/${p.id}/diseno/propuesta`, { base: r!.numero });
      setElegido(null);
      setCircuito(null);
      await traer();
      await cargar();
    });
  }

  const cambiar = (f: (v: Pieza[]) => Pieza[]) => {
    setPasado((v) => [...v.slice(-99), ed]);
    setEd(f(ed));
    setError(null);
  };
  const enPieza = (id: string, c: Partial<Pieza>) => cambiar((v) => v.map((x) => (x.id === id ? { ...x, ...c } : x)));
  const deshacer = () => {
    if (!pasado.length) return;
    setEd(pasado[pasado.length - 1]);
    setPasado(pasado.slice(0, -1));
  };
  const usar = (tipo: string | null) => {
    setAgregar(tipo);
    setEnlazando(false);
    if (tipo) setElegido(null);
  };
  const elegir = (id: string | null) => {
    setElegido(id);
    setEnlazando(false);
    const suya = ed.find((x) => x.id === id);
    const u = suya && (unidadDe(suya.tipo === TABLERO ? suya.id : (suya.circuito_id ?? "")) ?? unidadEn(cuerpoEn(suya, 0.12)));
    if (u) setUnidad(u);
    if (id) {
      setCircuito(null);
      setCharla(false);
    }
  };
  const eliminar = (id: string) => {
    cambiar((v) => v.filter((x) => x.id !== id).map((x) => (x.controla.includes(id) ? { ...x, controla: x.controla.filter((i) => i !== id) } : x)));
    elegir(null);
  };
  const redondear = ([x, y]: Punto): Punto => [Math.round(x * 1000) / 1000, Math.round(y * 1000) / 1000];
  /** Lo de pared se pega a la pared más cercana; lo de cielo queda donde se suelta. */
  const ubicar = (tipo: string, q: Punto): Pick<Pieza, "posicion" | "rotacion_grados"> => {
    const g = r.tipos[tipo].muro ? pegar(q, recintos) : null;
    return g ? { posicion: redondear(g.posicion), rotacion_grados: Math.round(g.giro * 10) / 10 } : { posicion: redondear(q), rotacion_grados: 0 };
  };
  const edificio = r.unidades.length > 0;
  /** El apartamento de un punto del plano; afuera no se sabe. */
  const unidadEn = (q: Punto) => recintos.find((x) => contiene(x.poligono, q))?.unidad ?? null;
  /** El que se eligió, si está en esta planta; si no, el primero que esté. */
  const aqui = r.unidades.filter((u) => recintos.some((x) => x.unidad === u.id));
  const una = (aqui.find((u) => u.id === unidad) ?? aqui[0] ?? r.unidades[0])?.id ?? null;
  /** Los circuitos donde cabe un tipo, según su tensión. En un edificio, solo los del mismo apartamento. */
  const posibles = (tipo: string, q: Punto) => {
    const u = edificio ? unidadEn(q) : null;
    return r.circuitos.filter((c) => (!r.tipos[tipo].volts || c.volts === r.tipos[tipo].volts) && (!u || unidadDe(c.id) === u));
  };
  const conCircuito = (tipo: string) => ["toma", "luz", "equipo", "detector"].includes(r.tipos[tipo].clase);
  /** El circuito más usado en ese cuarto para lo mismo; si no hay, el del vecino más cercano. */
  const sugerido = (tipo: string, q: Punto): string | null => {
    if (!conCircuito(tipo) || r.tipos[tipo].clase === "equipo") return null;
    const cuarto = recintos.find((x) => contiene(x.poligono, q));
    const iguales = piezas.filter((x) => x.circuito_id && (!cuarto?.unidad || unidadDe(x.circuito_id) === cuarto.unidad) && r.tipos[x.tipo].clase === r.tipos[tipo].clase && r.tipos[x.tipo].volts === r.tipos[tipo].volts);
    const cerca = (l: Pieza[]) => l.sort((a, b) => distancia(a.posicion, q) - distancia(b.posicion, q))[0]?.circuito_id;
    return cerca(cuarto ? iguales.filter((x) => contiene(cuarto.poligono, x.posicion)) : []) ?? cerca([...iguales]) ?? null;
  };
  const poner = (tipo: string, q: Punto) => {
    const tableros = new Set(ed.filter((x) => x.tipo === TABLERO).map((x) => x.id));
    const lugar = ubicar(tipo, q);
    const base = edificio ? `T${unidadEn(cuerpoEn({ ...lugar } as Pieza, 0.12)) ?? una}` : "T";
    const id = tipo === TABLERO ? Array.from({ length: 99 }, (_, i) => (edificio && !i ? base : `${base}${i + 1}`)).find((i) => !tableros.has(i))! : nuevoId();
    cambiar((v) => [...v.filter((x) => x.id !== id), { id, nivel_id: nivel.id, tipo, ...lugar, altura_m: r.tipos[tipo].altura_m, circuito_id: sugerido(tipo, q), controla: [] }]);
    setAgregar(null);
    if (!VISTAS[vista][1](r.tipos[tipo].clase)) setVista("todo");
    elegir(id);
  };

  // --- Dibujo ---
  const visible = (x: Pieza) => x.id === elegido || VISTAS[vista][1](tipoDe(x).clase);
  const cuerpo = (x: Pieza, k = 1): Punto => cuerpoEn(x, tipoDe(x).muro ? 0.12 * k : 0);
  const activos = circuito ?? pieza?.circuito_id ?? null;
  const encima: Encima = {
    marcando: agregar !== null || enlazando,
    pintar(g, aPx) {
      if (!m) return;
      const px = (q: Punto) => aPx(m.aDibujo(q));
      const [o, uno] = [px([0, 0]), px([1, 0])];
      const metro = Math.hypot(uno[0] - o[0], uno[1] - o[1]);
      const k = Math.min(3, Math.max(1, LADO / (0.24 * metro)));
      const porId = new Map(piezas.map((x) => [x.id, x]));
      g.lineWidth = 1;
      g.strokeStyle = "rgb(185 214 211 / 0.35)";
      g.fillStyle = "rgb(124 224 211 / 0.09)";
      for (const x of recintos) {
        g.beginPath();
        for (const q of x.poligono) g.lineTo(...px(q));
        g.closePath();
        if (edificio && x.unidad === una) g.fill();
        g.stroke();
      }
      const curva = (a: Punto, b: Punto) => {
        const [u, v] = [px(a), px(b)];
        g.beginPath();
        g.moveTo(...u);
        g.quadraticCurveTo((u[0] + v[0]) / 2 + (v[1] - u[1]) * 0.15, (u[1] + v[1]) / 2 - (v[0] - u[0]) * 0.15, ...v);
        g.stroke();
      };
      for (const [c, tramos] of Object.entries(r.rutas)) {
        if (activos && c !== activos) continue;
        g.strokeStyle = activos ? "#7ce0d3" : "rgb(124 224 211 / 0.3)";
        g.lineWidth = activos ? 2 : 1;
        for (const [i, j] of tramos) {
          const [a, b] = [porId.get(i), porId.get(j)];
          if (a && b && visible(b) && b.circuito_id === c && (a.tipo === TABLERO || a.circuito_id === c)) curva(cuerpo(a, k), cuerpo(b, k));
        }
      }
      g.setLineDash([5, 4]);
      g.lineWidth = 1.5;
      for (const x of piezas.filter(visible))
        for (const i of x.controla) {
          const luz = porId.get(i);
          if (!luz || (x.id !== elegido && i !== elegido)) continue;
          g.strokeStyle = COLOR.apagador;
          curva(cuerpo(x, k), cuerpo(luz, k));
        }
      g.setLineDash([]);
      const luces = enlazando ? new Set(pieza?.controla) : null;
      for (const x of piezas.filter(visible)) {
        const t = tipoDe(x);
        const giro = (x.rotacion_grados * Math.PI) / 180;
        const [co, se] = [Math.cos(giro) * k, Math.sin(giro) * k];
        const lugar = (a: number, b: number) => px([x.posicion[0] + a * co - b * se, x.posicion[1] + a * se + b * co]);
        const apagado = luces ? t.clase !== "luz" && x.id !== elegido : activos && x.circuito_id !== activos && !(x.tipo === TABLERO && (!activos || r.circuitos.find((c) => c.id === activos)?.tablero_id === x.id)) && x.id !== elegido;
        if (x.id === elegido || luces?.has(x.id)) {
          g.fillStyle = "rgb(255 255 255 / 0.22)";
          g.beginPath();
          g.arc(...px(cuerpo(x, k)), 0.2 * k * metro + 4, 0, 7);
          g.fill();
        }
        g.globalAlpha = apagado ? 0.25 : 1;
        g.strokeStyle = g.fillStyle = conCircuito(x.tipo) && !x.circuito_id ? "#ff6b5e" : COLOR[t.clase];
        g.lineWidth = 1.6;
        for (const l of t.simbolo.lineas) {
          g.beginPath();
          for (let i = 0; i < l.length; i += 2) g.lineTo(...lugar(l[i], l[i + 1]));
          g.stroke();
        }
        for (const [a, b, radio] of t.simbolo.circulos) {
          g.beginPath();
          g.arc(...lugar(a, b), radio * k * metro, 0, 7);
          g.stroke();
        }
        for (const l of t.simbolo.rellenos) {
          g.beginPath();
          for (let i = 0; i < l.length; i += 2) g.lineTo(...lugar(l[i], l[i + 1]));
          g.fill();
        }
        g.textAlign = "center";
        if (t.simbolo.texto) {
          g.font = `700 ${Math.round(t.simbolo.texto_alto * 1.15 * k * metro)}px 'Archivo Variable', sans-serif`;
          const [a, b] = lugar(...t.simbolo.texto_en);
          g.fillText(t.simbolo.texto, a, b + t.simbolo.texto_alto * 0.42 * k * metro);
        }
        if (x.circuito_id && conCircuito(x.tipo) && (metro > 85 || x.circuito_id === activos)) {
          g.fillStyle = "#e6f0ef";
          g.font = "500 11px 'Archivo Variable', sans-serif";
          const [a, b] = t.muro ? lugar(0, t.simbolo.texto && t.simbolo.texto_en[1] > 0.2 ? 0.52 : 0.36) : lugar(0.24, 0.16);
          g.fillText(x.circuito_id, a, b + 4);
        }
        g.globalAlpha = 1;
      }
    },
    baja(q, px) {
      if (agregar || enlazando) return false;
      const x = tocada(q, px);
      if (!x) return false;
      arrastre.current = x.id;
      return true;
    },
    mueve(q, _, arrastrando) {
      const id = arrastre.current;
      if (!arrastrando || !id || !m) return;
      if (elegido !== id) elegir(id);
      const x = ed.find((y) => y.id === id)!;
      if (!movio.current) setPasado((v) => [...v.slice(-99), ed]);
      movio.current = true;
      const lugar = ubicar(x.tipo, m.aMetros(q));
      setEd((v) => v.map((y) => (y.id === id ? { ...y, ...lugar } : y)));
    },
    suelta() {
      arrastre.current = null;
      movio.current = false;
    },
    toca(q, px) {
      if (!m) return;
      if (agregar) return poner(agregar, m.aMetros(q));
      const x = tocada(q, px, enlazando);
      if (enlazando && pieza) {
        if (x) enPieza(pieza.id, { controla: pieza.controla.includes(x.id) ? pieza.controla.filter((i) => i !== x.id) : [...pieza.controla, x.id] });
        return;
      }
      setCircuito(null);
      elegir(x?.id ?? null);
    },
  };
  function tocada(q: Punto, px: number, soloLuces = false) {
    if (!m) return;
    const radio = Math.max(16 * px, 0.16 / medida.valor);
    return piezas
      .filter((x) => visible(x) && (!soloLuces || (tipoDe(x).clase === "luz" && x.tipo !== "luz-emergencia")))
      .map((x) => ({ x, d: distancia(m.aDibujo(cuerpo(x)), q) }))
      .filter((y) => y.d < radio)
      .sort((a, b) => a.d - b.d)[0]?.x;
  }

  const guardar = async () => {
    await pedir("PUT", `/proyectos/${p.id}/diseno`, {
      base: r.numero,
      dispositivos: ed.filter((x) => x.tipo !== TABLERO),
      tableros: ed.filter((x) => x.tipo === TABLERO).map((t) => ({ id: t.id, nivel_id: t.nivel_id, posicion: t.posicion, rotacion_grados: t.rotacion_grados })),
    });
    const nuevo = await traer();
    await cargar();
    return nuevo;
  };
  // Las luces de la planta en más o menos circuitos. Lo que falte guardar se guarda antes.
  const repartir = (circuitos: number) =>
    intentar(async () => {
      const base = sucio ? (await guardar()).numero : r.numero;
      await pedir("POST", `/proyectos/${p.id}/diseno/luces`, { base, nivel_id: nivel.id, circuitos, unidad: una });
      setCircuito(null);
      await traer();
      await cargar();
    });
  const copiar = () =>
    intentar(async () => {
      const base = sucio ? (await guardar()).numero : r.numero;
      await pedir("POST", `/proyectos/${p.id}/diseno/copiar`, { base, unidad: una });
      await traer();
      await cargar();
    });
  const aprobar = async (clave: string) => {
    await pedir("POST", `/proyectos/${p.id}/aprobaciones`, { sha256: r.sha256, clave, etapa: "diseno", especial });
    await cargar();
    location.hash = `#/proyecto/${p.id}`;
  };

  const ir = (h: Diseno["hallazgos"][0]) => {
    if (h.nivel_id) setNivelId(h.nivel_id);
    if (h.codigo === "sin-medidor") return usar("medidor");
    if (h.codigo === "sin-tablero") {
      setUnidad(unidadDe(h.objetos[0] ?? "") ?? unidad);
      return usar(TABLERO);
    }
    const x = ed.find((y) => y.id === h.objetos[0]);
    if (x) elegir(x.id);
  };
  const lleva = (h: Diseno["hallazgos"][0]) => ["sin-medidor", "sin-tablero"].includes(h.codigo) || ed.some((x) => x.id === h.objetos[0]);
  // Una línea por aviso: lo que pasa a la vista y qué hacer al abrirlo.
  const asunto = (h: Diseno["hallazgos"][0]): Asunto => {
    if (lleva(h)) return { texto: h.texto, bloquea: h.bloquea, ir: () => ir(h) };
    const [, texto = h.texto, hacer] = /^(.{12,}?)(?:: |\. )(.+)$/.exec(h.texto) ?? [];
    return { texto, bloquea: h.bloquea, detalle: hacer && <p>{hacer[0].toUpperCase() + hacer.slice(1)}.</p> };
  };
  // «Tomacorrientes generales 3» no dice nada; los cuartos que alimenta, sí.
  const donde: Record<string, string> = {};
  for (const c of r.circuitos) {
    const suyas = ed.filter((x) => x.circuito_id === c.id && conCircuito(x.tipo));
    donde[c.id] = r.niveles.flatMap((n) => {
      const cuartos = [...new Set(suyas.filter((x) => x.nivel_id === n.id).map((x) => r.recintos.find((y) => y.nivel_id === n.id && contiene(y.poligono, cuerpo(x)))?.tipo.valor ?? null))]
        .map((t) => (t ? nombreTipo(t).toLowerCase().replace(" tv", " TV") : "exterior"));
      const lista = cuartos.length > 4 ? `${cuartos.slice(0, 3).join(", ")} y más` : cuartos.join(", ");
      return !lista ? [] : r.niveles.length > 1 ? [`${n.nombre}: ${lista}`] : [lista[0].toUpperCase() + lista.slice(1)];
    }).join(". ");
  }
  const variosTableros = (id: string) => ed.filter((x) => x.tipo === TABLERO && unidadDe(x.id) === unidadDe(id)).length > 1;
  // Con varios tableros, los circuitos se agrupan como en el cuadro del plano.
  const grupos = r.tableros.filter((t) => t.id !== PANEL && unidadDe(t.id) === una).map((t) => ({ t, circuitos: r.circuitos.filter((c) => c.tablero_id === t.id) }));
  const suyos = grupos.flatMap((g) => g.circuitos);
  const sinTablero = ed.some((x) => x.id === (una ? `T${una}` : "T1")) && !ed.some((x) => x.tipo === TABLERO && unidadDe(x.id) === una && x.nivel_id === nivel.id) && una !== COMUN;
  const luces = piezas.filter((x) => tipoDe(x).clase === "luz" && x.circuito_id && unidadDe(x.circuito_id) === una);
  const iguales = r.unidades.find((u) => u.id === una)?.iguales ?? [];
  const lucesAqui = luces.length;
  const deLuces = [...new Set(luces.map((x) => x.circuito_id))];
  const conversa = r.asistente && r.recintos_aprobados;
  const faltan = r.hallazgos.filter((h) => h.bloquea);
  const bloques = (grupos.length > 1
    ? grupos.map(({ t, circuitos }) => ({ nombre: `Tablero ${rotulo(t.id)}, ${r.niveles.find((n) => n.id === t.nivel_id)?.nombre.toLowerCase()}`, circuitos }))
    : CLASES.map(([nombre, es]) => ({ nombre, circuitos: suyos.filter(es) }))
  ).map((g) => ({ ...g, circuitos: g.circuitos.filter((c) => vista === "todo" || (vista === "luces") === CLASES[0][1](c)) })).filter((g) => g.circuitos.length);
  const reparto = deLuces.length > 0 && (
    <div className="cuantos" role="group" aria-label="Circuitos de luces en esta planta">
      <span>Repartir las luces en<small>Unas {Math.round(lucesAqui / deLuces.length)} por circuito en esta planta</small></span>
      <button aria-label="Quitar un circuito de luces" disabled={ocupado || deLuces.length < 2} onClick={() => repartir(deLuces.length - 1)}><Minus aria-hidden /></button>
      <strong aria-live="polite">{deLuces.length}</strong>
      <button aria-label="Agregar un circuito de luces" disabled={ocupado || deLuces.length >= lucesAqui} onClick={() => repartir(deLuces.length + 1)}><Plus aria-hidden /></button>
    </div>
  );
  const guia = agregar ? `Toque donde va: ${r.tipos[agregar].nombre.toLowerCase()}` : enlazando ? "Toque las luces que enciende este apagador" : null;
  const herramientas: [string | null, string, typeof Plug][] = [
    [null, "Elegir", MousePointer2], ["toma", "Toma", Plug], ["luz", "Luz", Lightbulb], ["apagador", "Apagador", ToggleRight], ["salida-equipo", "Otro", Plus],
  ];

  return (
    <main className="visor recintos">
      <h1 className="solo-lector">Instalación de {p.nombre}</h1>
      <div className="plano">
        {d ? (
          <Lienzo dibujo={d.dibujo} ocultas={SIN_OCULTAS} resaltada={null} marcas={SIN_MARCAS} medida={medida} encima={encima} foco={foco} />
        ) : (
          <div className="sin-plano" role="status"><p>{errorPlano ?? "Cargando el plano…"}</p></div>
        )}
        {m && (
          <div className="herramientas dibujar" role="toolbar" aria-label="Agregar al plano">
            {herramientas.map(([tipo, nombre, Icono]) => (
              <button key={nombre} aria-pressed={agregar === tipo && !enlazando} onClick={() => usar(tipo)} title={tipo ? `Agregar: ${r.tipos[tipo].nombre.toLowerCase()}` : "Elegir y mover"}>
                <Icono aria-hidden />
                <span>{nombre}</span>
              </button>
            ))}
            <button onClick={deshacer} disabled={!pasado.length} title="Deshacer (Ctrl+Z)">
              <Undo2 aria-hidden />
              <span>Deshacer</span>
            </button>
          </div>
        )}
        {guia && (
          <p className="guia" role="status">
            {guia}
            <button onClick={() => { setAgregar(null); setEnlazando(false); }}>{enlazando ? "Listo" : "Cancelar"}</button>
          </p>
        )}
      </div>
      <aside aria-label="Instalación">
        {conversa && (
          <div className="pestanas" role="tablist" onKeyDown={(e) => {
            if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
            setCharla(!charla);
            document.getElementById(charla ? "tab-revisar" : "tab-asistente")?.focus();
          }}>
            {[false, true].map((x) => (
              <button key={String(x)} role="tab" id={x ? "tab-asistente" : "tab-revisar"} aria-selected={charla === x} aria-controls="panel" tabIndex={charla === x ? 0 : -1} onClick={() => setCharla(x)}>
                {x ? "Pedir cambios" : "Revisar"}
              </button>
            ))}
          </div>
        )}
        {conversa && charla ? (
          <>
            <Asistente p={p} r={r} sucio={sucio} traer={async () => { await traer(); await cargar(); }} fallo={mostrar}
              enviado={(k) => { setError(null); setR((x) => x && { ...x, pedidos: [...x.pedidos, k] }); }} />
            <Alerta>{error}</Alerta>
          </>
        ) : (
        <>
        <div className="contenido" {...(conversa && { id: "panel", role: "tabpanel", "aria-labelledby": "tab-revisar" })}>
          <Plantas niveles={r.niveles} actual={nivel.id} cambiar={(id) => { setNivelId(id); elegir(null); usar(null); }} />
          <fieldset className="segmentos plantas">
            <legend className="solo-lector">Ver</legend>
            {Object.entries(VISTAS).map(([k, [nombre]]) => (
              <label key={k}>
                <input type="radio" name="vista" checked={vista === k} onChange={() => { setVista(k); elegir(null); }} />
                <span>{nombre}</span>
              </label>
            ))}
          </fieldset>
          {pieza ? (
            <section className="ficha-recinto">
              <Atras ir={() => elegir(null)}>Todos los circuitos</Atras>
              <h2>{pieza.tipo !== TABLERO ? tipoDe(pieza).nombre : edificio ? `Tablero ${pieza.id}, ${nombreUnidad(unidadDe(pieza.id)!).toLowerCase().replace(/ (.)$/, (x) => x.toUpperCase())}` : esPrincipal(pieza.id) ? `Tablero principal (${rotulo(pieza.id)})` : `Tablero ${rotulo(pieza.id)}`}</h2>
              <p className="menor">
                {nombreTipo(recintos.find((x) => contiene(x.poligono, cuerpo(pieza)))?.tipo ?? "Exterior")}. Arrástrelo para moverlo{tipoDe(pieza).muro ? "; se pega a la pared" : ""}.
                {!sucio && r.falla_tierra.includes(pieza.id) && " Necesita protección de falla a tierra (GFCI) por su lugar."}
              </p>
              {pieza.tipo === TABLERO && edificio && esPrincipal(pieza.id) && <p className="menor">Sale del panel de medidores, donde tiene su medidor y su protección.</p>}
              {pieza.tipo === TABLERO && variosTableros(pieza.id) && (
                <p className="menor">{esPrincipal(pieza.id) ? `Alimenta ${edificio ? "al otro tablero del apartamento" : "a los demás tableros"}.` : `Lo alimenta el ${rotulo(raizDe(pieza.id))}.`} Cada circuito sale del tablero de su planta.</p>
              )}
              {pieza.tipo !== TABLERO && (
                <>
                  <label>
                    ¿Qué es?
                    <select value={pieza.tipo} onChange={(e) => {
                      const tipo = e.target.value;
                      const t = r.tipos[tipo];
                      const c = posibles(tipo, cuerpo(pieza)).some((x) => x.id === pieza.circuito_id) && conCircuito(tipo) ? pieza.circuito_id : null;
                      enPieza(pieza.id, { tipo, altura_m: t.altura_m, circuito_id: c, controla: t.clase === "apagador" ? pieza.controla : [], ...(t.muro !== tipoDe(pieza).muro ? ubicar(tipo, pieza.posicion) : {}) });
                    }}>
                      {Object.entries(r.tipos).filter(([k]) => k !== TABLERO).map(([k, t]) => <option key={k} value={k}>{t.nombre}</option>)}
                    </select>
                  </label>
                  {conCircuito(pieza.tipo) && (
                    <label>
                      Circuito
                      <select value={pieza.circuito_id ?? ""} onChange={(e) => enPieza(pieza.id, { circuito_id: e.target.value || null })}>
                        <option value="">Elija el circuito</option>
                        {r.circuitos.filter((c) => c.id === pieza.circuito_id || posibles(pieza.tipo, cuerpo(pieza)).includes(c)).map((c) => <option key={c.id} value={c.id}>{c.id}. {c.descripcion}</option>)}
                      </select>
                    </label>
                  )}
                  {tipoDe(pieza).muro && (
                    <label>
                      Altura (m)
                      <input type="number" inputMode="decimal" min="0" max="6" step="0.05" value={pieza.altura_m ?? ""}
                        onChange={(e) => enPieza(pieza.id, { altura_m: e.target.value === "" ? null : Math.min(6, Math.max(0, Number(e.target.value))) })} />
                    </label>
                  )}
                  {tipoDe(pieza).clase === "apagador" && (
                    <p className="menor">{pieza.controla.length ? `Enciende ${contar(pieza.controla.length, "luz", "luces")}.` : "Todavía no enciende ninguna luz."}</p>
                  )}
                </>
              )}
              <div className="acciones">
                {tipoDe(pieza).clase === "apagador" && (
                  <button aria-pressed={enlazando} onClick={() => setEnlazando(!enlazando)}><Lightbulb aria-hidden />Elegir luces</button>
                )}
                {tipoDe(pieza).muro && (
                  <button onClick={() => enPieza(pieza.id, { rotacion_grados: (pieza.rotacion_grados + 90) % 360 })}><RotateCw aria-hidden />Girar</button>
                )}
                {!(pieza.tipo === TABLERO && esPrincipal(pieza.id)) && <button onClick={() => eliminar(pieza.id)}><Trash2 aria-hidden />Eliminar</button>}
              </div>
            </section>
          ) : (
            <>
              {r.recintos_aprobados && <PorRevisar key={r.numero} asuntos={r.hallazgos.filter((h) => !h.bloquea || !sucio).map(asunto)} />}
              <section>
                {edificio && (
                  <label>
                    Apartamento
                    <select value={una ?? ""} onChange={(e) => {
                      const u = e.target.value;
                      setUnidad(u);
                      setCircuito(null);
                      const donde = r.recintos.filter((x) => x.unidad.valor === u);
                      if (donde.length && !donde.some((x) => x.nivel_id === nivel.id)) setNivelId(donde[0].nivel_id);
                    }}>
                      {r.unidades.map((u) => <option key={u.id} value={u.id}>{u.nombre}</option>)}
                    </select>
                  </label>
                )}
                {iguales.length > 0 && (
                  <div className="copiar">
                    <p className="menor">{iguales.length > 1 ? "Son iguales" : "Es igual"} {iguales.length > 1 ? `${iguales.slice(0, -1).join(", ")} y ${iguales.at(-1)}` : iguales[0]}. Corrija uno y copie el resultado.</p>
                    <button disabled={ocupado} onClick={() => confirm(`La instalación del apartamento ${una} reemplaza la de ${iguales.join(", ")}. ¿Continuar?`) && copiar()}><Copy aria-hidden />Copiar a los iguales</button>
                  </div>
                )}
                <h2>{contar(suyos.length, "circuito", "circuitos")}</h2>
                <p className="menor">Toque uno para verlo en el plano. Arrastre un símbolo para moverlo.</p>
                {bloques.map(({ nombre, circuitos }, i) => (
                  <details key={`${vista} ${una} ${nombre}`} className="grupo" open={vista !== "todo" || (grupos.length > 1 && !i)}>
                    <summary>{nombre}<span className="menor">{circuitos.length}</span></summary>
                    {nombre === CLASES[0][0] && reparto}
                    <ul className="lista-recintos">
                  {circuitos.map((c) => (
                    <li key={c.id}>
                      <button aria-pressed={circuito === c.id} onClick={() => {
                        setCircuito(circuito === c.id ? null : c.id);
                        // Si todo el circuito está en otra planta, se muestra esa.
                        const suyas = ed.filter((x) => x.circuito_id === c.id);
                        if (circuito !== c.id && suyas.length && !suyas.some((x) => x.nivel_id === nivel.id)) setNivelId(suyas[0].nivel_id);
                      }}>
                        <span>{c.id}. {c.descripcion}{donde[c.id] && <small>{donde[c.id]}</small>}</span>
                        <span className="menor">{c.interruptor_a === null ? "Falta" : `${c.interruptor_a} A`}</span>
                      </button>
                      {circuito === c.id && (
                        <p className="menor detalle">
                          {[contar(ed.filter((x) => x.circuito_id === c.id && conCircuito(x.tipo)).length, "salida", "salidas"),
                            c.calibre_fase && cable(c.calibre_fase), c.longitud_m !== null && `${numero(c.longitud_m)} m hasta la más lejana`,
                            c.caida_pct !== null && `caída de ${numero(c.caida_pct, 2)} %`, c.falla_arco && "con protección AFCI"].filter(Boolean).join(", ")}.
                        </p>
                      )}
                    </li>
                  ))}
                    </ul>
                  </details>
                ))}
                {grupos.length > 1 && vista === "luces" && reparto}
                <a href={`#/proyecto/${p.id}/calculo`} className="con-icono"><Gauge aria-hidden />Ver el cuadro de cargas</a>
              </section>
              <Mas>
              <details className="simbologia">
                <summary>Qué significa cada símbolo</summary>
                <ul>
                  {Object.entries(r.tipos).map(([k, t]) => [t, ed.filter((x) => x.tipo === k).length] as const).filter(([, n]) => n).map(([t, n]) => (
                    <li key={t.nombre}><Dibujo t={t} /><span>{t.nombre}</span><span className="menor">{n}</span></li>
                  ))}
                </ul>
              </details>
                {sinTablero && (
                  <Opcion titulo="Otro tablero" ayuda="Esta planta no tiene tablero propio. Si le pone uno, sus circuitos salen de él.">
                    <button onClick={() => usar(TABLERO)}>Poner un tablero aquí</button>
                  </Opcion>
                )}
                <Opcion titulo="Empezar de cero" ayuda="Vuelve a ubicar todo. Lo que haya corregido se reemplaza.">
                  <button onClick={proponer} disabled={ocupado}>Proponer de nuevo</button>
                </Opcion>
              </Mas>
            </>
          )}
        </div>
        <footer>
          <Alerta>{error}</Alerta>
          {!r.recintos_aprobados ? (
            <p className="aviso">
              <TriangleAlert className="atencion" aria-hidden />
              <span>Los cuartos cambiaron. <a href={`#/proyecto/${p.id}/recintos`}>Apruébelos de nuevo</a> para seguir.</span>
            </p>
          ) : r.aprobacion && !sucio ? (
            <p className="aviso">
              <CircleCheck className="bien" aria-hidden />
              Aprobada por {r.aprobacion.nombre} el {fecha(r.aprobacion.cuando)}.
            </p>
          ) : (
            <>
              {faltan.length > 0 && !sucio && <p className="menor">Para aprobar, resuelva lo marcado en rojo arriba.</p>}
              <div className="acciones">
                {admin && (
                  <button className="principal" disabled={ocupado || (!sucio && faltan.length > 0)}
                    onClick={() => intentar(async () => {
                      const ultima = sucio ? await guardar() : r;
                      if (ultima.hallazgos.some((h) => h.bloquea)) setError("Se guardó, pero todavía falta algo para aprobar.");
                      else setAprobando(true);
                    })}>
                    Aprobar instalación
                  </button>
                )}
                <button disabled={!sucio || ocupado} onClick={() => intentar(async () => void (await guardar()))}>{sucio ? "Guardar" : "Guardado"}</button>
              </div>
              {!admin && faltan.length === 0 && <p className="menor">Solo quien administra el equipo puede aprobar.</p>}
            </>
          )}
        </footer>
        </>
        )}
      </aside>
      {aprobando && (
        <Aprobar titulo="Aprobar la instalación" cerrar={() => setAprobando(false)} aprobar={aprobar} extra={!edificio &&
            <label className="opcion">
              <input type="checkbox" checked={especial} onChange={(e) => setEspecial(e.target.checked)} />
              <span>Esta casa es un caso especial: no aprender de sus cambios</span>
            </label>
          }>
          Confirma la ubicación de {contar(r.dispositivos.length, "dispositivo", "dispositivos")} y sus {contar(r.circuitos.length, "circuito", "circuitos")}. Con esto se genera el plano eléctrico, que sigue siendo un borrador.
        </Aprobar>
      )}
      <Teclas activo={!aprobando} accion={(e) => {
        if (e.key === "Escape") return agregar || enlazando ? (setAgregar(null), setEnlazando(false)) : elegir(null), true;
        if ((e.key === "Delete" || e.key === "Backspace") && pieza && !(pieza.tipo === TABLERO && esPrincipal(pieza.id))) return eliminar(pieza.id), true;
        if (e.key.toLowerCase() === "z" && (e.ctrlKey || e.metaKey)) return deshacer(), true;
        return false;
      }} />
    </main>
  );
}

/** Los cambios se piden conversando. Cada uno llega como cualquier otro: guardado, sin aprobar y fácil de deshacer. */
function Asistente({ p, r, sucio, enviado, traer, fallo }: {
  p: Proyecto; r: Diseno; sucio: boolean; enviado: (k: Pedido) => void; traer: () => Promise<void>; fallo: (e: unknown) => void;
}) {
  const [texto, setTexto] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const ultimo = r.pedidos.at(-1);
  const esperando = enCurso(ultimo);
  useEffect(() => {
    panel.current?.scrollTo(0, panel.current.scrollHeight);
  }, [ultimo?.id, ultimo?.estado]);
  const hacer = async (f: () => Promise<unknown>) => {
    setOcupado(true);
    try {
      await f();
    } catch (e) {
      fallo(e);
    }
    setOcupado(false);
  };
  const puede = !ocupado && !sucio && !esperando && !!texto.trim();
  const enviar = () => hacer(async () => {
    await pedir("POST", `/proyectos/${p.id}/pedidos`, { base: r.numero, texto });
    setTexto("");
    enviado(await pedir<Pedido>("GET", `/proyectos/${p.id}/pedidos/ultimo`));
  });
  return (
    <>
      <div ref={panel} id="panel" role="tabpanel" aria-labelledby="tab-asistente" className="charla">
        {!ultimo && (
          <div className="ejemplos">
            <p>Escriba qué quiere cambiar, como se lo diría a un dibujante. Puede contestarle y corregirlo.</p>
            {["Agregue un tomacorriente a cada lado de la cama en los dormitorios", "Pase el televisor de la sala a la pared de enfrente"].map((x) => (
              <button key={x} onClick={() => setTexto(x)}>{x}</button>
            ))}
          </div>
        )}
        <ol role="log" aria-label="Conversación">
          {r.pedidos.map((k) => (
            <li key={k.id}>
              <p className="mio"><span className="solo-lector">Pedido: </span>{k.texto}</p>
              {enCurso(k) ? <p className="menor pensando">Trabajando en el plano. Puede tardar un par de minutos.</p> : (
                <div className="suyo">
                  <p><span className="solo-lector">Asistente: </span>{k.respuesta}</p>
                  {k.deshecho ? <p className="menor">Este cambio se deshizo.</p> : k.revision !== null && (
                    <p className="menor cambio">
                      <CircleCheck className="bien" aria-hidden />
                      Plano cambiado, sin aprobar
                      {k.revision === r.numero && (
                        <button className="enlace" disabled={ocupado || sucio}
                          onClick={() => hacer(async () => { await pedir("POST", `/proyectos/${p.id}/pedidos/${k.id}/deshacer`); await traer(); })}>
                          Deshacer
                        </button>
                      )}
                    </p>
                  )}
                </div>
              )}
            </li>
          ))}
        </ol>
      </div>
      <footer>
        <form className="redactar" onSubmit={(e) => { e.preventDefault(); if (puede) enviar(); }}>
          <textarea aria-label="Mensaje para el asistente" required maxLength={1000} rows={2} value={texto} onChange={(e) => setTexto(e.target.value)}
            placeholder={ultimo ? "Conteste o pida otro cambio" : "¿Qué hay que cambiar?"}
            onKeyDown={(e) => {
              // En el teléfono, Enter hace otra línea.
              if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing || !matchMedia("(pointer: fine)").matches) return;
              e.preventDefault();
              if (puede) enviar();
            }} />
          <button className="principal" disabled={!puede} aria-label="Enviar" title="Enviar"><SendHorizontal aria-hidden /></button>
        </form>
        <p className="menor">{sucio ? "Guarde primero lo que está corrigiendo en el plano." : "Es inteligencia artificial y puede equivocarse. No escriba nombres ni direcciones."}</p>
      </footer>
    </>
  );
}

function Teclas({ activo, accion }: { activo: boolean; accion: (e: KeyboardEvent) => boolean }) {
  const ultima = useRef(accion);
  ultima.current = accion;
  useEffect(() => {
    if (!activo) return;
    const oir = (e: KeyboardEvent) => {
      if (!(e.target as HTMLElement).matches("input, select, textarea") && ultima.current(e)) e.preventDefault();
    };
    addEventListener("keydown", oir);
    return () => removeEventListener("keydown", oir);
  }, [activo]);
  return null;
}
