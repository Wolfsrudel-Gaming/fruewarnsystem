// Nur für den lokalen Browser-Test (anmeldung.e2e.js): Seite vom Frontend (3010),
// /fruelage/ws zum Backend (8010) — wie der Host-Nginx in Produktion.
const http = require('http');
const net = require('net');
const srv = http.createServer((req, res) => {
  const p = http.request({ host: '127.0.0.1', port: 3010, path: req.url, method: req.method, headers: req.headers }, (r) => {
    res.writeHead(r.statusCode, r.headers); r.pipe(res);
  });
  p.on('error', () => { res.writeHead(502); res.end(); });
  req.pipe(p);
});
srv.on('upgrade', (req, sock, head) => {
  const ziel = net.connect(8010, '127.0.0.1', () => {
    const pfad = req.url.replace(/^\/fruelage\/ws/, '/ws');
    let kopf = `${req.method} ${pfad} HTTP/1.1\r\n`;
    for (let i = 0; i < req.rawHeaders.length; i += 2) kopf += `${req.rawHeaders[i]}: ${req.rawHeaders[i + 1]}\r\n`;
    ziel.write(kopf + '\r\n'); ziel.write(head);
    ziel.pipe(sock); sock.pipe(ziel);
  });
  ziel.on('error', () => sock.destroy()); sock.on('error', () => ziel.destroy());
});
srv.listen(3020, '127.0.0.1', () => console.log('proxy 3020'));
