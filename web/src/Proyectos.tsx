import { FileCheck, LibraryBig, Lightbulb, Mail, Plus, Search, Undo2, Upload, UserPlus } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { type Aprendizaje, pedir, type Resumen, subirArchivo, type Yo } from "./api";
import { Alerta, contar, fecha, mensaje, Miniatura, USOS } from "./comun";

function Nuevo({ equipo, cerrar }: { equipo: string; cerrar?: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [nombre, setNombre] = useState("");
  const [planos, setPlanos] = useState<File[]>([]);
  const [avance, setAvance] = useState<number | null>(null);
  const [encima, setEncima] = useState(false);
  const [creado, setCreado] = useState<string | null>(null); // si falla la subida, no se crea dos veces
  const elegir = (lista: FileList | null) => {
    const nuevos = [...(lista ?? [])];
    if (!nuevos.length) return;
    const malo = nuevos.find((a) => !/\.(dxf|dwg)$/i.test(a.name));
    setError(malo ? `${malo.name} no es un DWG ni un DXF.` : null);
    if (malo) return;
    setPlanos(nuevos);
    if (!nombre.trim()) setNombre(nuevos[0].name.replace(/\.(dxf|dwg)$/i, "").replace(/[_-]+/g, " ").trim().replace(/^./, (x) => x.toUpperCase()));
  };
  const crear = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const reservado = new FormData(e.currentTarget).has("reservado");
    setError(null);
    setAvance(0);
    try {
      const id = creado ?? (await pedir<{ id: string }>("POST", "/proyectos", { equipo, nombre, uso: reservado ? "reservado" : "operacion" })).id;
      setCreado(id);
      for (const [i, a] of planos.entries()) await subirArchivo(`/proyectos/${id}/archivos`, a, (v) => setAvance((i + v) / planos.length), "arquitectonico");
      location.hash = `#/proyecto/${id}`;
    } catch (e) {
      setError(mensaje(e));
      setAvance(null);
    }
  };
  return (
    <form className="nuevo" onSubmit={crear}>
      <div className={`soltar ${encima ? "encima" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setEncima(true); }}
        onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setEncima(false)}
        onDrop={(e) => { e.preventDefault(); setEncima(false); elegir(e.dataTransfer.files); }}>
        {planos.length ? <FileCheck className="bien" aria-hidden /> : <Upload aria-hidden />}
        <p>
          {planos.length ? <strong>{planos.map((a) => a.name).join(", ")}</strong> : <><strong>Plano arquitectónico en DWG o DXF</strong><br />Arrástrelo aquí o elíjalo. <a href="#/ayuda">¿Qué archivos sirven?</a></>}
        </p>
        <label className="boton">
          {planos.length ? "Cambiar" : "Elegir archivo"}
          <input type="file" accept=".dxf,.dwg" multiple onChange={(e) => { elegir(e.target.files); e.target.value = ""; }} />
        </label>
      </div>
      <label>
        Nombre de la casa
        <input name="nombre" required maxLength={200} value={nombre} onChange={(e) => setNombre(e.target.value)} placeholder="Casa de dos niveles" />
      </label>
      <details>
        <summary>Opciones</summary>
        <label className="opcion">
          <input type="checkbox" name="reservado" />
          <span>Guardar sin analizar. Sirve para apartar planos y evaluar el programa al final.</span>
        </label>
      </details>
      <Alerta>{error}</Alerta>
      <div className="acciones">
        <button className="principal" disabled={avance !== null}>
          {avance === null ? "Empezar" : planos.length ? "Subiendo…" : "Un momento…"}
        </button>
        {cerrar && (
          <button type="button" onClick={cerrar}>
            Cancelar
          </button>
        )}
        {avance !== null && planos.length > 0 && <progress value={avance} aria-label="Subiendo el plano" />}
      </div>
    </form>
  );
}

const PASO: Record<NonNullable<Resumen["paso"]>, string> = {
  plano: "Falta un plano legible",
  leyendo: "Leyendo el plano…",
  cuartos: "Sigue: confirmar los cuartos",
  instalacion: "Sigue: revisar la instalación",
  entregar: "Plano eléctrico listo",
  entregado: "Entregado",
};

function resumen(p: Resumen) {
  if (p.paso) return PASO[p.paso];
  return `${p.archivos ? contar(p.archivos, "plano", "planos") : "Sin planos"}, ${USOS[p.uso].nombre.toLowerCase()}`;
}

/** Con un solo equipo no hay nada que elegir. */
function Titulo({ yo, equipo, elegir }: Omit<Props, "fallo">) {
  return (
    <h1>
      Proyectos
      {yo.equipos.length > 1 && (
        <select aria-label="Equipo" value={equipo} onChange={(e) => elegir(e.target.value)}>
          {yo.equipos.map((e) => (
            <option key={e.id} value={e.id}>
              {e.nombre}
            </option>
          ))}
        </select>
      )}
    </h1>
  );
}

/** Los que se eliminaron, por si hace falta alguno. */
function Eliminados({ lista, recuperar }: { lista: Resumen[]; recuperar: (id: string) => Promise<void> }) {
  const [error, setError] = useState<string | null>(null);
  if (!lista.length) return null;
  return (
    <details className="otro-plano">
      <summary>Eliminados ({lista.length})</summary>
      <ul className="eliminados">
        {lista.map((p) => (
          <li key={p.id}>
            <span>
              <strong>{p.nombre}</strong> <span className="menor">{fecha(p.creado)}</span>
            </span>
            <button onClick={() => recuperar(p.id).catch((e) => setError(mensaje(e)))} aria-label={`Recuperar ${p.nombre}`}>
              <Undo2 aria-hidden />
              Recuperar
            </button>
          </li>
        ))}
      </ul>
      <Alerta>{error}</Alerta>
    </details>
  );
}

interface Props {
  yo: Yo;
  equipo: string;
  elegir: (equipo: string) => void;
  fallo: (e: unknown) => void;
}

export function Proyectos({ yo, equipo, elegir, fallo }: Props) {
  const titulo = <Titulo yo={yo} equipo={equipo} elegir={elegir} />;
  const [proyectos, setProyectos] = useState<Resumen[] | null>(null);
  const [eliminados, setEliminados] = useState<Resumen[]>([]);
  const [creando, setCreando] = useState(false);
  const [busca, setBusca] = useState("");
  const [sugerencias, setSugerencias] = useState(0);
  const traer = useCallback(async () => {
    const [vivos, fuera] = await Promise.all([pedir<Resumen[]>("GET", `/proyectos?equipo=${equipo}`), pedir<Resumen[]>("GET", `/proyectos?equipo=${equipo}&eliminados=true`)]);
    setProyectos(vivos);
    setEliminados(fuera);
  }, [equipo]);
  const papelera = <Eliminados lista={eliminados} recuperar={(id) => pedir("POST", `/proyectos/${id}/recuperacion`).then(traer)} />;
  useEffect(() => {
    traer().catch(fallo);
    // Es un aviso: si no se puede calcular, la página sigue igual.
    pedir<Aprendizaje>("GET", `/equipos/${equipo}/aprendizaje`).then((a) => setSugerencias(a.sugerencias.length)).catch(() => {});
  }, [equipo, traer, fallo]);

  if (!proyectos)
    return (
      <main className="pagina" aria-busy>
        <div className="titulo">{titulo}</div>
        <div className="mosaico">
          <span className="miniatura hueso" />
          <span className="miniatura hueso" />
          <span className="miniatura hueso" />
        </div>
      </main>
    );
  // Un solo aviso a la vez: el que espera una respuesta, luego el que mejora las propuestas, luego el de la cuenta.
  const sinCorreo = yo.correo_activo && !yo.correo && (
    <p className="aviso novedad">
      <Mail aria-hidden />
      <span>
        Si olvida la clave, no podrá recuperarla sin un correo. <a href="#/cuenta">Agregar mi correo</a>
      </span>
    </p>
  );
  const solicitudes = yo.solicitudes > 0 && (
    <p className="aviso novedad">
      <UserPlus aria-hidden />
      <span>
        {contar(yo.solicitudes, "persona pide", "personas piden")} una cuenta. <a href={`#/equipo/${equipo}`}>Decidir</a>
      </span>
    </p>
  );
  if (!proyectos.length)
    return (
      <main className="pagina primero">
        {yo.equipos.length > 1 && <div className="titulo">{titulo}</div>}
        {solicitudes || sinCorreo}
        <h1>Su primera casa</h1>
        <p>Suba el plano arquitectónico. El programa encuentra los cuartos y propone la instalación eléctrica; usted la revisa y descarga el plano.</p>
        <Nuevo equipo={equipo} />
        <p className="aviso novedad">
          <LibraryBig aria-hidden />
          <span>
            ¿Tiene planos eléctricos ya hechos? <a href={`#/equipo/${equipo}/conocimiento`}>Súbalos a la base de conocimiento</a> para que el programa aprenda cómo trabajan ustedes.
          </span>
        </p>
        {papelera}
      </main>
    );
  const visibles = proyectos.filter((p) => p.nombre.toLowerCase().includes(busca.trim().toLowerCase()));
  return (
    <main className="pagina">
      <div className="titulo">
        {titulo}
        {proyectos.length > 6 && (
          <label className="buscar">
            <Search aria-hidden />
            <input type="search" aria-label="Buscar proyecto" placeholder="Buscar" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </label>
        )}
        {!creando && (
          <button className="principal" onClick={() => setCreando(true)}>
            <Plus aria-hidden />
            Nueva casa
          </button>
        )}
      </div>
      {creando && <Nuevo equipo={equipo} cerrar={() => setCreando(false)} />}
      {solicitudes || (sugerencias > 0 ? (
        <p className="aviso novedad">
          <Lightbulb aria-hidden />
          <span>
            El programa notó costumbres que se repiten en sus planos. <a href={`#/equipo/${equipo}/conocimiento`}>Ver {contar(sugerencias, "sugerencia", "sugerencias")}</a>
          </span>
        </p>
      ) : sinCorreo)}
      {!visibles.length && <p>Ningún proyecto se llama así.</p>}
      <ul className="mosaico">
        {visibles.map((p) => (
          <li key={p.id}>
            <a href={`#/proyecto/${p.id}`}>
              <Miniatura ruta={p.miniatura} reservado={p.uso === "reservado"} vacio={!p.archivos} />
              <strong>{p.nombre}</strong>
              <span className={p.paso === "plano" ? "atencion" : p.paso === "entregar" || p.paso === "entregado" ? "bien" : undefined}>{resumen(p)}</span>
              <span>
                {fecha(p.creado)}
              </span>
            </a>
          </li>
        ))}
      </ul>
      {papelera}
    </main>
  );
}
