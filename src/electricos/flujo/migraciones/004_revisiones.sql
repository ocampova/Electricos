-- Cada cambio al contrato del proyecto es una fila nueva. La huella se comprueba en la base.
CREATE TABLE revisiones (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    proyecto_id uuid NOT NULL REFERENCES proyectos,
    numero int NOT NULL CHECK (numero >= 1),
    contenido text NOT NULL,
    sha256 text NOT NULL CHECK (sha256 = encode(sha256(convert_to(contenido, 'UTF8')), 'hex')),
    -- Lo que el programa no pudo resolver; ayuda a revisar y no forma parte del contrato.
    avisos jsonb NOT NULL DEFAULT '[]',
    -- Sin persona: la hizo el programa al leer este archivo.
    archivo_id uuid REFERENCES archivos,
    creada_por uuid REFERENCES usuarios,
    creada timestamptz NOT NULL DEFAULT now(),
    CHECK ((archivo_id IS NULL) <> (creada_por IS NULL)),
    UNIQUE (proyecto_id, numero)
);
CREATE INDEX ON revisiones (archivo_id, id DESC) WHERE archivo_id IS NOT NULL;
CREATE TRIGGER revisiones_inmutables BEFORE UPDATE OR DELETE OR TRUNCATE ON revisiones
    FOR EACH STATEMENT EXECUTE FUNCTION solo_agregar();

CREATE TABLE aprobaciones (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    proyecto_id uuid NOT NULL REFERENCES proyectos,
    revision_id bigint NOT NULL REFERENCES revisiones,
    etapa text NOT NULL CHECK (etapa IN ('recintos')),
    -- Huella de lo aprobado en la etapa. Si eso cambia, la aprobación deja de valer.
    huella text NOT NULL CHECK (huella ~ '^[0-9a-f]{64}$'),
    acierto jsonb NOT NULL,
    usuario_id uuid NOT NULL REFERENCES usuarios,
    cuando timestamptz NOT NULL DEFAULT now(),
    UNIQUE (revision_id, etapa)
);
CREATE INDEX ON aprobaciones (proyecto_id, etapa, huella);
CREATE TRIGGER aprobaciones_inmutables BEFORE UPDATE OR DELETE OR TRUNCATE ON aprobaciones
    FOR EACH STATEMENT EXECUTE FUNCTION solo_agregar();

ALTER TABLE trabajos DROP CONSTRAINT trabajos_tipo_check,
    ADD CONSTRAINT trabajos_tipo_check CHECK (tipo IN ('diagnosticar', 'reconocer', 'control')),
    ADD COLUMN revision_id bigint REFERENCES revisiones,
    -- La escala que indicó una persona, si la indicó.
    ADD COLUMN metros_por_unidad double precision CHECK (metros_por_unidad > 0);
DROP INDEX trabajos_archivo_id_tipo_idx;
CREATE UNIQUE INDEX trabajos_activo ON trabajos (archivo_id, tipo, coalesce(revision_id, 0))
    WHERE estado IN ('pendiente', 'en_curso');
CREATE INDEX ON trabajos (archivo_id, tipo, id DESC);

-- Archivos generados. El contenido va al almacén, por su huella.
CREATE TABLE salidas (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    revision_id bigint NOT NULL REFERENCES revisiones,
    archivo_id uuid NOT NULL REFERENCES archivos,
    tipo text NOT NULL CHECK (tipo IN ('control')),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    creada timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON salidas (archivo_id, tipo, id DESC);

-- El worker abre archivos ajenos: no puede ver cuentas ni aprobar. `migrar` le da acceso y clave.
DO $$ BEGIN
    CREATE ROLE electricos_worker NOLOGIN;
EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
END $$;
GRANT SELECT ON migraciones, archivos, trabajos, diagnosticos, revisiones, salidas TO electricos_worker;
GRANT SELECT (id, uso) ON proyectos TO electricos_worker;
GRANT INSERT, UPDATE ON trabajos TO electricos_worker;
GRANT INSERT ON diagnosticos, revisiones, salidas TO electricos_worker;
