import { type FormEvent, StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { type Archivo, type Diagnostico, ErrorApi, pedir, type Proyecto, type Resumen, type Rol, type Uso } from "./api";
import { Reporte } from "./Reporte";
import "./estilo.css";

const USOS: Record<Uso, string> = { operacion: "Proyecto nuevo", patrones: "Histórico", reservado: "Reservado" };
const ROLES: Record<Rol, string> = { arquitectonico: "Arquitectónico", electrico_historico: "Eléctrico" };
const texto = (e: unknown) => (e instanceof Error ? e.message : "Error inesperado");
const tamano = (b: number) => (b < 1024 * 1024 ? `${Math.ceil(b / 1024)} KB` : `${(b / 1024 / 1024).toFixed(1)} MB`);
const fecha = (s: string) => new Date(s).toLocaleDateString("es-CR", { day: "numeric", month: "short", year: "numeric" });

/** La dirección es #/proyecto/<id>/archivo/<id>, para que el botón Atrás funcione. */
function useRuta() {
  const [ruta, setRuta] = useState(location.hash);
  useEffect(() => {
    const cambio = () => setRuta(location.hash);
    addEventListener("hashchange", cambio);
    return () => removeEventListener("hashchange", cambio);
  }, []);
  const [, , proyecto, , archivo] = ruta.split("/");
  return { proyecto, archivo };
}

function Aviso({ mensaje }: { mensaje: string | null }) {
  return mensaje ? (
    <p className="error" role="alert">
      {mensaje}
    </p>
  ) : null;
}

function Entrar({ listo }: { listo: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setOcupado(true);
    try {
      await pedir("POST", "/sesion", { usuario: f.get("usuario"), clave: f.get("clave") });
      listo();
    } catch (e) {
      setError(texto(e));
      setOcupado(false);
    }
  };
  return (
    <form className="entrar" onSubmit={enviar}>
      <h1>Electricos</h1>
      <label>
        Usuario
        <input name="usuario" autoComplete="username" required autoFocus />
      </label>
      <label>
        Clave
        <input name="clave" type="password" autoComplete="current-password" required />
      </label>
      <Aviso mensaje={error} />
      <button disabled={ocupado}>Entrar</button>
    </form>
  );
}

function Lista({ fallo }: { fallo: (e: unknown) => void }) {
  const [proyectos, setProyectos] = useState<Resumen[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    pedir<Resumen[]>("GET", "/proyectos").then(setProyectos).catch(fallo);
  }, [fallo]);
  const crear = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      const { id } = await pedir<{ id: string }>("POST", "/proyectos", { nombre: f.get("nombre"), uso: f.get("uso") });
      location.hash = `#/proyecto/${id}`;
    } catch (e) {
      setError(texto(e));
    }
  };
  return (
    <>
      <h1>Proyectos</h1>
      <form className="fila" onSubmit={crear}>
        <label className="crece">
          Nombre
          <input name="nombre" required maxLength={200} />
        </label>
        <label>
          Uso
          <select name="uso">
            {Object.entries(USOS).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <button>Crear proyecto</button>
      </form>
      <p className="nota">
        Los reservados se guardan, pero no se analizan: sirven para la evaluación final. El uso no se puede cambiar después.
      </p>
      <Aviso mensaje={error} />
      {proyectos?.length === 0 && <p>Todavía no hay proyectos.</p>}
      <ul className="tarjetas">
        {proyectos?.map((p) => (
          <li key={p.id}>
            <a href={`#/proyecto/${p.id}`}>
              <strong>{p.nombre}</strong>
              <span className="nota">
                {USOS[p.uso]} · {p.archivos} {p.archivos === 1 ? "archivo" : "archivos"} · {fecha(p.creado)}
              </span>
            </a>
          </li>
        ))}
      </ul>
    </>
  );
}

function Estado({ a, uso }: { a: Archivo; uso: Uso }) {
  if (uso === "reservado") return <span className="etiqueta">Guardado, sin analizar</span>;
  if (a.estado === "pendiente" || a.estado === "en_curso") return <span className="etiqueta">Analizando…</span>;
  if (a.estado === "fallido") return <span className="etiqueta baja">Falló</span>;
  if (a.lectura === "necesita_dxf") return <span className="etiqueta baja">Falta el DXF</span>;
  return a.calidad ? <span className={`etiqueta ${a.calidad}`}>Calidad {a.calidad}</span> : null;
}

