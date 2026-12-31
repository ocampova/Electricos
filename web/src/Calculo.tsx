import { useEffect, useState } from "react";
import { ErrorApi, pedir, type Proyecto } from "./api";
import { Alerta, contar, mensaje } from "./comun";
import { ALCANCE, EQUIPOS } from "./Datos";
import { nombreUnidad, rotulo, unidadDe } from "./plano";

interface Resultado { valor: number | string | boolean | null; motivo: string | null }
type Resultados = Record<string, Resultado>;
interface Circuito { id: string; tablero_id: string; descripcion: string; uso: string; volts: number; fases: string[]; carga_w: { valor: number | null }; resultados: Resultados }
interface Cuadro {
  numero: number;
  aprobados: boolean;
  disenado: boolean;
  norma: string;
  area_m2: number;
  supuestos: Record<string, string | number>;
  avisos: { codigo: string; equipo: string | null }[];
  fuera_de_alcance: string[];
  tableros: { id: string; resultados: Resultados }[];
  circuitos: Circuito[];
  validaciones: { regla_id: string; objeto_id: string; motivo: string }[];
  reglas: { id: string; norma: string; edicion: string; articulo: string | null; descripcion: string; estado: string }[];
}

const SUPUESTOS: Record<string, (v: string | number) => string> = {
  material_conductor: (v) => `conductores de ${v}`,
  aislamiento: (v) => `aislamiento ${v}`,
  canalizacion: (v) => `tubo ${v}`,
  temperatura_ambiente_c: (v) => `${v} °C de ambiente`,
  caida_maxima_pct: (v) => `caída máxima de ${v} %`,
  factor_potencia: (v) => `factor de potencia ${v}`,
};
const VALIDACIONES: Record<string, string> = {
  "circuitos-minimos": "Circuitos mínimos del reglamento del CFIA",
  "falla-tierra": "Protección de falla a tierra (GFCI)",
  "falla-arco": "Protección de falla por arco (AFCI)",
};
const n = (v: unknown, digitos = 0) => (typeof v === "number" ? v.toLocaleString("es-CR", { maximumFractionDigits: digitos }) : null);
/** Calibre con su unidad: del 250 en adelante son kcmil. */
const cable = (v: Resultado["valor"]) => (v === null ? null : Number(v) >= 250 ? `${v} kcmil` : `${v} AWG`);

function Valor({ r, texto }: { r?: Resultado; texto: string | null }) {
  return texto === null ? <span className="suave" title={r?.motivo ?? undefined}>Falta</span> : <>{texto}</>;
}

