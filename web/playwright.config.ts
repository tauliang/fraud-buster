import {defineConfig} from '@playwright/test';
export default defineConfig({
 testDir:'./e2e',testIgnore:['local-compose.spec.ts','real-compose.spec.ts'],workers:1,timeout:60000,expect:{timeout:10000},
 use:{baseURL:'http://127.0.0.1:5173',browserName:'chromium',acceptDownloads:true,trace:'retain-on-failure',...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?{launchOptions:{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH}}:{})},
 globalTeardown:'./e2e/teardown.ts',
 webServer:[
  {command:'PATH="$PWD/.venv/bin:$PATH" DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false .venv/bin/python -m pytest tests/integration/browser/serve.py -q -s',cwd:'..',url:'http://127.0.0.1:8081/__test__/bootstrap',timeout:120000},
  {command:'npm run dev -- --port 5173 --strictPort',url:'http://127.0.0.1:5173',timeout:60000},
 ],
});
