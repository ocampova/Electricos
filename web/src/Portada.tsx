import type { ReactNode } from "react";

/** Una planta que recibe su instalación eléctrica: lo que hace el sistema. */
function Planta() {
  const muros = "M30 30H370V270H30ZM170 30V270M30 150H370";
  const puertas = "M170 185H210A40 40 0 0 1 170 225M330 150V110A40 40 0 0 0 290 150M80 150V186A36 36 0 0 0 116 150M274 270V226A44 44 0 0 0 230 270";
  const huecos = "M170 185V225M80 150H116M230 270H274M290 150H330";
  const lineas = [
    "M44 252C70 215 85 212 100 212S150 236 158 244",
    "M100 212C60 170 70 120 100 90",
    "M100 90C130 62 180 60 210 60S270 66 290 90",
    "M210 60C225 110 215 180 280 205",
    "M280 205C310 215 340 225 358 232",
    "M290 90C320 70 340 60 358 58",
    "M100 90C70 75 55 65 42 60",
  ];
  const luces = [[100, 212], [100, 90], [290, 90], [280, 205], [210, 60]];
  const tomas = [[158, 244], [358, 232], [358, 58], [42, 60]];
  return (
    <svg className="planta" viewBox="20 20 360 260" aria-hidden>
      <path className="muro" d={muros} />
      <path className="vano" d={muros} />
      <path className="hueco" d={huecos} />
      <path className="detalle" d={puertas} />
      <path className="ventana" d="M80 30H130M280 30H340M370 180V225M30 195V230M80 270H130" />
      <g className="circuitos">
        {lineas.map((d) => (
          <path key={d} d={d} pathLength={1} />
        ))}
      </g>
      <g className="simbolos">
        <path className="tablero" d="M34 246H46V260H34Z" />
        {luces.map(([x, y]) => (
          <path key={`${x}-${y}`} d={`M${x - 7} ${y}a7 7 0 1 0 14 0a7 7 0 1 0 -14 0M${x - 5} ${y - 5}l10 10M${x + 5} ${y - 5}l-10 10`} />
        ))}
        {tomas.map(([x, y]) => (
          <path key={`${x}-${y}`} d={`M${x - 5} ${y}a5 5 0 1 0 10 0a5 5 0 1 0 -10 0M${x - 2} ${y - 8}v16M${x + 2} ${y - 8}v16`} />
        ))}
      </g>
    </svg>
  );
}

export function Portada({ children }: { children: ReactNode }) {
  return (
    <main className="portada">
      <Planta />
      <div className="acceso">{children}</div>
    </main>
  );
}
