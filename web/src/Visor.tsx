import { Crosshair, Download, Eye, EyeOff, RotateCw } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useEffect, useMemo, useState } from "react";
import { type Archivo, type Diagnostico, type Dibujo, ErrorApi, pedir, type Proyecto, type Zona } from "./api";
import { contar, IconoGravedad, mensaje } from "./comun";
import { Lienzo } from "./Lienzo";

const METROS: Record<string, number> = { mm: 0.001, cm: 0.01, m: 1, in: 0.0254, ft: 0.3048 };
const MARCA_DE: Record<string, string> = { varias_plantas: "plantas" };
const PESTANAS = { hallazgos: "Avisos", capas: "Capas", datos: "Datos" };
type Pestana = keyof typeof PESTANAS;
const SIN_MARCAS: Zona[] = [];

const VEREDICTO = {
  alta: "El plano está bien. No hay nada que corregir.",
  media: "Se puede trabajar con este plano, con puntos por revisar.",
  baja: "Hay que corregir el archivo antes de seguir.",
};

function Capas(props: {
  d: Diagnostico;
  dibujo: Dibujo | null;
  ocultas: Set<string>;
  setOcultas: (s: Set<string>) => void;
  resaltar: (n: string | null) => void;
}) {
  const { d, dibujo, ocultas, setOcultas, resaltar } = props;
  const colores = new Map(dibujo?.capas.map((c) => [c.nombre, c.trazos[0]?.color]));
  const capas = d.capas.filter((c) => c.entidades > 0);
  const alternar = (n: string) => {
    const s = new Set(ocultas);
    if (!s.delete(n)) s.add(n);
    setOcultas(s);
    resaltar(null); // para que se note el cambio aunque el cursor siga encima
  };
  return (
    <>
      <div className="acciones">
        <button onClick={() => setOcultas(new Set())}>Mostrar todas</button>
        <button onClick={() => setOcultas(new Set(dibujo?.capas.map((c) => c.nombre)))}>Ocultar todas</button>
      </div>
      <ul className="capas" onPointerLeave={() => resaltar(null)}>
        {capas.map((c) => {
          const visible = colores.has(c.nombre) && !ocultas.has(c.nombre);
          return (
            <li key={c.nombre}>
              <button
                role="switch"
                aria-checked={visible}
                disabled={!colores.has(c.nombre)}
                title={colores.has(c.nombre) ? Object.entries(c.tipos).map(([t, n]) => `${t} ${n}`).join(", ") : "Sin trazos propios en el plano"}
                onClick={() => alternar(c.nombre)}
                onPointerEnter={(e) => e.pointerType === "mouse" && resaltar(visible ? c.nombre : null)}
              >
                {visible ? <Eye aria-hidden /> : <EyeOff aria-hidden />}
                <i style={{ background: colores.get(c.nombre) }} />
                <span>{c.nombre}</span>
                <span className="menor">{c.entidades}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </>
  );
}

function Datos({ d }: { d: Diagnostico }) {
  const u = d.unidades?.estimada ?? d.unidades?.declarada;
  const medida = (ancho: number, alto: number) => {
    const f = u ? METROS[u] : 1;
    const n = (v: number) => (v * f).toLocaleString("es-CR", { maximumFractionDigits: 2 });
    return `${n(ancho)} × ${n(alto)} ${u ? "m" : "unidades"}`;
  };
  const filas: [string, ReactNode][] = [];
  if (d.unidades) {
    filas.push(
      ["Unidad declarada", d.unidades.declarada ?? "Ninguna"],
      ["Unidad según las puertas", d.unidades.estimada ? `${d.unidades.estimada}, por ${contar(d.unidades.puertas_usadas, "puerta", "puertas")}` : "No se pudo estimar"],
      ["Tamaño", d.ancho != null && d.alto != null ? medida(d.ancho, d.alto) : "Sin datos"],
      ["Entidades", d.entidades.toLocaleString("es-CR")],
      ["Textos", d.textos ? d.textos.text + d.textos.mtext : 0],
      ["Láminas", d.laminas.length],
      ["Versión de AutoCAD", d.version_dxf],
    );
  }
  const bloques = d.bloques.filter((b) => b.inserciones > 0);
  return (
    <>
      <dl>
        {filas.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {d.plantas.length > 1 && (
        <section>
          <h2>Dibujos separados</h2>
          <ul className="lista">
            {d.plantas.map((p, i) => (
              <li key={i}>
                <span>{medida(p.ancho, p.alto)}</span>
                <span className="menor">{p.entidades} entidades</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {d.xrefs.length > 0 && (
        <section>
          <h2>Referencias externas</h2>
          <ul className="lista">
            {d.xrefs.map((x) => (
              <li key={x.nombre}>{x.archivo || x.nombre}</li>
            ))}
          </ul>
        </section>
      )}
      {bloques.length > 0 && (
        <section>
          <h2>Bloques usados</h2>
          <ul className="lista">
            {bloques.map((b) => (
              <li key={b.nombre}>
                <span>{b.nombre}</span>
                <span className="menor">{b.inserciones}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h2>Huella del original</h2>
        <code>{d.sha256}</code>
      </section>
    </>
  );
}

export function Visor({ a, p, cargar, fallo }: { a: Archivo; p: Proyecto; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
  const [d, setD] = useState<Diagnostico | null>(null);
  const [dibujo, setDibujo] = useState<Dibujo | null | string>(null); // texto: por qué no hay plano
  const [pestana, setPestana] = useState<Pestana>("hallazgos");
  const [ocultas, setOcultas] = useState(new Set<string>());
  const [resaltada, setResaltada] = useState<string | null>(null);
  const [senalado, setSenalado] = useState<string | null>(null);
  const analizando = a.estado === "pendiente" || a.estado === "en_curso";

  useEffect(() => {
    let vigente = true;
    if (analizando) return;
    pedir<Diagnostico>("GET", `/archivos/${a.id}/diagnostico`).then((r) => vigente && setD(r), fallo);
    pedir<Dibujo>("GET", `/archivos/${a.id}/dibujo`).then(
      (r) => {
        if (!vigente) return;
        setOcultas(new Set(r.capas.filter((c) => !c.visible).map((c) => c.nombre)));
        setDibujo(r);
      },
      (e) => (e instanceof ErrorApi && e.estado === 401 ? fallo(e) : vigente && setDibujo(mensaje(e))),
    );
    return () => {
      vigente = false;
    };
  }, [a.id, analizando, fallo]);

  const plano = typeof dibujo === "object" ? dibujo : null;
  const marcas = (senalado && plano?.marcas[senalado]) || SIN_MARCAS;
  const u = d?.unidades?.estimada ?? d?.unidades?.declarada;
  const medida = useMemo(
    () => ({ valor: (u ? METROS[u] : 1) / (plano?.por_unidad ?? 1), unidad: u ? "m" : "unidades" }),
    [plano, u],
  );
  const flechas = (e: KeyboardEvent<HTMLDivElement>) => {
    const paso = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!paso) return;
    const claves = Object.keys(PESTANAS) as Pestana[];
    const i = (claves.indexOf(pestana) + paso + claves.length) % claves.length;
    setPestana(claves[i]);
    (e.currentTarget.children[i] as HTMLElement).focus();
  };
  const hallazgo = (h: Diagnostico["hallazgos"][number]) => {
                  const marca = MARCA_DE[h.codigo] ?? h.codigo;
                  const zonas = plano?.marcas[marca]?.length ?? 0;
                  return (
                    <li key={h.codigo}>
                      <IconoGravedad g={h.gravedad} />
                      <div>
                        <strong>{h.mensaje}</strong>
                        <p>{h.accion}</p>
                        {zonas > 0 && (
                          <button aria-pressed={senalado === marca} onClick={() => setSenalado(senalado === marca ? null : marca)}>
                            <Crosshair aria-hidden />
                            {senalado === marca ? "Quitar del plano" : marca === "unidades" ? `Ver las puertas (${zonas})` : `Ver en el plano (${zonas})`}
                          </button>
                        )}
                      </div>
                    </li>
                  );
                };
  const importan = d?.hallazgos.filter((h) => h.gravedad !== "informa") ?? [];
  const informan = d?.hallazgos.filter((h) => h.gravedad === "informa") ?? [];
  const repetir = () =>
    pedir("POST", `/archivos/${a.id}/diagnostico`).then(() => {
      setDibujo(null);
      return cargar();
    }, fallo);

  return (
    <main className="visor">
      <h1 className="solo-lector">{a.nombre_original}</h1>
      <div className="plano">
        {plano && d ? (
          <Lienzo dibujo={plano} ocultas={ocultas} resaltada={resaltada} marcas={marcas} medida={medida} />
        ) : (
          <div className="sin-plano" role="status">
            {typeof dibujo === "string" && d ? (
              d.estado === "leido" ? (
                <>
                  <p>{d.entidades ? "Este archivo se analizó sin vista previa." : "El plano no tiene nada dibujado."}</p>
                  {d.entidades > 0 && (
                    <button onClick={repetir}>
                      <RotateCw aria-hidden />
                      Analizar de nuevo
                    </button>
                  )}
                </>
              ) : (
                <p>{d.hallazgos[0]?.accion}</p>
              )
            ) : (
              <p>{analizando ? "Analizando el plano…" : "Cargando el plano…"}</p>
            )}
          </div>
        )}
        {plano && !plano.completo && <p className="guia">El plano es muy grande: se muestra una parte. El reporte sí es completo.</p>}
      </div>
      <aside aria-label="Reporte">
        <div className="ficha">
          <strong>{a.nombre_original}</strong>
          <a className="boton icono" href={`/api/archivos/${a.id}/original`} download aria-label="Descargar el original" title="Descargar el original">
            <Download aria-hidden />
          </a>
        </div>
        {p.archivos.length > 1 && (
          <label className="cambiar">
            Ver otro plano
            <select value={a.id} onChange={(e) => (location.hash = `#/proyecto/${p.id}/archivo/${e.target.value}`)}>
              {p.archivos
                .filter((x) => x.calidad)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.nombre_original}
                  </option>
                ))}
            </select>
          </label>
        )}
        <div className="pestanas" role="tablist" onKeyDown={flechas}>
          {(Object.keys(PESTANAS) as Pestana[]).map((k) => (
            <button key={k} role="tab" id={`tab-${k}`} aria-selected={pestana === k} aria-controls="panel" tabIndex={pestana === k ? 0 : -1} onClick={() => setPestana(k)}>
              {PESTANAS[k]}
              {k === "hallazgos" && importan.length > 0 && ` (${importan.length})`}
            </button>
          ))}
        </div>
        <div id="panel" role="tabpanel" aria-labelledby={`tab-${pestana}`}>
          {!d ? (
            <p>Cargando…</p>
          ) : pestana === "capas" ? (
            <Capas d={d} dibujo={plano} ocultas={ocultas} setOcultas={setOcultas} resaltar={setResaltada} />
          ) : pestana === "datos" ? (
            <Datos d={d} />
          ) : (
            <>
              <p className="veredicto">
                {d.estado === "necesita_dxf" ? "No se pudo abrir este DWG. Guárdelo como DXF en AutoCAD y súbalo de nuevo." : VEREDICTO[d.calidad]}
              </p>
              {importan.length > 0 && <ul className="hallazgos">{importan.map(hallazgo)}</ul>}
              {informan.length > 0 && (
                <details className="grupo">
                  <summary>Otros detalles<span className="menor">{informan.length}</span></summary>
                  <ul className="hallazgos">{informan.map(hallazgo)}</ul>
                </details>
              )}
            </>
          )}
        </div>
      </aside>
    </main>
  );
}
