// JS 시험. 위의 define이 시험에 닿지 않게 따로 둔다
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    // 모든 쪽(수백 쪽)을 그려 보는 시험이 있다. 컴퓨터가 바쁘면 기본 5초를 넘기므로 넉넉히 준다
    testTimeout: 120_000,
    hookTimeout: 120_000,
    // 보고서는 show_face.py stamp가 읽는다. 소스 폴더 밖에 써야 소스의 지문이 바뀌지 않는다
    reporters: ['default', 'json'],
    outputFile: { json: 'node_modules/.face/tests.json' },
  },
})
