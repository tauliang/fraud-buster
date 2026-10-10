import {defineConfig} from '@playwright/test';
export default defineConfig({
 testDir:'./e2e',testMatch:'real-compose.spec.ts',workers:1,timeout:120000,expect:{timeout:15000},
 use:{baseURL:process.env.FRAUD_SCOUT_REAL_URL??'http://127.0.0.1:8181',browserName:'chromium',acceptDownloads:true,trace:'retain-on-failure'},
});