function Detalle({ id, archivo, fallo }: { id: string; archivo?: string; fallo: (e: unknown) => void }) {
  const [p, setP] = useState<Proyecto | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [subiendo, setSubiendo] = useState(false);
  const cargar = useCallback(() => pedir<Proyecto>("GET", `/proyectos/${id}`).then(setP).catch(fallo), [id, fallo]);
  useEffect(() => void cargar(), [cargar]);
  const analizando = p?.archivos.some((a) => a.estado === "pendiente" || a.estado === "en_curso");
  useEffect(() => {
    if (!analizando) return;
    const t = setInterval(cargar, 2000);
    return () => clearInterval(t);
  }, [analizando, cargar]);

  const subir = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formulario = e.currentTarget;
    setSubiendo(true);
    setError(null);
    try {
      await pedir("POST", `/proyectos/${id}/archivos`, new FormData(formulario));
      formulario.reset();
      await cargar();
    } catch (e) {
      setError(texto(e));
    }
    setSubiendo(false);
  };
  const repetir = async (a: Archivo) => {
    try {
      await pedir("POST", `/archivos/${a.id}/diagnostico`);
      await cargar();
    } catch (e) {
      setError(texto(e));
    }
  };

  if (!p) return <p>Cargando…</p>;
  const abierto = p.archivos.find((a) => a.id === archivo);
  return (
    <>
      <nav>
        <a href="#/">Proyectos</a> / {abierto ? <a href={`#/proyecto/${id}`}>{p.nombre}</a> : p.nombre}
      </nav>
      {abierto ? (
        <VerArchivo a={abierto} fallo={fallo} />
      ) : (
        <>
          <h1>{p.nombre}</h1>
          <p className="nota">{USOS[p.uso]}</p>
          <form className="fila" onSubmit={subir}>
            <label className="crece">
              Archivo DXF o DWG
              <input name="archivo" type="file" accept=".dxf,.dwg" required />
            </label>
            <label>
              Tipo
              <select name="rol">
                {Object.entries(ROLES).map(([v, t]) => (
                  <option key={v} value={v}>
                    {t}
                  </option>
                ))}
              </select>
            </label>
            <button disabled={subiendo}>{subiendo ? "Subiendo…" : "Subir"}</button>
          </form>
          <Aviso mensaje={error} />
          {p.archivos.length === 0 && <p>Suba un plano para ver su diagnóstico.</p>}
          <ul className="tarjetas">
            {p.archivos.map((a) => (
              <li key={a.id} className="archivo">
                <div className="crece">
                  <strong>{a.nombre_original}</strong>
                  <span className="nota">
                    {ROLES[a.rol]} · {tamano(a.bytes)} · {fecha(a.subido)}
                  </span>
                  {a.estado === "fallido" && <span className="error">{a.error}</span>}
                </div>
                <Estado a={a} uso={p.uso} />
                {a.calidad && <a href={`#/proyecto/${id}/archivo/${a.id}`}>Ver diagnóstico</a>}
                {a.estado === "fallido" && (
                  <button className="secundario" onClick={() => repetir(a)}>
                    Reintentar
                  </button>
                )}
                <a href={`/api/archivos/${a.id}/original`} download>
                  Descargar
                </a>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

function VerArchivo({ a, fallo }: { a: Archivo; fallo: (e: unknown) => void }) {
  const [d, setD] = useState<Diagnostico | null>(null);
  useEffect(() => {
    pedir<Diagnostico>("GET", `/archivos/${a.id}/diagnostico`).then(setD).catch(fallo);
  }, [a.id, fallo]);
  return (
    <>
      <h1>{a.nombre_original}</h1>
      {d ? <Reporte d={d} /> : <p>Cargando…</p>}
    </>
  );
}

function App() {
  const [nombre, setNombre] = useState<string | null | undefined>(undefined); // undefined: aún no se sabe
  const [error, setError] = useState<string | null>(null);
  const { proyecto, archivo } = useRuta();
  const fallo = useCallback((e: unknown) => {
    if (e instanceof ErrorApi && e.estado === 401) setNombre(null);
    else setError(texto(e));
  }, []);
  const quien = useCallback(() => {
    pedir<{ nombre: string }>("GET", "/yo")
      .then((y) => setNombre(y.nombre))
      .catch(fallo);
  }, [fallo]);
  useEffect(quien, [quien]);
  useEffect(() => setError(null), [proyecto, archivo]);

  if (nombre === null) return <Entrar listo={quien} />;
  return (
    <>
      <header>
        <a href="#/">Electricos</a>
        {nombre && (
          <span>
            {nombre}{" "}
            <button className="secundario" onClick={() => pedir("DELETE", "/sesion").then(() => setNombre(null), fallo)}>
              Salir
            </button>
          </span>
        )}
      </header>
      <main>
        <Aviso mensaje={error} />
        {nombre && !error && (proyecto ? <Detalle key={proyecto} id={proyecto} archivo={archivo} fallo={fallo} /> : <Lista fallo={fallo} />)}
      </main>
    </>
  );
}

createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
