import {defineConfig} from '@playwright/test';

// Playwright can attach an accessibility tree with provider identifiers even with traces off.
process.env.PLAYWRIGHT_NO_COPY_PROMPT = '1';

export default defineConfig({
 testDir:'./e2e',testMatch:'real-compose.spec.ts',workers:1,timeout:120000,expect:{timeout:15000},
 outputDir:'test-results/real-demo',preserveOutput:'never',
 use:{baseURL:process.env.FRAUD_BUSTER_REAL_URL??'http://127.0.0.1:8181',browserName:'chromium',acceptDownloads:true,trace:'off',screenshot:'off',video:'off',
   ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? {
     launchOptions:{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}
   } : {})},
});
