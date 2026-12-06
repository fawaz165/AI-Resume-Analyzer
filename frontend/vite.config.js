import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  base: './',
  plugins: [react()],
  server: { host: '127.0.0.1', port: 5173, strictPort: true },
  build: {
    rollupOptions: {
      output: {
        // Recharts and its d3 dependencies are only needed by the lazily loaded results, history and
        // insights views, so keep them in one cacheable chunk outside the initial bundle.
        manualChunks(id) {
          // React must stay out of the charts chunk, or the start page would have to download Recharts.
          if (/node_modules[\\/](react|react-dom|scheduler|react-is)[\\/]/.test(id)) {
            return 'react'
          }
          if (/node_modules[\\/](recharts|d3-[^\\/]+|victory-vendor|recharts-scale|react-smooth|decimal\.js-light|eventemitter3|lodash)[\\/]/.test(id)) {
            return 'charts'
          }
          return undefined
        },
      },
    },
  },
})
