import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// In development, /api calls go to the FastAPI server on port 8000.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { chunkSizeWarningLimit: 900 }, // the code editor (CodeMirror) is most of the bundle
  server: { proxy: { "/api": process.env.API_URL || "http://localhost:8000" } },
});
