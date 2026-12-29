import { Plus, Search } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { pedir, type Resumen, type Uso } from "./api";
import { Alerta, contar, fecha, mensaje, Miniatura, USOS } from "./comun";

function Nuevo({ cerrar }: { cerrar?: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const crear = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setOcupado(true);
    try {
      const { id } = await pedir<{ id: string }>("POST", "/proyectos", { nombre: f.get("nombre"), uso: f.get("uso") });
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
        {(Object.keys(USOS) as Uso[]).map((u) => (
          <label key={u} className="opcion">
            <input type="radio" name="uso" value={u} defaultChecked={u === "operacion"} />
            <span>
              <strong>{USOS[u].nombre}</strong>
              {USOS[u].ayuda}
            </span>
          </label>
        ))}
      </fieldset>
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
  if (!p.archivos) return "Sin planos";
  const planos = contar(p.archivos, "plano", "planos");
  if (p.uso === "reservado") return `${planos}, sin analizar`;
  if (p.analizando) return `${planos}, analizando`;
  return p.por_revisar ? `${planos}, ${p.por_revisar} por revisar` : `${planos}, sin pendientes`;
}

export function Proyectos({ fallo }: { fallo: (e: unknown) => void }) {
  const [proyectos, setProyectos] = useState<Resumen[] | null>(null);
  const [creando, setCreando] = useState(false);
  const [busca, setBusca] = useState("");
  useEffect(() => {
    pedir<Resumen[]>("GET", "/proyectos").then(setProyectos).catch(fallo);
  }, [fallo]);

  if (!proyectos)
    return (
      <main className="pagina" aria-busy>
        <h1>Proyectos</h1>
        <div className="mosaico">
          <span className="miniatura hueso" />
          <span className="miniatura hueso" />
          <span className="miniatura hueso" />
        </div>
      </main>
    );
  if (!proyectos.length)
    return (
      <main className="pagina primero">
        <h1>Empiece con un proyecto</h1>
        <p>
          Cada proyecto guarda los planos de una casa. Al subir uno verá el plano en pantalla, su escala, sus capas y lo que
          haya que corregir antes de diseñar.
        </p>
        <Nuevo />
      </main>
    );
  const visibles = proyectos.filter((p) => p.nombre.toLowerCase().includes(busca.trim().toLowerCase()));
  return (
    <main className="pagina">
      <div className="titulo">
        <h1>Proyectos</h1>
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
      {creando && <Nuevo cerrar={() => setCreando(false)} />}
      {!visibles.length && <p>Ningún proyecto se llama así.</p>}
      <ul className="mosaico">
        {visibles.map((p) => (
          <li key={p.id}>
            <a href={`#/proyecto/${p.id}`}>
              <Miniatura ruta={p.miniatura} reservado={p.uso === "reservado"} vacio={!p.archivos} />
              <strong>{p.nombre}</strong>
              <span className={p.por_revisar ? "atencion" : undefined}>{resumen(p)}</span>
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
