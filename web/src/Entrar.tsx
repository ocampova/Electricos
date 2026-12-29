import { type FormEvent, useState } from "react";
import { pedir } from "./api";
import { Alerta, mensaje } from "./comun";

export function Entrar({ listo }: { listo: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setOcupado(true);
    setError(null);
    try {
      await pedir("POST", "/sesion", { usuario: f.get("usuario"), clave: f.get("clave") });
      listo();
    } catch (e) {
      setError(mensaje(e));
      setOcupado(false);
    }
  };
  return (
    <main className="entrar">
      <form onSubmit={enviar}>
        <h1>Electricos</h1>
        <p>Del plano arquitectónico al borrador eléctrico, con revisión profesional.</p>
        <label>
          Usuario
          <input name="usuario" autoComplete="username" autoCapitalize="none" required autoFocus />
        </label>
        <label>
          Clave
          <input name="clave" type="password" autoComplete="current-password" required />
        </label>
        <Alerta>{error}</Alerta>
        <button className="principal" disabled={ocupado}>
          {ocupado ? "Entrando…" : "Entrar"}
        </button>
      </form>
    </main>
  );
}
