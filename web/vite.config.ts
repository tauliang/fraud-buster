import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
export default defineConfig({plugins:[react()],server:{proxy:{'/v1': process.env.FRAUD_BUSTER_API_PROXY || 'http://127.0.0.1:8081'}},test:{environment:'jsdom',setupFiles:['./src/test/setup.ts'],include:['src/**/*.test.{ts,tsx}'],coverage:{provider:'v8',include:['src/**/*.{ts,tsx}'],exclude:['src/**/*.test.*','src/test/**','src/main.tsx'],thresholds:{lines:80,statements:80,functions:80,branches:80,perFile:true},reporter:['text','json-summary']}}});
