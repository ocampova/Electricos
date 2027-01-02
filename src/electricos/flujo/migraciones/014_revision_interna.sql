-- El asistente revisa cada instalación recién propuesta antes de que alguien la vea. Usa la cola de los pedidos, pero no es parte de la conversación.
ALTER TABLE pedidos ADD COLUMN interno boolean NOT NULL DEFAULT false;
