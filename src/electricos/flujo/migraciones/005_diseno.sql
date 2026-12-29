-- La instalación: la propone el programa, la corrige una persona y la aprueba quien administra.
ALTER TABLE revisiones ADD COLUMN propuesta boolean NOT NULL DEFAULT false; -- el programa ubicó la instalación en esta revisión
CREATE INDEX ON revisiones (proyecto_id, numero DESC) WHERE propuesta;
ALTER TABLE aprobaciones DROP CONSTRAINT aprobaciones_etapa_check,
    ADD CONSTRAINT aprobaciones_etapa_check CHECK (etapa IN ('recintos', 'diseno'));
ALTER TABLE trabajos DROP CONSTRAINT trabajos_tipo_check,
    ADD CONSTRAINT trabajos_tipo_check CHECK (tipo IN ('diagnosticar', 'reconocer', 'control', 'electrico'));
ALTER TABLE salidas DROP CONSTRAINT salidas_tipo_check,
    ADD CONSTRAINT salidas_tipo_check CHECK (tipo IN ('control', 'electrico'));
