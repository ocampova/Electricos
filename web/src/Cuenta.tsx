import { LogOut } from "lucide-react";
import { type FormEvent, useState } from "react";
import { pedir, type Yo } from "./api";
import { Alerta, CAMPO_CLAVE, mensaje } from "./comun";

export function Cuenta({ yo, elegir, recargar, salir }: { yo: Yo; salir: () => void; elegir: (equipo: string) => void; recargar: () => Promise<unknown> }) {
  const [error, setError] = useState<string | null>(null);
  const [cambiada, setCambiada] = useState(false);
  const [errorEquipo, setErrorEquipo] = useState<string | null>(null);
  const [errorCorreo, setErrorCorreo] = useState<string | null>(null);
  const [enviado, setEnviado] = useState<string | null>(null);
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
  const correo = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formulario = e.currentTarget;
    const f = new FormData(formulario);
    setErrorCorreo(null);
    setEnviado(null);
    try {
      await pedir("POST", "/yo/correo", { correo: f.get("correo"), clave: f.get("clave") });
      setEnviado(String(f.get("correo")));
      formulario.reset();
    } catch (e) {
      setErrorCorreo(mensaje(e));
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
      <div className="titulo">
        <h1>{yo.nombre}</h1>
        <button onClick={salir}><LogOut aria-hidden />Cerrar sesión</button>
      </div>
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
          <details open={!yo.equipos.length}>
          <summary>Crear otro equipo</summary>
          <form className="fila" onSubmit={equipo}>
            <label>
              Nombre del equipo
              <input name="nombre" required maxLength={100} />
            </label>
            <button>Crear equipo</button>
            <p className="menor">Tendrá sus propios proyectos, que los demás equipos no ven.</p>
            <Alerta>{errorEquipo}</Alerta>
          </form>
          </details>
        )}
      </section>
      {yo.correo_activo && (
        <section>
          <h2>Correo para recuperar la clave</h2>
          <p className="suave">{yo.correo ?? "Sin correo no podrá recuperar la clave si la olvida."}</p>
          <details open={!yo.correo}>
          <summary>{yo.correo ? "Cambiar el correo" : "Agregar mi correo"}</summary>
          <form className="columna" onSubmit={correo}>
            <label>
              {yo.correo ? "Correo nuevo" : "Correo"}
              <input name="correo" type="email" autoComplete="email" required maxLength={200} />
            </label>
            <label>
              Su clave
              <input name="clave" type="password" autoComplete="current-password" required />
            </label>
            <Alerta>{errorCorreo}</Alerta>
            {enviado && (
              <p className="bien" role="status">
                Abra el enlace que enviamos a {enviado}. Vence en una hora.
              </p>
            )}
            <div>
              <button>Enviar confirmación</button>
            </div>
          </form>
          </details>
        </section>
      )}
      <section>
        <h2>Clave</h2>
        <details>
        <summary>Cambiar la clave</summary>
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
        </details>
      </section>
    </main>
  );
}
