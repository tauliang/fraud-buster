import '@testing-library/jest-dom/vitest';
import { afterEach, vi } from 'vitest';
import { cleanup } from '@testing-library/react';
afterEach(()=>{window.history.replaceState(null,'','/');cleanup();vi.restoreAllMocks();});
