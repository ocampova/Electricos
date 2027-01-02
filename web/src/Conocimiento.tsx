import { CircleCheck, CircleX, LoaderCircle, type LucideIcon, RotateCw, TriangleAlert } from "lucide-react";
import { type KeyboardEvent, useCallback, useEffect, useState } from "react";
import { type Aprendizaje, type Conocido, type Conocimiento, type Costumbre, pedir, subirArchivo } from "./api";
import { Alerta, contar, enCurso, fecha, mensaje, Miniatura } from "./comun";
import { nombreTipo } from "./plano";
import { Subida } from "./Subida";

type Pestana = "decidir" | "planos" | "aprendido";
const PESTANAS: [Pestana, string][] = [["decidir", "Por decidir"], ["planos", "Planos"], ["aprendido", "Lo aprendido"]];
const MINIMO = 3; // casas para que algo cuente como costumbre
const metros = (v: number) => `${v.toLocaleString("es-CR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m`;
const minuscula = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

/** La costumbre en una frase. */
function frase(c: Costumbre, tipos: Record<string, string>): string {
  const tipo = c.tipo ? tipos[c.tipo] ?? c.tipo : "";
  const cuarto = c.cuarto ? nombreTipo(c.cuarto).toLowerCase() : "";
  if (c.que === "altura") return `${tipo}: a ${metros(c.valor!)} del piso`;
  if (c.que === "luces") return `Luces en ${cuarto}: una cada ${metros(c.valor!)}`;
  if (c.que === "quitar") return `En ${cuarto}, no poner ${minuscula(tipo)}`;
  if (c.que === "agregar") return `En cada ${cuarto}, agregar ${c.valor! > 1 ? `${c.valor} de ` : ""}${minuscula(tipo)}`;
  if (c.que === "circuitos") return `Unas ${c.valor} luces por circuito`;
  if (c.que === "tableros") return "Un solo tablero para toda la casa";
  if (c.que === "tablero") return `Tablero en ${cuarto}`;
  return c.valor ? `Se volvió a la versión ${c.valor}` : "Se volvió a la propuesta original";
}

const MOTIVOS: Record<NonNullable<Conocido["motivo"]>, string> = {
  "sin-dxf": "No se pudo abrir este DWG. Guárdelo como DXF en AutoCAD y súbalo de nuevo.",
  ilegible: "El archivo está dañado o no es un plano de AutoCAD.",
  "sin-escala": "No se pudo saber la escala del plano.",
  "sin-cuartos": "No se encontraron los cuartos de la casa. Si el plano la trae de otro archivo (referencia externa), hay que unirla.",
  "sin-simbolos": "No se reconocieron símbolos eléctricos sobre los cuartos.",
};

/** Qué se sacó de un plano, en una línea. */
function leido(c: Conocido): [LucideIcon, string, string] {
  if (enCurso(c.estado)) return [LoaderCircle, "girando", "Leyendo el plano"];
  if (c.estado === "fallido") return [CircleX, "bloquea", c.tipo === "entregado" ? "No se pudo leer el plano final" : "No se pudo leer"];
  if (c.motivo) return [TriangleAlert, "atencion", "Todavía no sirve para aprender"];
  if (!c.usar) return [CircleX, "neutro", "No se usa"];
  if (c.parcial) return [TriangleAlert, "atencion", "Se aprende una parte"];
  return [CircleCheck, "bien", "Se usa para aprender"];
}

function Plano({ c, usar, repetir }: { c: Conocido; usar: (usar: boolean) => void; repetir: () => void }) {
  const [Icono, clase, texto] = leido(c);
  const listo = !enCurso(c.estado);
  return (
    <li>
      <Miniatura ruta={c.miniatura} />
      <div className="cuerpo">
        <a className="abrir" href={c.tipo === "entregado" ? `#/proyecto/${c.proyecto_id}` : `#/proyecto/${c.proyecto_id}/archivo/${c.id}`}>
          <strong>{c.nombre}</strong>
        </a>
        <span className="menor">{c.tipo === "entregado" ? "Casa entregada" : "Plano subido"} el {fecha(c.cuando)}</span>
        {(c.cuartos > 0 || c.dispositivos > 0) && <span>{contar(c.cuartos, "cuarto reconocido", "cuartos reconocidos")}, {contar(c.dispositivos, "dispositivo", "dispositivos")}{c.circuitos_luz ? `, ${contar(c.circuitos_luz, "circuito de luces", "circuitos de luces")}` : ""}</span>}
        {listo && c.motivo && <span className="menor">{MOTIVOS[c.motivo]}</span>}
        {listo && c.parcial && <span className="menor">Se aprende a qué altura va cada cosa. {MOTIVOS[c.parcial]}</span>}
        {c.error && c.estado === "fallido" && <span className="bloquea">{c.error}</span>}
        {listo && c.con_final && <span className="menor">{c.retoques ? "Incluye los retoques del plano final." : "El plano final no se pudo comparar. Se aprende de lo aprobado aquí."}</span>}
        {listo && !!c.desconocidos && <span className="menor">{contar(c.desconocidos, "símbolo sin reconocer", "símbolos sin reconocer")}</span>}
      </div>
      <span className={`estado ${clase}`}>
        <Icono aria-hidden />
        {texto}
      </span>
      <div className="acciones">
        {c.tipo === "subido" && c.estado === "fallido" ? (
          <button onClick={repetir}><RotateCw aria-hidden />Reintentar</button>
        ) : (
          listo && !c.motivo && <button onClick={() => usar(!c.usar)} aria-label={`${c.usar ? "No usar" : "Usar"} ${c.nombre}`}>{c.usar ? "No usar" : "Usar"}</button>
        )}
      </div>
    </li>
  );
}

