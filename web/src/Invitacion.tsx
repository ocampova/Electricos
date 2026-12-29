import { type FormEvent, useEffect, useState } from "react";
import { ErrorApi, pedir, type Yo } from "./api";
import { Alerta, CAMPO_CLAVE, mensaje } from "./comun";
import { FormularioEntrar } from "./Entrar";
import { Portada } from "./Portada";

/** Abre un enlace de invitación: crea la cuenta, o une la que ya existe. */
export function Invitacion({ token, yo, listo }: { token: string; yo: Yo | null; listo: (equipo: string) => void }) {
  const [invitacion, setInvitacion] = useState<{ equipo: string | null } | null>(null);
  const [caduca, setCaduca] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [conCuenta, setConCuenta] = useState(false);
  useEffect(() => {
    pedir<{ equipo: string | null }>("POST", "/invitaciones/ver", { token })
      .then(setInvitacion)
      .catch((e) => setCaduca(mensaje(e)));
  }, [token]);

  const aceptar = async (datos: object) => {
    setOcupado(true);
    setError(null);
    try {
      listo((await pedir<{ equipo: string }>("POST", "/invitaciones/aceptar", { token, ...datos })).equipo);
    } catch (e) {
      setError(e instanceof ErrorApi && e.estado === 401 ? "La sesión venció. Entre de nuevo." : mensaje(e));
      setOcupado(false);
    }
  };
  const crear = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const equipo = f.get("equipo");
    aceptar({
      cuenta: { usuario: f.get("usuario"), nombre: f.get("nombre"), clave: f.get("clave") },
      ...(equipo ? { equipo: { nombre: equipo } } : {}),
    });
  };

  if (caduca)
    return (
      <Portada>
        <h1>Enlace no disponible</h1>
        <p>{caduca}</p>
        <a className="boton" href="#/">
          Ir al inicio
        </a>
      </Portada>
    );
  if (!invitacion) return <Portada>{null}</Portada>;
  const inicial = invitacion.equipo === null;
  if (yo && !inicial)
    return (
      <Portada>
        <h1>Unirse a {invitacion.equipo}</h1>
        <p>Entrará con su cuenta actual, {yo.nombre}, y verá los proyectos de este equipo.</p>
        <Alerta>{error}</Alerta>
        <div className="acciones">
          <button className="principal" disabled={ocupado} onClick={() => aceptar({})}>
            Unirme al equipo
          </button>
          <a className="boton" href="#/">
            Ahora no
          </a>
        </div>
      </Portada>
    );
  if (conCuenta)
    return (
      <Portada>
        <h1>Unirse a {invitacion.equipo}</h1>
        <p>Entre con la cuenta que ya tiene.</p>
        <FormularioEntrar texto="Entrar y unirme" listo={() => aceptar({})} />
        <Alerta>{error}</Alerta>
        <button className="enlace" onClick={() => setConCuenta(false)}>
          Crear una cuenta nueva
        </button>
      </Portada>
    );
  return (
    <Portada>
      <h1>{inicial ? "Cree su cuenta" : `Unirse a ${invitacion.equipo}`}</h1>
      <p>
        {inicial
          ? "Será la persona propietaria del sistema. Después podrá invitar a su equipo."
          : "Cree su cuenta para ver los proyectos del equipo."}
      </p>
      <form onSubmit={crear}>
        {inicial && (
          <label>
            Nombre de su equipo
            <input name="equipo" required maxLength={100} autoComplete="organization" />
          </label>
        )}
        <label>
          Su nombre
          <input name="nombre" required maxLength={200} autoComplete="name" />
        </label>
        <label>
          Usuario
          <input name="usuario" required maxLength={200} autoComplete="username" autoCapitalize="none" autoCorrect="off" />
        </label>
        <label>
          Clave
          <input name="clave" {...CAMPO_CLAVE} />
          <span className="menor">12 caracteres como mínimo. Una frase corta funciona bien.</span>
        </label>
        <Alerta>{error}</Alerta>
        <button className="principal" disabled={ocupado}>
          {ocupado ? "Creando…" : "Crear cuenta"}
        </button>
      </form>
      {!inicial && (
        <button className="enlace" onClick={() => setConCuenta(true)}>
          Ya tengo cuenta
        </button>
      )}
    </Portada>
  );
}
