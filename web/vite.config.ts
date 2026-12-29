import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: { assetsInlineLimit: 0 }, // la política de seguridad no admite recursos incrustados
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
