import { type FormEvent, useState } from "react";
import { pedir, type Yo } from "./api";
import { Alerta, CAMPO_CLAVE, mensaje } from "./comun";

export function Cuenta({ yo, elegir, recargar }: { yo: Yo; elegir: (equipo: string) => void; recargar: () => Promise<unknown> }) {
  const [error, setError] = useState<string | null>(null);
  const [cambiada, setCambiada] = useState(false);
  const [errorEquipo, setErrorEquipo] = useState<string | null>(null);
  const clave = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formulario = e.currentTarget;
    const f = new FormData(formulario);
    setError(null);
    setCambiada(false);
    try {
      await pedir("POST", "/yo/clave", { actual: f.get("actual"), nueva: f.get("nueva") });
      formulario.reset();
      setCambiada(true);
    } catch (e) {
      setError(mensaje(e));
    }
  };
  const equipo = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setErrorEquipo(null);
    try {
      const { id } = await pedir<{ id: string }>("POST", "/equipos", { nombre: new FormData(e.currentTarget).get("nombre") });
      await recargar();
      elegir(id);
      location.hash = `#/equipo/${id}`;
    } catch (e) {
      setErrorEquipo(mensaje(e));
    }
  };
  return (
    <main className="pagina angosta">
      <h1>{yo.nombre}</h1>
      <p className="suave">Usuario: {yo.usuario}</p>
      <section>
        <h2>Equipos</h2>
        <ul className="personas">
          {yo.equipos.map((e) => (
            <li key={e.id}>
              <div>
                <strong>{e.nombre}</strong>
                <span className="menor">{e.rol === "admin" ? "Usted lo administra" : "Integrante"}</span>
              </div>
              <a className="boton" href={`#/equipo/${e.id}`}>
                Ver personas
              </a>
            </li>
          ))}
        </ul>
        {yo.propietario && (
          <form className="fila" onSubmit={equipo}>
            <label>
              Nuevo equipo
              <input name="nombre" required maxLength={100} />
            </label>
            <button>Crear equipo</button>
            <p className="menor">Tendrá sus propios proyectos, que los demás equipos no ven.</p>
            <Alerta>{errorEquipo}</Alerta>
          </form>
        )}
      </section>
      <section>
        <h2>Cambiar la clave</h2>
        <form className="columna" onSubmit={clave}>
          <input type="hidden" autoComplete="username" value={yo.usuario} readOnly />
          <label>
            Clave actual
            <input name="actual" type="password" autoComplete="current-password" required />
          </label>
          <label>
            Clave nueva
            <input name="nueva" {...CAMPO_CLAVE} />
            <span className="menor">12 caracteres como mínimo.</span>
          </label>
          <Alerta>{error}</Alerta>
          {cambiada && (
            <p className="bien" role="status">
              Clave cambiada. Se cerraron sus otras sesiones.
            </p>
          )}
          <div>
            <button>Cambiar clave</button>
          </div>
        </form>
      </section>
    </main>
  );
}
