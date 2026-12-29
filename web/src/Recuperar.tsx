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
        <p>Si la cuenta existe, le llegará un enlace para elegir una clave nueva. Vence en una hora. Si no aparece, revise el correo no deseado.</p>
        <a className="boton" href="#/">
          Volver
        </a>
      </Portada>
    );
  return (
    <Portada>
      <h1>Recuperar la clave</h1>
      <p>Le enviaremos un enlace al correo de su cuenta.</p>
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

/** No crea la cuenta: la persona propietaria recibe el pedido y manda la invitación. */
export function PedirCuenta() {
  const [enviado, setEnviado] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setOcupado(true);
    setError(null);
    try {
      await pedir("POST", "/solicitudes", { nombre: f.get("nombre"), correo: f.get("correo") });
      setEnviado(String(f.get("correo")));
    } catch (e) {
      setError(mensaje(e));
    }
    setOcupado(false);
  };
  return (
    <Portada>
      <h1>{enviado ? "Solicitud enviada" : "Crear cuenta"}</h1>
      <p>
        {enviado
          ? `Cuando la acepten, llegará a ${enviado} un enlace para elegir su usuario y su clave.`
          : "Los planos son privados, así que cada cuenta se aprueba antes de entrar."}
      </p>
      {!enviado && (
        <form onSubmit={enviar}>
          <label>
            Su nombre
            <input name="nombre" required maxLength={100} autoComplete="name" />
          </label>
          <label>
            Correo
            <input name="correo" type="email" required maxLength={200} autoComplete="email" />
          </label>
          <Alerta>{error}</Alerta>
          <button className="principal" disabled={ocupado}>
            {ocupado ? "Un momento…" : "Pedir cuenta"}
          </button>
        </form>
      )}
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
