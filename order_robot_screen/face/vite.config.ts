// Streamlit에 넘길 ES 모듈 하나(dist/face.js)와 CSS 하나(dist/face.css)를 만든다
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // 라이브러리로 묶을 때는 process.env.NODE_ENV가 그대로 남는다. 브라우저에는 process가 없으므로 여기서 못박는다
  define: { 'process.env.NODE_ENV': '"production"' },
  build: {
    outDir: 'dist',
    emptyOutDir: true, // 묶을 때마다 옛 도장(stamp.json)도 지워진다
    copyPublicDir: false,
    lib: { entry: 'src/streamlit.tsx', formats: ['es'], fileName: () => 'face.js', cssFileName: 'face' },
  },
})
