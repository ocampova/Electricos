-- Los pedidos de un proyecto forman una conversación: lo que se deshizo tiene que saberse en el siguiente.
ALTER TABLE pedidos ADD COLUMN deshecho timestamptz;
