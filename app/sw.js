const scopePrefix='cbt-'+new URL(self.registration.scope).pathname+'-';
const cache=scopePrefix+'19';
const files=['./','index.html','identity.js','media.js','storage.js','binary-backup.js','transfer.js','session.js','app.js','taxonomy.js','exam-rules.js','archive.js','style.css','manifest.webmanifest','icon192.png','icon512.png','sample.zip'];
self.addEventListener('install',e=>e.waitUntil(caches.open(cache).then(c=>c.addAll(files)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k!==cache&&k.startsWith(scopePrefix)).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{if(e.request.method==='GET'&&new URL(e.request.url).origin===location.origin)e.respondWith(caches.open(cache).then(async c=>(await c.match(e.request))||fetch(e.request)))})
