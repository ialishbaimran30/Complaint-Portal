// Production SPA host for Railway; serves only the generated dist directory.
import http from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { resolve, sep, extname } from 'node:path';
const root=resolve('dist');
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8',
  '.css':'text/css; charset=utf-8','.png':'image/png','.svg':'image/svg+xml','.ico':'image/x-icon',
  '.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.woff2':'font/woff2'};
http.createServer(async (req,res)=>{
  try {
    if (!['GET','HEAD'].includes(req.method)) {res.writeHead(405);res.end();return;}
    const url=new URL(req.url,'http://localhost');
    let path=resolve(root,'.'+decodeURIComponent(url.pathname));
    if (path!==root && !path.startsWith(root+sep)) {res.writeHead(403);res.end();return;}
    let exists=false;
    try {exists=(await stat(path)).isFile();} catch { /* SPA fallback below */ }
    if (!exists) {
      if (url.pathname.startsWith('/assets/') || url.pathname.split('/').some(part=>part.startsWith('.'))) {res.writeHead(404);res.end();return;}
      path=resolve(root,'index.html');
    }
    const data=await readFile(path);
    res.writeHead(200,{'Content-Type':types[extname(path)]||'application/octet-stream',
      'Cache-Control':extname(path)==='.html'?'no-store':'public, max-age=3600',
      'X-Content-Type-Options':'nosniff'});
    res.end(req.method==='HEAD'?undefined:data);
  } catch {res.writeHead(400);res.end();}
}).listen(Number(process.env.PORT||5173),'0.0.0.0');
