-- Un proyecto eliminado no se ve en ninguna parte, y se puede recuperar.
ALTER TABLE proyectos ADD COLUMN eliminado timestamptz,
    -- Al quitar todos los planos se empieza de nuevo: las revisiones hasta esta ya no cuentan.
    ADD COLUMN desde_revision int NOT NULL DEFAULT 0;
-- Un plano que se cambió por otro, o que se quitó al reiniciar. El mismo archivo se puede volver a subir.
ALTER TABLE archivos ADD COLUMN reemplazado timestamptz,
    DROP CONSTRAINT archivos_proyecto_id_rol_sha256_key;
CREATE UNIQUE INDEX archivos_vigentes ON archivos (proyecto_id, rol, sha256) WHERE reemplazado IS NULL;
GRANT SELECT (eliminado, desde_revision) ON proyectos TO electricos_worker;