function Simbolo({ s, tipos, decir }: { s: Conocimiento["desconocidos"][number] & { tipo?: string | null }; tipos: Record<string, string>; decir: (tipo: string) => void }) {
  const nombre = s.clave.startsWith("dibujo ") ? "Sin nombre" : s.clave;
  return (
    <li>
      <svg viewBox="-8 -8 116 116" aria-hidden>
        <path d={s.trazo} />
      </svg>
      <div>
        <strong>{nombre}</strong>
        <span className="menor">
          {s.letras && `Dice “${s.letras}”. `}{contar(s.veces, "vez", "veces")} en {contar(s.planos, "plano", "planos")}
        </span>
        <select aria-label={`Qué es ${nombre}`} value={s.tipo ?? ""} onChange={(e) => decir(e.target.value)}>
          <option value="" disabled>¿Qué es?</option>
          {Object.entries(tipos).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          <option value="ninguno">Otra cosa: no tomarlo en cuenta</option>
        </select>
      </div>
    </li>
  );
}

const promedio = (v: number) => v.toLocaleString("es-CR", { maximumFractionDigits: 1 });

export function BaseConocimiento({ id, admin, fallo }: { id: string; admin: boolean; fallo: (e: unknown) => void }) {
  const [b, setB] = useState<Conocimiento | null>(null);
  const [a, setA] = useState<Aprendizaje | null>(null);
  const [elegida, setElegida] = useState<Pestana | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const cargar = useCallback(() => pedir<Conocimiento>("GET", `/equipos/${id}/conocimiento`).then(setB).catch(fallo), [id, fallo]);
  const aprender = useCallback(() => pedir<Aprendizaje>("GET", `/equipos/${id}/aprendizaje`).then(setA).catch(fallo), [id, fallo]);
  useEffect(() => {
    cargar();
  }, [cargar]);
  const leyendo = b?.planos.some((c) => enCurso(c.estado)) ?? false;
  useEffect(() => {
    if (!leyendo) return;
    const t = setInterval(cargar, 2000);
    return () => clearInterval(t);
  }, [leyendo, cargar]);
  // Comparar las casas toma unos segundos: se hace al terminar de leer y cada vez que cambia de qué se aprende.
  const marca = b && !leyendo ? JSON.stringify([b.planos.map((c) => [c.id, c.usar, c.estado, c.dispositivos]), b.dichos]) : null;
  useEffect(() => {
    if (marca) aprender();
  }, [marca, aprender]);
  if (!b)
    return (
      <main className="pagina" aria-busy>
        <h1>Base de conocimiento</h1>
        <p role="status" className="suave">Cargando…</p>
      </main>
    );
  const hacer = async (paso: () => Promise<unknown>, despues: () => Promise<unknown> = cargar) => {
    setElegida(pestana); // al resolver lo último no se salta a otra pestaña
    setOcupado(true);
    setError(null);
    try {
      await paso();
    } catch (e) {
      setError(mensaje(e));
    }
    await despues();
    setOcupado(false);
  };
  const enviar = (ruta: string, cuerpo: object) => hacer(() => pedir("POST", `/equipos/${id}/aprendizaje${ruta}`, cuerpo), aprender);
  const decir = (clave: string, tipo: string | null) => hacer(() => pedir("PUT", `/equipos/${id}/conocimiento/simbolos`, { clave, tipo }));
  const ultimas = a?.acierto.slice(-3) ?? [];
  const bien = Math.round(ultimas.reduce((s, x) => s + x, 0) / ultimas.length);
  const pendientes = b.desconocidos.length + (a?.sugerencias.length ?? 0);
  const pestana = elegida ?? (pendientes ? "decidir" : "planos");
  const aprendido = b.cuentas.length + b.dichos.length + b.vistos.length + (a?.costumbres.length ?? 0) + (a?.versiones.length ?? 0) > 0;
  const flechas = (e: KeyboardEvent<HTMLDivElement>) => {
    const paso = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!paso) return;
    const i = (PESTANAS.findIndex(([k]) => k === pestana) + paso + PESTANAS.length) % PESTANAS.length;
    setElegida(PESTANAS[i][0]);
    (e.currentTarget.children[i] as HTMLElement).focus();
  };
  const subida = (
    <Subida
      titulo={b.planos.length ? "Agregar planos ya hechos" : "Suba sus planos ya hechos"}
      ayuda="Arrastre aquí todos los planos eléctricos que tenga, en DWG o DXF, uno por casa."
      principal={!b.planos.length}
      subir={(archivo, avance) => subirArchivo(`/equipos/${id}/conocimiento/archivos`, archivo, avance)}
      listo={cargar}
      fallo={fallo}
    />
  );
  return (
    <main className="pagina">
      <h1>Base de conocimiento</h1>
      <p className="suave">
        El programa aprende de los planos eléctricos que suban aquí y de los proyectos entregados. Una costumbre nunca pasa por encima de la norma.
      </p>
      <Alerta>{error}</Alerta>
      {!b.planos.length && !aprendido ? subida : (
        <>
          <div className="pestanas" role="tablist" aria-label="Base de conocimiento" onKeyDown={flechas}>
            {PESTANAS.map(([k, nombre]) => (
              <button key={k} role="tab" id={`tab-${k}`} aria-selected={pestana === k} aria-controls="panel" tabIndex={pestana === k ? 0 : -1} onClick={() => setElegida(k)}>
                {nombre}{k === "decidir" && pendientes > 0 && ` (${pendientes})`}
              </button>
            ))}
          </div>
          <div id="panel" role="tabpanel" aria-labelledby={`tab-${pestana}`} className="hoja">
            {pestana === "decidir" ? (
              <>
                {b.desconocidos.length > 0 && (
                  <section>
                    <h2>Símbolos que no reconozco</h2>
                    <p className="suave">Diga qué es cada uno. Se aplica de una vez a todos sus planos, también a los que suban después.</p>
                    <ul className="simbolos">
                      {b.desconocidos.map((s) => <Simbolo key={s.clave} s={s} tipos={b.tipos} decir={(t) => decir(s.clave, t)} />)}
                    </ul>
                  </section>
                )}
                {!pendientes && b.casas < MINIMO && <p className="suave">Nada por decidir todavía. Con {MINIMO} casas el programa empieza a proponer sus costumbres.</p>}
                {!a && b.casas >= MINIMO && <p role="status" className="suave">Comparando las casas…</p>}
                {a && b.casas >= MINIMO && (
                  <section>
                    <h2>Sugerencias</h2>
                    <p className="suave">
                      {a.sugerencias.length ? `Costumbres que se repiten y que el programa todavía no sigue. Cada una se probó en las casas de la base.` : "Ninguna por ahora: el programa ya propone como ustedes, o no hay diferencias que se repitan."}
                      {ultimas.length > 0 && ` En ${ultimas.length === 1 ? "la última casa entregada" : `las últimas ${ultimas.length} casas entregadas`}, ${bien} % de lo que propuso quedó sin cambios.`}
                    </p>
                    {a.sugerencias.length > 0 && <ul className="personas">
                      {a.sugerencias.map((s) => (
                        <li key={s.huella}>
                          <div>
                            <strong>{frase(s, a.tipos)}</strong>
                            <span className="menor">
                              Lo hacen así en {s.veces} de {contar(s.de, "casa", "casas")}. Habría {Math.round((1 - s.despues / s.antes) * 100) || "menos de 1"} % menos que corregir.
                            </span>
                          </div>
                          {admin && (
                            <span className="acciones">
                              <button className="principal" disabled={ocupado} onClick={() => enviar("", { accion: "adoptar", huella: s.huella })}>Adoptar</button>
                              <button disabled={ocupado} onClick={() => enviar("", { accion: "descartar", huella: s.huella })}>Descartar</button>
                            </span>
                          )}
                        </li>
                      ))}
                    </ul>}
                    {!admin && a.sugerencias.length > 0 && <p className="menor">Solo quien administra el equipo puede adoptarlas.</p>}
                  </section>
                )}
              </>
            ) : pestana === "planos" ? (
              <>
                {subida}
                {b.planos.length > 0 && b.casas < MINIMO && !leyendo && (
                  <p className="aviso novedad conocido">
                    <span>Hacen falta {MINIMO} casas para reconocer una costumbre. {b.casas ? `${b.casas === 1 ? "Va" : "Van"} ${b.casas}.` : "Todavía no hay ninguna."}</span>
                  </p>
                )}
                {b.planos.length > 0 && (
                  <section>
                    <h2>Planos y casas</h2>
                    <ul className="planos">
                      {b.planos.map((c) => (
                        <Plano key={c.id} c={c}
                          usar={(usar) => hacer(() => pedir("PATCH", `/equipos/${id}/conocimiento/${c.tipo === "entregado" ? "entregas" : "archivos"}/${c.id}`, { usar }))}
                          repetir={() => hacer(() => pedir("POST", `/archivos/${c.id}/diagnostico`))}
                        />
                      ))}
                    </ul>
                  </section>
                )}
              </>
            ) : (
              <>
                {a && a.costumbres.length > 0 && (
                  <section>
                    <h2>Así propone ahora</h2>
                    <ul className="personas">
                      {a.costumbres.map((c) => <li key={JSON.stringify(c)}>{frase(c, a.tipos)}</li>)}
                    </ul>
                    <p className="menor">Vale para las propuestas nuevas de este equipo. Las reglas y los cálculos no cambian.</p>
                  </section>
                )}
                {b.cuentas.length > 0 && (
                  <section>
                    <h2>Cuánto pone cada uno</h2>
                    <p className="suave">Promedio por cuarto en {contar(b.casas, "casa", "casas")}, sin contar las costumbres que ya adoptaron.</p>
                    <div className="tabla">
                      <table>
                        <thead>
                          <tr><th rowSpan={2}>Cuarto</th><th colSpan={2}>Tomacorrientes</th><th colSpan={2}>Luces</th></tr>
                          <tr><th>Programa</th><th>Ustedes</th><th>Programa</th><th>Ustedes</th></tr>
                        </thead>
                        <tbody>
                          {b.cuentas.map((f) => (
                            <tr key={f.cuarto}>
                              <th scope="row">{nombreTipo(f.cuarto)} <span className="menor">({f.cuartos})</span></th>
                              {[f.toma, f.luz].map((x, i) => x ? [<td key={`${i}p`}>{promedio(x[0])}</td>, <td key={`${i}u`}>{promedio(x[1])}</td>] : <td key={i} colSpan={2} className="menor">No aparecen</td>)}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}
                {b.vistos.length > 0 && (
                  <details>
                    <summary>Símbolos reconocidos por su dibujo ({b.vistos.length})</summary>
                    <p className="suave">No hay que hacer nada. Si alguno está mal, corríjalo aquí.</p>
                    <ul className="simbolos">
                      {b.vistos.map((s) => <Simbolo key={s.clave} s={s} tipos={b.tipos} decir={(t) => decir(s.clave, t)} />)}
                    </ul>
                  </details>
                )}
                {b.dichos.length > 0 && (
                  <section>
                    <h2>Símbolos que ustedes explicaron</h2>
                    <ul className="personas">
                      {b.dichos.map((s) => (
                        <li key={s.clave}>
                          <div>
                            <strong>{s.clave.startsWith("dibujo ") ? "Sin nombre" : s.clave}</strong>
                            <span className="menor">{b.tipos[s.tipo] ?? "No se toma en cuenta"}</span>
                          </div>
                          <button disabled={ocupado} onClick={() => decir(s.clave, null)}>Olvidar</button>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                {a && a.versiones.length > 0 && (
                  <section>
                    <h2>Cambios</h2>
                    <ul className="personas">
                      {a.versiones.map((v, i) => {
                        const antes = a.versiones[i + 1]?.numero ?? 0;
                        return (
                          <li key={v.numero}>
                            <div>
                              <strong>{frase(v.motivo, a.tipos)}</strong>
                              <span className="menor">Versión {v.numero}, {v.nombre}, {fecha(v.creado)}</span>
                            </div>
                            {admin && i === 0 && (
                              <button disabled={ocupado} onClick={() => enviar("/volver", { numero: antes })}>Deshacer</button>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                )}
                  {!aprendido && <p className="suave">Todavía nada. Con {MINIMO} casas empieza a notar sus costumbres.</p>}
              </>
            )}
          </div>
        </>
      )}
    </main>
  );
}
