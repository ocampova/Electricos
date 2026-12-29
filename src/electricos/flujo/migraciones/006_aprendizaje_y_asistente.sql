-- Lo que cada equipo de trabajo le enseñó al programa. Cada cambio es una versión nueva que aprobó una persona.
CREATE TABLE criterios (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    equipo_id uuid NOT NULL REFERENCES equipos,
    numero int NOT NULL CHECK (numero >= 1),
    contenido jsonb NOT NULL,
    -- La sugerencia que se adoptó o la versión a la que se volvió.
    motivo jsonb NOT NULL,
    creado_por uuid NOT NULL REFERENCES usuarios,
    creado timestamptz NOT NULL DEFAULT now(),
    UNIQUE (equipo_id, numero)
);
CREATE TRIGGER criterios_inmutables BEFORE UPDATE OR DELETE OR TRUNCATE ON criterios
    FOR EACH STATEMENT EXECUTE FUNCTION solo_agregar();

-- Una sugerencia descartada solo vuelve si más casas la respaldan.
CREATE TABLE sugerencias_descartadas (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    equipo_id uuid NOT NULL REFERENCES equipos,
    clave text NOT NULL,
    veces int NOT NULL,
    descartada_por uuid NOT NULL REFERENCES usuarios,
    cuando timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON sugerencias_descartadas (equipo_id, clave);

-- Cambios pedidos con palabras. El asistente solo puede escribir `propuesta`; el worker la aplica como una revisión sin aprobar.
CREATE TABLE pedidos (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    proyecto_id uuid NOT NULL REFERENCES proyectos,
    revision_id bigint NOT NULL REFERENCES revisiones,
    texto text NOT NULL CHECK (texto <> ''),
    estado text NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'en_curso', 'listo', 'fallido')),
    llamadas int NOT NULL DEFAULT 0,
    propuesta jsonb,
    respuesta text,
    creado_por uuid NOT NULL REFERENCES usuarios,
    creado timestamptz NOT NULL DEFAULT now(),
    tomado timestamptz,
    terminado timestamptz
);
CREATE INDEX ON pedidos (proyecto_id, creado DESC);
CREATE INDEX ON pedidos (creado) WHERE estado IN ('pendiente', 'en_curso');
CREATE UNIQUE INDEX ON pedidos (proyecto_id) WHERE estado IN ('pendiente', 'en_curso');

ALTER TABLE revisiones ADD COLUMN pedido_id uuid REFERENCES pedidos,
    DROP CONSTRAINT revisiones_check1, -- la del autor; revisiones_check es la de la huella
    ADD CONSTRAINT revisiones_autor_check CHECK (num_nonnulls(archivo_id, creada_por, pedido_id) = 1);

GRANT SELECT, UPDATE ON pedidos TO electricos_worker;

-- El asistente recibe texto de personas y habla con un modelo externo: solo ve revisiones y solo escribe su propuesta.
DO $$ BEGIN
    CREATE ROLE electricos_mcp NOLOGIN;
EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
END $$;
GRANT SELECT ON migraciones, revisiones TO electricos_mcp;
GRANT SELECT (id, proyecto_id, revision_id, estado, llamadas, propuesta) ON pedidos TO electricos_mcp;
GRANT UPDATE (llamadas, propuesta) ON pedidos TO electricos_mcp;
