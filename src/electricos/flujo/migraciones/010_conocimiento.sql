-- La base de conocimiento de cada equipo: planos ya hechos que se suben sin crear un proyecto, y las casas entregadas.
ALTER TABLE proyectos DROP CONSTRAINT proyectos_uso_check,
    -- 'biblioteca' guarda los planos subidos; hay una por equipo y no sale en la lista de proyectos.
    ADD CONSTRAINT proyectos_uso_check CHECK (uso IN ('operacion', 'patrones', 'reservado', 'biblioteca'));
CREATE UNIQUE INDEX ON proyectos (equipo_id) WHERE uso = 'biblioteca';
ALTER TABLE archivos DROP CONSTRAINT archivos_rol_check,
    ADD CONSTRAINT archivos_rol_check CHECK (rol IN ('arquitectonico', 'electrico_historico', 'entregado')),
    -- Una persona decidió no aprender de este plano.
    ADD COLUMN excluido boolean NOT NULL DEFAULT false;
ALTER TABLE trabajos DROP CONSTRAINT trabajos_tipo_check,
    ADD CONSTRAINT trabajos_tipo_check CHECK (tipo IN ('diagnosticar', 'reconocer', 'control', 'electrico', 'leer'));

-- Los símbolos y los cuartos que se leyeron de un plano eléctrico ya hecho.
CREATE TABLE lecturas (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    archivo_id uuid NOT NULL REFERENCES archivos,
    resultado text NOT NULL,
    creada timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON lecturas (archivo_id, id DESC);

-- Qué es cada símbolo que el programa no reconoció. Vale para todos los planos del equipo.
CREATE TABLE simbolos (
    equipo_id uuid NOT NULL REFERENCES equipos,
    clave text NOT NULL,
    tipo text NOT NULL,
    dicho_por uuid NOT NULL REFERENCES usuarios,
    cuando timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (equipo_id, clave)
);

-- Un proyecto entregado queda cerrado y pasa a la base de conocimiento. Se puede reabrir.
CREATE TABLE entregas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    proyecto_id uuid NOT NULL REFERENCES proyectos,
    revision_id bigint NOT NULL REFERENCES revisiones,
    -- El DXF final, si lo retocaron en AutoCAD.
    archivo_id uuid REFERENCES archivos,
    excluida boolean NOT NULL DEFAULT false,
    entregado_por uuid NOT NULL REFERENCES usuarios,
    cuando timestamptz NOT NULL DEFAULT now(),
    reabierta timestamptz
);
CREATE UNIQUE INDEX ON entregas (proyecto_id) WHERE reabierta IS NULL;

GRANT SELECT, INSERT ON lecturas TO electricos_worker;
