import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // The chart library is big. One bundle is fine for a dashboard of this size.
  build: { chunkSizeWarningLimit: 900 },
  server: {
    port: 5173,
    // During development, forward API calls to FastAPI. The browser sees one address,
    // so cookies work the same way they do in production.
    proxy: { "/api": "http://localhost:8000" },
  },
});
