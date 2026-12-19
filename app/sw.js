const scopePrefix='cbt-'+new URL(self.registration.scope).pathname+'-';
const cache=scopePrefix+'52';
const files=['./','index.html','identity.js','media.js','storage.js','binary-backup.js','transfer.js','learning.js','session.js?v=50','dashboard.js?v=50','library.js?v=50','scratchpad.js?v=51','vendor/complex.min.js','vendor/complex-LICENSE.txt','calculator.js?v=52','app.js?v=52','taxonomy.js','exam-rules.js','archive.js','style.css?v=52','learning.css','manifest.webmanifest','icon192.png','icon512.png','sample.zip'];
self.addEventListener('install',e=>e.waitUntil(caches.open(cache).then(c=>c.addAll(files.map(path=>new Request(path,{cache:'reload'})))).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k!==cache&&k.startsWith(scopePrefix)).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{if(e.request.method==='GET'&&new URL(e.request.url).origin===location.origin)e.respondWith(caches.open(cache).then(async c=>(await c.match(e.request))||fetch(e.request)))})
