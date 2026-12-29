import { Lightbulb, Mail, Plus, Search, UserPlus } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { type Aprendizaje, pedir, type Resumen, type Uso, type Yo } from "./api";
import { Alerta, contar, fecha, mensaje, Miniatura, USOS } from "./comun";

function Nuevo({ equipo, cerrar }: { equipo: string; cerrar?: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const crear = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setOcupado(true);
    try {
      const { id } = await pedir<{ id: string }>("POST", "/proyectos", { equipo, nombre: f.get("nombre"), uso: f.get("uso") });
      location.hash = `#/proyecto/${id}`;
    } catch (e) {
      setError(mensaje(e));
      setOcupado(false);
    }
  };
  return (
    <form className="nuevo" onSubmit={crear}>
      <label>
        Nombre del proyecto
        <input name="nombre" required maxLength={200} autoFocus placeholder="Casa de dos niveles" />
      </label>
      <fieldset>
        <legend>Para qué es. No se puede cambiar después.</legend>
        {(["operacion", "reservado"] as Uso[]).map((u) => (
          <label key={u} className="opcion">
            <input type="radio" name="uso" value={u} defaultChecked={u === "operacion"} />
            <span>
              <strong>{USOS[u].nombre}</strong>
              {USOS[u].ayuda}
            </span>
          </label>
        ))}
      </fieldset>
      <p className="menor">Los planos eléctricos ya hechos no necesitan proyecto: súbalos en la <a href={`#/equipo/${equipo}/conocimiento`}>base de conocimiento</a>.</p>
      <Alerta>{error}</Alerta>
      <div className="acciones">
        <button className="principal" disabled={ocupado}>
          Crear proyecto
        </button>
        {cerrar && (
          <button type="button" onClick={cerrar}>
            Cancelar
          </button>
        )}
      </div>
    </form>
  );
}

function resumen(p: Resumen) {
  if (p.entregado) return "Entregado";
  if (!p.archivos) return "Sin planos";
  const planos = contar(p.archivos, "plano", "planos");
  if (p.uso === "reservado") return `${planos}, sin analizar`;
  if (p.analizando) return `${planos}, analizando`;
  return p.por_revisar ? `${planos}, ${p.por_revisar} por revisar` : `${planos}, sin pendientes`;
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

interface Props {
  yo: Yo;
  equipo: string;
  elegir: (equipo: string) => void;
  fallo: (e: unknown) => void;
}

export function Proyectos({ yo, equipo, elegir, fallo }: Props) {
  const titulo = <Titulo yo={yo} equipo={equipo} elegir={elegir} />;
  const [proyectos, setProyectos] = useState<Resumen[] | null>(null);
  const [creando, setCreando] = useState(false);
  const [busca, setBusca] = useState("");
  const [sugerencias, setSugerencias] = useState(0);
  useEffect(() => {
    pedir<Resumen[]>("GET", `/proyectos?equipo=${equipo}`).then(setProyectos).catch(fallo);
    // Es un aviso: si no se puede calcular, la página sigue igual.
    pedir<Aprendizaje>("GET", `/equipos/${equipo}/aprendizaje`).then((a) => setSugerencias(a.sugerencias.length)).catch(() => {});
  }, [equipo, fallo]);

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
        {solicitudes}
        {sinCorreo}
        <h2 className="grande">Empiece con un proyecto</h2>
        <p>
          Cada proyecto guarda los planos de una casa. Al subir uno verá el plano en pantalla, su escala, sus capas y lo que
          haya que corregir antes de diseñar.
        </p>
        <Nuevo equipo={equipo} />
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
            Nuevo proyecto
          </button>
        )}
      </div>
      {creando && <Nuevo equipo={equipo} cerrar={() => setCreando(false)} />}
      {solicitudes}
      {sinCorreo}
      {sugerencias > 0 && (
        <p className="aviso novedad">
          <Lightbulb aria-hidden />
          <span>
            El programa notó costumbres que se repiten en sus planos. <a href={`#/equipo/${equipo}/conocimiento`}>Ver {contar(sugerencias, "sugerencia", "sugerencias")}</a>
          </span>
        </p>
      )}
      {!visibles.length && <p>Ningún proyecto se llama así.</p>}
      <ul className="mosaico">
        {visibles.map((p) => (
          <li key={p.id}>
            <a href={`#/proyecto/${p.id}`}>
              <Miniatura ruta={p.miniatura} reservado={p.uso === "reservado"} vacio={!p.archivos} />
              <strong>{p.nombre}</strong>
              <span className={p.por_revisar && !p.entregado ? "atencion" : undefined}>{resumen(p)}</span>
              <span>
                {USOS[p.uso].nombre}, {fecha(p.creado)}
              </span>
            </a>
          </li>
        ))}
      </ul>
    </main>
  );
}
