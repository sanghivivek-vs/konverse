import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev server proxies the control-plane API so the dashboard can call /v1/* directly.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/v1": "http://localhost:8000",
      "/health": "http://localhost:8000",
    },
  },
});
