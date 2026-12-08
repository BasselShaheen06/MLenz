import { defineConfig } from "vite";

// The design tokens live in the Python package so the desktop app and this
// build cannot drift apart, which means importing JSON from one directory up.
export default defineConfig({
  // Relative asset URLs: the demo is embedded inside the portfolio, not at the
  // domain root.
  base: "./",
  server: {
    fs: { allow: [".."] },
    // The DICOM pipelines are built with threads and need SharedArrayBuffer,
    // which browsers only expose to cross-origin-isolated pages.
    headers: {
      "Cross-Origin-Opener-Policy": "same-origin",
      "Cross-Origin-Embedder-Policy": "require-corp",
    },
  },
  optimizeDeps: {
    // Leave them as native ESM: they resolve their wasm pipelines relative to
    // their own module URL, and pre-bundling breaks that path.
    exclude: ["itk-wasm", "@itk-wasm/image-io", "@itk-wasm/dicom"],
  },
  build: {
    target: "es2022",
  },
});