export function Calculo({ p, fallo }: { p: Proyecto; fallo: (e: unknown) => void }) {
  const [c, setC] = useState<Cuadro | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    pedir<Cuadro>("GET", `/proyectos/${p.id}/calculo`).then(setC, (e) => (e instanceof ErrorApi && e.estado === 401 ? fallo(e) : setError(mensaje(e))));
  }, [p.id, fallo]);

  if (!c)
    return (
      <main className="pagina" aria-busy={!error}>
        {error ? <Alerta>{error}</Alerta> : <p role="status">Calculando…</p>}
        <a href={`#/proyecto/${p.id}`}>Volver al proyecto</a>
      </main>
    );
  if (!c.aprobados)
    return (
      <main className="pagina angosta">
        <h1>Cuadro de cargas</h1>
        <p className="suave">El cálculo usa el área y los cuartos, así que primero hay que aprobarlos.</p>
        <a className="boton principal" href={`#/proyecto/${p.id}/recintos`}>Revisar los cuartos</a>
      </main>
    );
  const t = c.tableros[0]?.resultados;
  const otros = c.tableros.slice(1);
  const edificio = c.tableros[0]?.id === "PM"; // panel de medidores
  const nombreDe = (id: string) => (edificio && unidadDe(id) ? `${id}, ${nombreUnidad(unidadDe(id)!).replace(/^./, (x) => x.toLowerCase())}` : rotulo(id));
  if (!t)
    return (
      <main className="pagina angosta">
        <h1>Cuadro de cargas</h1>
        <p className="suave">No hay ningún cuarto cerrado del que tomar el área.</p>
        <a className="boton principal" href={`#/proyecto/${p.id}/recintos`}>Revisar los cuartos</a>
      </main>
    );

  // Lo que falta, una sola vez, con los circuitos a los que afecta.
  const faltas = new Map<string, string[]>();
  const anotar = (motivo: string | null, quien: string) => motivo && faltas.set(motivo, [...new Set([...(faltas.get(motivo) ?? []), quien])]);
  for (const v of Object.values(t)) if (v && v.valor === null) anotar(v.motivo, edificio ? "Panel de medidores" : "Tablero principal");
  for (const x of otros) for (const v of Object.values(x.resultados)) if (v && v.valor === null) anotar(v.motivo, `Tablero ${rotulo(x.id)}`);
  for (const x of c.circuitos)
    for (const k of ["interruptor_a", "calibre_fase", "calibre_neutro", "tubo", "caida_pct"]) if (x.resultados[k].valor === null && x.uso !== "bano" && x.uso !== "prevista") anotar(x.resultados[k].motivo, x.descripcion);
  const supuestos = Object.entries(c.supuestos).map(([k, v]) => SUPUESTOS[k]?.(v) ?? k);

  const afuera = c.avisos.flatMap((a) => (a.equipo ? [(EQUIPOS[a.equipo] ?? a.equipo).toLowerCase()] : []));

  return (
    <main className="pagina calculo">
      <h1>{c.disenado ? "Cuadro de cargas" : "Cuadro de cargas preliminar"}</h1>
      <p className="suave">
        {c.disenado ? "Es el mismo que sale en el plano: usa las longitudes medidas en la instalación." : "Sale del área, los equipos y los circuitos que exige el reglamento."} Es un borrador que un ingeniero debe revisar: las reglas de cálculo todavía no están aprobadas.
      </p>

      <dl className="totales">
        <div><dt>Interruptor principal</dt><dd><Valor r={t.interruptor_a} texto={t.interruptor_a.valor === null ? null : `${t.interruptor_a.valor} A`} /></dd></div>
        <div><dt>Conductor de acometida</dt><dd><Valor r={t.calibre_fase} texto={cable(t.calibre_fase.valor)} /></dd></div>
        {t.tubo && <div><dt>Tubo de acometida</dt><dd><Valor r={t.tubo} texto={t.tubo.valor === null ? null : `${t.tubo.valor}`} /></dd></div>}
        <div><dt>Demanda</dt><dd><Valor r={t.demanda_w} texto={typeof t.demanda_w.valor === "number" ? `${n(t.demanda_w.valor / 1000, 1)} kW` : null} /></dd></div>
        <div><dt>Corriente</dt><dd><Valor r={t.corriente_a} texto={t.corriente_a.valor === null ? null : `${n(t.corriente_a.valor, 1)} A`} /></dd></div>
        <div><dt>Tierra al electrodo</dt><dd><Valor r={t.calibre_tierra} texto={cable(t.calibre_tierra.valor)} /></dd></div>
        <div><dt>Área</dt><dd>{n(c.area_m2, 1)} m²</dd></div>
      </dl>

      {afuera.length > 0 && (
        <div className="supuestos"><Alerta>La demanda queda corta: no incluye {afuera.join(", ")}, porque falta su tensión.</Alerta></div>
      )}
      {supuestos.length > 0 && (
        <p className="supuestos">
          Como faltan datos, se supuso: {supuestos.join(", ")}. <a href={`#/proyecto/${p.id}/datos`}>Cambiar los datos</a>
        </p>
      )}

      {otros.length > 0 && (
        <section>
          <h2>{edificio ? "Medidores y tableros" : "Otros tableros"}</h2>
          <p className="suave">{edificio ? "Cada uno tiene su medidor y su protección en el panel de medidores. La demanda de arriba es menor que la suma, porque no todos se usan a la vez." : "Los alimenta el principal, y su carga ya está en la demanda de arriba."}</p>
          <div className="tabla" tabIndex={0} role="region" aria-label="Otros tableros">
            <table>
              <thead><tr><th scope="col">Tablero</th><th scope="col" className="num">Demanda</th><th scope="col" className="num">Protección</th><th scope="col">Fase, neutro y tierra (AWG)</th><th scope="col" className="num">Caída</th></tr></thead>
              <tbody>
                {otros.map(({ id, resultados: x }) => (
                  <tr key={id}>
                    <th scope="row">{nombreDe(id)}</th>
                    <td className="num"><Valor r={x.demanda_w} texto={x.demanda_w.valor === null ? null : `${n(x.demanda_w.valor)} W`} /></td>
                    <td className="num"><Valor r={x.interruptor_a} texto={x.interruptor_a.valor === null ? null : `${x.interruptor_a.valor} A`} /></td>
                    <td><Valor r={x.calibre_fase} texto={x.calibre_fase.valor === null ? null : [x.calibre_fase, x.calibre_neutro, x.calibre_tierra].map((v) => v.valor ?? "falta").join(" · ")} /></td>
                    <td className="num"><Valor r={x.caida_pct} texto={x.caida_pct.valor === null ? null : `${n(x.caida_pct.valor, 2)} %`} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {c.tableros.filter((tab) => tab.id !== "PM").map((tab, i) => {
      const titulo = `Circuitos${otros.length > 0 ? ` del tablero ${nombreDe(tab.id)}` : ""}`;
      const tabla = (
        <div className="tabla" tabIndex={0} role="region" aria-label={`Circuitos del tablero ${rotulo(tab.id)}`}>
          <table>
            <thead>
              <tr>
                <th scope="col">Circuito</th><th scope="col" className="num">Carga</th><th scope="col">Tensión</th><th scope="col">Fase</th>
                <th scope="col" className="num">Protección</th><th scope="col">Fase, neutro y tierra (AWG)</th><th scope="col">Tubo</th><th scope="col" className="num">Caída</th>
              </tr>
            </thead>
            <tbody>
              {c.circuitos.filter((x) => x.tablero_id === tab.id).map((x) => {
                const r = x.resultados;
                const cables = r.calibre_fase.valor === null ? null
                  : [r.calibre_fase, r.calibre_neutro, r.calibre_tierra].map((v) => (v.valor === "no lleva" ? "sin neutro" : v.valor ?? "falta")).join(" · ");
                return (
                  <tr key={x.id}>
                    <th scope="row">{x.descripcion}</th>
                    <td className="num">{x.uso === "prevista" ? <span className="suave">Prevista</span> : x.uso === "bano" && x.carga_w.valor === null ? <span className="suave">Sin cálculo</span> : <Valor r={r.corriente_a} texto={x.carga_w.valor === null ? null : `${n(x.carga_w.valor)} W`} />}</td>
                    <td>{x.volts} V</td>
                    <td>{x.fases.join(" y ")}</td>
                    <td className="num"><Valor r={r.interruptor_a} texto={r.interruptor_a.valor === null ? null : `${r.interruptor_a.valor} A`} /></td>
                    <td><Valor r={r.calibre_fase} texto={cables} /></td>
                    <td><Valor r={r.tubo} texto={r.tubo.valor as string | null} /></td>
                    <td className="num"><Valor r={r.caida_pct} texto={r.caida_pct.valor === null ? null : `${n(r.caida_pct.valor, 2)} %`} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      );
      // Los de un edificio suelen ser iguales: se abre el primero.
      return edificio ? <details key={tab.id} open={!i}><summary>{titulo}</summary>{tabla}</details> : <section key={tab.id}><h2>{titulo}</h2>{tabla}</section>;
      })}

      {(faltas.size > 0 || c.fuera_de_alcance.length > 0) && <section>
        <h2>Qué falta</h2>
        <ul className="faltas">
          {[...faltas].map(([motivo, quienes]) => (
            <li key={motivo}>
              <strong>{motivo}</strong>
              <span>{quienes.length > 3 ? contar(quienes.length, "elemento", "elementos") : quienes.join(", ")}</span>
            </li>
          ))}
          {c.fuera_de_alcance.length > 0 && (
            <li><strong>Lo resuelve el ingeniero, no este programa</strong><span>{c.fuera_de_alcance.map((x) => ALCANCE[x] ?? x).join(", ")}</span></li>
          )}
        </ul>
      </section>}

      <section>
        <h2>Comprobaciones</h2>
        <ul className="faltas">
          {c.validaciones.filter((v, i, l) => VALIDACIONES[v.regla_id] && l.findIndex((x) => x.regla_id === v.regla_id && x.motivo === v.motivo) === i).map((v) => (
            <li key={v.regla_id + v.motivo}><strong>{VALIDACIONES[v.regla_id]}</strong><span>{v.motivo}.</span></li>
          ))}
          {c.tableros.some((x) => x.resultados.supresor_sobretensiones?.valor === true) && (
            <li><strong>Supresor de sobretensiones</strong><span>{edificio ? "Va en el tablero de cada apartamento." : "El servicio debe llevarlo."}</span></li>
          )}
        </ul>
      </section>

      <details>
        <summary>{contar(c.reglas.length, "regla usada", "reglas usadas")}, según el Código Eléctrico de Costa Rica ({c.norma})</summary>
        <ul className="faltas">
          {c.reglas.map((r) => (
            <li key={r.id}><strong>{r.id === "circuitos-minimos" ? `Reglamento del CFIA, art. ${r.articulo}` : r.articulo}</strong><span>{r.descripcion}</span></li>
          ))}
        </ul>
      </details>

      <div className="acciones">
        <a className="boton principal" href={`#/proyecto/${p.id}/diseno`}>{c.disenado ? "Ver la instalación" : "Proponer la instalación"}</a>
        <a className="boton" href={`#/proyecto/${p.id}/datos`}>Cambiar los datos</a>
        <a className="boton" href={`#/proyecto/${p.id}`}>Volver al proyecto</a>
      </div>
    </main>
  );
}
