import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const proxied = process.env.DEV_API_URL !== undefined;

export default defineConfig({
  base: "/ui/",
  server: {
    proxy: proxied
      ? {
          "/v1": { target: process.env.DEV_API_URL },
          "/healthz": { target: process.env.DEV_API_URL },
        }
      : undefined,
  },
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  plugins: [react(), tailwindcss()],
  build: {
    assetsDir: "",
    rollupOptions: {
      output: { entryFileNames: "app.js", chunkFileNames: "[name]-[hash].js", assetFileNames: "[name][extname]" },
    },
  },
});
