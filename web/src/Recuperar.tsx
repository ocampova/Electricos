import { type FormEvent, useEffect, useState } from "react";
import { pedir } from "./api";
import { Alerta, CAMPO_CLAVE, mensaje } from "./comun";
import { Portada } from "./Portada";

function Caduco({ children }: { children: string }) {
  return (
    <Portada>
      <h1>Enlace no disponible</h1>
      <p>{children}</p>
      <a className="boton" href="#/">
        Ir al inicio
      </a>
    </Portada>
  );
}

export function Olvide() {
  const [enviado, setEnviado] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const quien = new FormData(e.currentTarget).get("quien");
    setOcupado(true);
    setError(null);
    try {
      await pedir("POST", "/recuperaciones", { quien });
      setEnviado(true);
    } catch (e) {
      setError(mensaje(e));
    }
    setOcupado(false);
  };
  if (enviado)
    return (
      <Portada>
        <h1>Revise su correo</h1>
        <p>Si la cuenta tiene un correo confirmado, le llegará un enlace para elegir una clave nueva. Vence en una hora.</p>
        <a className="boton" href="#/">
          Volver
        </a>
      </Portada>
    );
  return (
    <Portada>
      <h1>Recuperar la clave</h1>
      <p>Le enviaremos un enlace al correo que confirmó en su cuenta.</p>
      <form onSubmit={enviar}>
        <label>
          Usuario o correo
          <input name="quien" required maxLength={200} autoComplete="username" autoCapitalize="none" autoCorrect="off" />
        </label>
        <Alerta>{error}</Alerta>
        <button className="principal" disabled={ocupado}>
          {ocupado ? "Un momento…" : "Enviar enlace"}
        </button>
      </form>
      <a href="#/">Volver</a>
    </Portada>
  );
}

export function ClaveNueva({ token, listo }: { token: string; listo: () => unknown }) {
  const [cuenta, setCuenta] = useState<{ usuario: string; nombre: string } | null>(null);
  const [caduca, setCaduca] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  useEffect(() => {
    pedir<{ usuario: string; nombre: string }>("POST", "/recuperaciones/ver", { token })
      .then(setCuenta)
      .catch((e) => setCaduca(mensaje(e)));
  }, [token]);
  const guardar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const clave = new FormData(e.currentTarget).get("clave");
    setOcupado(true);
    setError(null);
    try {
      await pedir("POST", "/recuperaciones/usar", { token, clave });
      await listo();
    } catch (e) {
      setError(mensaje(e));
      setOcupado(false);
    }
  };
  if (caduca) return <Caduco>{caduca}</Caduco>;
  if (!cuenta) return <Portada>{null}</Portada>;
  return (
    <Portada>
      <h1>Elija una clave nueva</h1>
      <p>
        {cuenta.nombre}, su usuario es <strong>{cuenta.usuario}</strong>.
      </p>
      <form onSubmit={guardar}>
        <input type="hidden" autoComplete="username" value={cuenta.usuario} readOnly />
        <label>
          Clave nueva
          <input name="clave" {...CAMPO_CLAVE} />
          <span className="menor">12 caracteres como mínimo. Una frase corta funciona bien.</span>
        </label>
        <Alerta>{error}</Alerta>
        <button className="principal" disabled={ocupado}>
          {ocupado ? "Guardando…" : "Guardar y entrar"}
        </button>
      </form>
    </Portada>
  );
}

export function ConfirmarCorreo({ token, listo }: { token: string; listo: () => unknown }) {
  const [hecho, setHecho] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirmar = () =>
    pedir("POST", "/recuperaciones/correo", { token }).then(
      () => {
        setHecho(true);
        listo();
      },
      (e) => setError(mensaje(e)),
    );
  if (error) return <Caduco>{error}</Caduco>;
  return (
    <Portada>
      <h1>{hecho ? "Correo confirmado" : "Confirme su correo"}</h1>
      <p>{hecho ? "Si olvida la clave, ahí recibirá el enlace para cambiarla." : "Se usará solo para recuperar la clave."}</p>
      {hecho ? (
        <a className="boton" href="#/">
          Continuar
        </a>
      ) : (
        <button className="principal" onClick={confirmar}>
          Confirmar
        </button>
      )}
    </Portada>
  );
}
