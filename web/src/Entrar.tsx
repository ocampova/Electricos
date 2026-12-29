import { type FormEvent, useEffect, useState } from "react";
import { pedir } from "./api";
import { Alerta, mensaje } from "./comun";
import logo from "./logo.svg";
import { Portada } from "./Portada";

export function FormularioEntrar({ listo, texto = "Entrar" }: { listo: () => unknown; texto?: string }) {
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setOcupado(true);
    setError(null);
    try {
      await pedir("POST", "/sesion", { usuario: f.get("usuario"), clave: f.get("clave") });
      await listo();
    } catch (e) {
      setError(mensaje(e));
    }
    setOcupado(false);
  };
  return (
    <form onSubmit={enviar}>
      <label>
        Usuario
        <input name="usuario" autoComplete="username" autoCapitalize="none" autoCorrect="off" required />
      </label>
      <label>
        Clave
        <input name="clave" type="password" autoComplete="current-password" required />
      </label>
      <Alerta>{error}</Alerta>
      <button className="principal" disabled={ocupado}>
        {ocupado ? "Un momento…" : texto}
      </button>
    </form>
  );
}

export function Entrar({ listo }: { listo: () => unknown }) {
  const [correo, setCorreo] = useState(false);
  useEffect(() => {
    pedir<{ correo: boolean }>("GET", "/recuperaciones").then((r) => setCorreo(r.correo), () => {});
  }, []);
  return (
    <Portada>
      <img src={logo} alt="" width="56" height="56" />
      <h1>Eléctricos</h1>
      <p>Suba el plano de una casa y reciba el borrador de su instalación eléctrica.</p>
      <FormularioEntrar listo={listo} />
      {correo && <a href="#/olvide">Olvidé mi clave</a>}
      {correo ? (
        <a className="boton" href="#/crear-cuenta">
          Crear cuenta
        </a>
      ) : (
        <p className="menor">¿Sin cuenta? Pida un enlace de invitación a quien administra su equipo.</p>
      )}
    </Portada>
  );
}
