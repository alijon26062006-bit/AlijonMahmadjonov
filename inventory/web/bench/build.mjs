import { build } from 'vite'
await build({ configFile: false, logLevel: 'error', build: { ssr: process.argv[2], outDir: process.argv[3], target: 'node22', emptyOutDir: false, rollupOptions: { external: [/onnxruntime-web/] } } })
