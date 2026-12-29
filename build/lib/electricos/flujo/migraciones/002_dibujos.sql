-- La vista previa de cada diagnóstico. El dibujo completo va al almacén, por su huella.
ALTER TABLE diagnosticos
    ADD COLUMN dibujo_sha256 text CHECK (dibujo_sha256 ~ '^[0-9a-f]{64}$'),
    ADD COLUMN miniatura text CHECK (miniatura ~ '^[ML0-9 -]+$');
