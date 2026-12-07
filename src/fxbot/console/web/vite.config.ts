import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'

export default defineConfig({
  plugins: [vue(), Components({
    dirs: [],
    dts: false,
    resolvers: [ElementPlusResolver()],
  })],
  resolve: {
    alias: {
      '@': resolve(__dirname, 'src')
    }
  },
  server: {
    port: 3000,
    proxy: {
      '/fxbot': {
        target: 'http://localhost:8080',
        changeOrigin: true,
        ws: true,
      }
    }
  },
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    cssCodeSplit: false,
    rollupOptions: {
      output: {
        onlyExplicitManualChunks: true,
        manualChunks(id) {
          const path = id.replace(/\\/g, '/')
          if (path.startsWith('\0commonjs') || path.startsWith('\0vite/')) return 'vendor'
          if (path.startsWith('\0plugin-vue:')) return 'shared'
          if (path.includes('/node_modules/')) return 'vendor'
          if (path.includes('/src/api/') || path.includes('/src/composables/') || path.includes('/src/utils/')) {
            return 'shared'
          }
          if (path.includes('/views/BotOpsView.vue') || path.includes('/components/BotOpsMessageRow.vue')) {
            return 'bot-ops'
          }
          if (path.includes('/views/LoginView.vue') || path.includes('/components/PasswordDialog.vue')) return
          if (path.includes('/src/views/') || path.includes('/src/components/')) return 'pages'
        },
      },
    },
  },
  base: '/fxbot/'
})
