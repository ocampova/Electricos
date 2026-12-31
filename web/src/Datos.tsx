import { Plus, Trash2 } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { type Condiciones, ErrorApi, pedir, type Proyecto, type Requisitos } from "./api";
import { Alerta, contar, mensaje } from "./comun";
import { COMUN, nombreTipo, unidadesDe } from "./plano";

interface Equipo {
  id: string;
  tipo: string;
  recinto_id: string | null;
  carga_w: number | null;
  volts: 120 | 240 | null;
  con_neutro: boolean | null;
}
interface Datos {
  tipo_vivienda: Requisitos["tipo_vivienda"];
  corriente_cortocircuito_a: number | null;
  condiciones: Condiciones;
  equipos: Equipo[];
  fuera_de_alcance: string[];
}

export const EQUIPOS: Record<string, string> = {
  cocina: "Cocina eléctrica", horno: "Horno", extractor: "Extractor de cocina", refrigeradora: "Refrigeradora", congelador: "Congelador",
  microondas: "Microondas", lavaplatos: "Lavaplatos", triturador: "Triturador", lavadora: "Lavadora", secadora: "Secadora",
  "calentador-paso": "Calentador de agua de paso", "tanque-agua-caliente": "Tanque de agua caliente", "ducha-electrica": "Ducha eléctrica",
  "aire-acondicionado": "Aire acondicionado", "bomba-agua": "Bomba de agua", porton: "Portón eléctrico", otro: "Otro equipo",
};
export const ALCANCE: Record<string, string> = {
  "paneles-solares": "Paneles solares o baterías", "cargador-vehiculo": "Cargador de vehículo", generador: "Generador o planta",
  trifasico: "Servicio trifásico", piscina: "Piscina o jacuzzi",
};
const DE_TODOS = ["porton", "bomba-agua"];
const nuevoId = () => `w${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;

const aDatos = (r: Requisitos): Datos => ({
  tipo_vivienda: r.tipo_vivienda,
  corriente_cortocircuito_a: r.servicio.corriente_cortocircuito_a.valor,
  condiciones: Object.fromEntries(Object.entries(r.condiciones).map(([k, d]) => [k, d.valor])) as unknown as Condiciones,
  equipos: r.equipos.map((e) => ({ id: e.id, tipo: e.tipo, recinto_id: e.recinto_id, carga_w: e.carga_w.valor, volts: e.volts.valor, con_neutro: e.con_neutro.valor })),
  fuera_de_alcance: r.fuera_de_alcance,
});

function Numero({ valor, cambiar, unidad, habitual, ...resto }: { habitual?: string; valor: number | null; cambiar: (v: number | null) => void; unidad: string; min: number; max: number; "aria-label"?: string }) {
  return (
    <span className="con-unidad">
      <input type="number" inputMode="decimal" step="any" placeholder={habitual} value={valor ?? ""} onChange={(e) => cambiar(Number.isNaN(e.target.valueAsNumber) ? null : e.target.valueAsNumber)} {...resto} />
      <span aria-hidden>{unidad}</span>
    </span>
  );
}

export function DatosElectricos({ p, cargar, fallo }: { p: Proyecto; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
  const [r, setR] = useState<Requisitos | null>(null);
  const tecnicos = useRef<boolean | null>(null); // abiertos solo si al entrar ya había algo
  const [d, setD] = useState<Datos | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [quitado, setQuitado] = useState<[Equipo, number] | null>(null);

  const conError = useCallback((e: unknown) => (e instanceof ErrorApi && e.estado === 401 ? fallo(e) : setError(mensaje(e))), [fallo]);
  useEffect(() => {
    pedir<Requisitos>("GET", `/proyectos/${p.id}/requisitos`).then((x) => {
      setR(x);
      setD(aDatos(x));
    }, conError);
  }, [p.id, conError]);
  const sucio = !!r && !!d && JSON.stringify(aDatos(r)) !== JSON.stringify(d);
  useEffect(() => {
    if (!sucio) return;
    const avisar = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", avisar);
    return () => removeEventListener("beforeunload", avisar);
  }, [sucio]);

  if (!r || !d)
    return (
      <main className="pagina" aria-busy={!error}>
        {error ? <Alerta>{error}</Alerta> : <p role="status">Cargando los datos…</p>}
        <a href={`#/proyecto/${p.id}`}>Volver al proyecto</a>
      </main>
    );
  if (!r.aprobados)
    return (
      <main className="pagina angosta">
        <h1>Datos eléctricos</h1>
        <p className="suave">Los equipos se ubican en los cuartos, así que primero hay que aprobarlos. {r.completados && "Los datos que ya guardó se conservan."}</p>
        <a className="boton principal" href={`#/proyecto/${p.id}/recintos`}>Revisar los cuartos</a>
      </main>
    );

  const poner = (c: Partial<Datos>) => setD({ ...d, ...c });
  const condicion = (c: Partial<Condiciones>) => poner({ condiciones: { ...d.condiciones, ...c } });
  const equipo = (id: string, c: Partial<Equipo>) => poner({ equipos: d.equipos.map((e) => (e.id === id ? { ...e, ...c } : e)) });
  const agregar = (tipo: string, recinto_id: string | null) =>
    poner({ equipos: [...d.equipos, { id: nuevoId(), tipo, recinto_id, carga_w: null, volts: null, con_neutro: null }] });
  // Dos dormitorios se distinguen por número; con varias plantas, también por planta.
  const cuenta: Record<string, number> = {};
  const apartamentos = unidadesDe(r.recintos).filter((u) => u !== COMUN);
  const lugares = r.recintos.map((x) => {
    const clave = `${x.nivel_id} ${x.unidad} ${x.tipo}`;
    cuenta[clave] = (cuenta[clave] ?? 0) + 1;
    const varios = r.recintos.filter((y) => y.nivel_id === x.nivel_id && y.unidad === x.unidad && y.tipo === x.tipo).length > 1;
    const planta = r.niveles.length > 1 ? `${r.niveles.find((n) => n.id === x.nivel_id)?.nombre}: ` : "";
    return { id: x.id, nombre: `${x.unidad ? (x.unidad === COMUN ? "Común: " : `${x.unidad}: `) : planta}${nombreTipo(x.tipo)}${varios ? ` ${cuenta[clave]}` : ""}` };
  });
  const lugar = (id: string | null) => lugares.find((l) => l.id === id)?.nombre;
  const sugeridos = r.sugeridos.filter((s) => !d.equipos.some((e) => e.tipo === s.tipo && e.recinto_id === s.recinto_id));

  const c = d.condiciones;
  const vacios =
    [d.corriente_cortocircuito_a, ...Object.entries(c).flatMap(([k, v]) => (k.endsWith("_acometida") ? [] : [v]))].filter((v) => v === null).length +
    d.equipos.reduce((n, e) => n + [apartamentos.length ? true : e.recinto_id, e.carga_w, e.volts, e.volts === 120 ? true : e.con_neutro].filter((v) => v === null).length, 0);

  const guardar = async (e: FormEvent) => {
    e.preventDefault();
    setOcupado(true);
    setError(null);
    try {
      await pedir("PUT", `/proyectos/${p.id}/requisitos`, { base: r.numero, ...d });
      await cargar();
      location.hash = `#/proyecto/${p.id}/calculo`;
    } catch (x) {
      conError(x);
      setOcupado(false);
    }
  };
  tecnicos.current ??= d.corriente_cortocircuito_a !== null || Object.values(c).some((v) => v !== null);
  const texto = (v: string) => (v.trim() ? v : null);

  return (
    <main className="pagina datos">
      <h1>Datos eléctricos</h1>
      <p className="suave">Llene lo que sepa. Lo que deje vacío se calcula con valores habituales. El servicio es monofásico, 120/240 V, tres hilos.</p>
      <form onSubmit={guardar}>
        <section>
          <h2>Vivienda</h2>
          {apartamentos.length > 0 && <p>Es un edificio de {contar(apartamentos.length, "apartamento", "apartamentos")}. Cada uno lleva su medidor, su tablero y sus detectores de humo. Lo que es de todos sale del tablero de áreas comunes.</p>}
          {!apartamentos.length && (
            <div className="campos">
              <label>
                Tipo de vivienda
                <select value={d.tipo_vivienda} onChange={(e) => poner({ tipo_vivienda: e.target.value as Datos["tipo_vivienda"] })}>
                  <option value="casa">Casa</option>
                  <option value="apartamento">Apartamento</option>
                </select>
              </label>
            </div>
          )}
          {d.tipo_vivienda === "apartamento" && !apartamentos.length && <p className="menor">Se agregan detectores de humo con su propio circuito.</p>}
        </section>

        <section>
          <h2>Equipos</h2>
          <p className="menor">Aires, calentadores, bombas y similares. Los tomacorrientes y las luces no van aquí. Use los vatios de la placa o de la ficha del equipo.</p>
          {d.equipos.length > 0 && (
            <ul className="equipos">
              {d.equipos.map((e) => {
                const nombre = EQUIPOS[e.tipo] ?? e.tipo;
                return (
                  <li key={e.id}>
                    <label>
                      Equipo
                      <select value={e.tipo} onChange={(x) => equipo(e.id, { tipo: x.target.value })}>
                        {[...new Set([...r.tipos, e.tipo])].map((t) => (
                          <option key={t} value={t}>{EQUIPOS[t] ?? t}</option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Dónde
                      <select value={e.recinto_id ?? ""} onChange={(x) => equipo(e.id, { recinto_id: x.target.value || null })}>
                        <option value="">{!apartamentos.length ? "Por definir" : DE_TODOS.includes(e.tipo) ? "Áreas comunes" : "Uno en cada apartamento"}</option>
                        {lugares.map((l) => (
                          <option key={l.id} value={l.id}>{l.nombre}</option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Carga
                      <Numero valor={e.carga_w} cambiar={(v) => equipo(e.id, { carga_w: v })} unidad="W" min={1} max={100000} />
                    </label>
                    <label>
                      Tensión
                      <select value={e.volts ?? ""} onChange={(x) => equipo(e.id, { volts: (Number(x.target.value) || null) as Equipo["volts"], con_neutro: null })}>
                        <option value="">No sé</option>
                        <option value="120">120 V</option>
                        <option value="240">240 V</option>
                      </select>
                    </label>
                    <label>
                      Neutro
                      <select disabled={e.volts === 120} value={e.volts === 120 || e.con_neutro ? "si" : e.con_neutro === false ? "no" : ""}
                        onChange={(x) => equipo(e.id, { con_neutro: x.target.value ? x.target.value === "si" : null })}>
                        <option value="">No sé</option>
                        <option value="si">Lo usa</option>
                        <option value="no">No lo usa</option>
                      </select>
                    </label>
                    <button type="button" className="icono" aria-label={`Quitar ${nombre}`} title="Quitar"
                      onClick={() => {
                        setQuitado([e, d.equipos.indexOf(e)]);
                        poner({ equipos: d.equipos.filter((x) => x.id !== e.id) });
                      }}>
                      <Trash2 aria-hidden />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          {quitado && (
            <p className="menor" role="status">
              Se quitó {EQUIPOS[quitado[0].tipo] ?? quitado[0].tipo}.{" "}
              <button type="button" className="enlace" onClick={() => { poner({ equipos: [...d.equipos.slice(0, quitado[1]), quitado[0], ...d.equipos.slice(quitado[1])] }); setQuitado(null); }}>Deshacer</button>
            </p>
          )}
          <div className="acciones">
            <button type="button" onClick={() => agregar("otro", null)}>
              <Plus aria-hidden />
              Agregar equipo
            </button>
          </div>
          {sugeridos.length > 0 && (
            <div className="sugeridos">
              <p className="menor">Dibujados en el plano. Agregue los que sean eléctricos:</p>
              <div className="acciones">
                {sugeridos.map((s) => (
                  <button type="button" key={`${s.tipo}${s.recinto_id}`} onClick={() => agregar(s.tipo, s.recinto_id)}>
                    <Plus aria-hidden />
                    {EQUIPOS[s.tipo]}, {lugar(s.recinto_id)}
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>

        <details className="tecnicos" open={tecnicos.current}>
          <summary>Datos técnicos</summary>
          <p className="menor">Si no los llena, se usa lo que dice en gris.</p>
          {r.anterior && (
            <div className="acciones">
              <button type="button" onClick={() => setD({ ...d, condiciones: r.anterior!.condiciones })}>Usar los de «{r.anterior.proyecto}»</button>
            </div>
          )}
          <div className="campos">
            <label>
              Material del conductor
              <select value={c.material_conductor ?? ""} onChange={(e) => condicion({ material_conductor: e.target.value || null })}>
                <option value="">Cobre, lo habitual</option>
                <option value="cobre">Cobre</option>
                <option value="aluminio">Aluminio</option>
              </select>
            </label>
            <label>
              Aislamiento
              <input list="aislamientos" maxLength={40} placeholder="THHN/THWN-2" value={c.aislamiento ?? ""} onChange={(e) => condicion({ aislamiento: texto(e.target.value) })} />
              <datalist id="aislamientos">{["THHN", "THWN", "THWN-2", "THHN/THWN-2", "XHHW-2", "RHW-2"].map((x) => <option key={x} value={x} />)}</datalist>
            </label>
            <label>
              Canalización
              <input list="canalizaciones" maxLength={40} placeholder="PVC" value={c.canalizacion ?? ""} onChange={(e) => condicion({ canalizacion: texto(e.target.value) })} />
              <datalist id="canalizaciones">{["PVC", "EMT", "ENT", "IMC", "Tubo metálico flexible"].map((x) => <option key={x} value={x} />)}</datalist>
            </label>
            <label>
              Temperatura ambiente
              <Numero valor={c.temperatura_ambiente_c} cambiar={(v) => condicion({ temperatura_ambiente_c: v })} habitual="30" unidad="°C" min={-10} max={70} />
            </label>
            <label>
              Caída de tensión máxima
              <Numero valor={c.caida_maxima_pct} cambiar={(v) => condicion({ caida_maxima_pct: v })} habitual="3" unidad="%" min={0.1} max={20} />
            </label>
            <label>
              Factor de potencia
              <Numero valor={c.factor_potencia} cambiar={(v) => condicion({ factor_potencia: v })} habitual="1" unidad="" min={0.1} max={1} />
            </label>
            <label>
              Material de la acometida
              <select value={c.material_acometida ?? ""} onChange={(e) => condicion({ material_acometida: e.target.value || null })}>
                <option value="">Aluminio (habitual)</option>
                <option value="cobre">Cobre</option>
                <option value="aluminio">Aluminio</option>
              </select>
            </label>
            <label>
              Aislamiento de la acometida
              <input list="aislamientos" maxLength={40} placeholder={c.material_acometida === "cobre" ? "Igual que los circuitos" : "XHHW-2 (habitual)"} value={c.aislamiento_acometida ?? ""} onChange={(e) => condicion({ aislamiento_acometida: texto(e.target.value) })} />
            </label>
            <label>
              Corriente de cortocircuito disponible
              <Numero valor={d.corriente_cortocircuito_a} cambiar={(v) => poner({ corriente_cortocircuito_a: v })} unidad="A" min={100} max={200000} />
              <span className="menor">La indica la compañía eléctrica. Mientras tanto se suponen 10 000 A.</span>
            </label>
          </div>
        </details>

        <fieldset>
          <legend>¿La vivienda tiene algo de esto?</legend>
          <p className="menor">El programa no lo diseña: quedará anotado en el borrador para que lo resuelva el ingeniero.</p>
          {r.alcance.map((x) => (
            <label key={x} className="opcion">
              <input type="checkbox" checked={d.fuera_de_alcance.includes(x)}
                onChange={(e) => poner({ fuera_de_alcance: r.alcance.filter((y) => (y === x ? e.target.checked : d.fuera_de_alcance.includes(y))) })} />
              {ALCANCE[x] ?? x}
            </label>
          ))}
        </fieldset>

        <div className="guardar">
          <Alerta>{error}</Alerta>
          <div className="acciones">
            <button className="principal" disabled={ocupado || (r.completados && !sucio)}>{r.completados && !sucio ? "Guardado" : ocupado ? "Guardando…" : "Guardar y calcular"}</button>
            <a className="boton" href={`#/proyecto/${p.id}`}>Volver</a>
            <span className="menor" role="status">{vacios ? `${contar(vacios, "dato vacío", "datos vacíos")}` : "Todo lleno"}</span>
          </div>
        </div>
      </form>
    </main>
  );
}
