import {defineConfig} from '@playwright/test';
export default defineConfig({
 testDir:'./e2e',testMatch:'local-compose.spec.ts',workers:1,timeout:90000,expect:{timeout:15000},
 use:{baseURL:process.env.FRAUD_BUSTER_COMPOSE_URL??'http://127.0.0.1:8080',browserName:'chromium',acceptDownloads:true,trace:'off',
   ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? {
     launchOptions:{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}
   } : {})},
});
