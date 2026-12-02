import { defineConfig } from 'vite';

// Same-origin requests keep the backend local without opening CORS.
const proxy = {
  '/api': {
    target: 'http://127.0.0.1:8000',
    ws: true,
    rewrite: (path: string) => path.replace(/^\/api/, ''),
  },
};
export default defineConfig(({ mode }) => {
  const testing = mode === 'test' || mode === 'security-test';
  const secureTest = mode === 'security-test';
  const selectedProxy = testing ? { '/api': { ...proxy['/api'], target: `http://127.0.0.1:${secureTest ? 18001 : 18000}` } } : proxy;
  return {
    server: { host: '127.0.0.1', port: testing ? secureTest ? 15174 : 15173 : 5173, strictPort: true, proxy: selectedProxy },
    preview: { host: '127.0.0.1', port: 4173, strictPort: true, proxy },
  };
});
