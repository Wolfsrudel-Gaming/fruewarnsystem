// Browser-Test der Dashboard-Anmeldung (Audit 21.12.2026, Teil C).
//
// Braucht einen laufenden Stack im Modus FWS_AUTH_MODUS=pflicht mit dem
// Admin-Passwort aus FWS_E2E_PASSWORT, und Playwright:
//
//   FWS_E2E_BASE=http://127.0.0.1:3020/fruelage FWS_E2E_PASSWORT=… \
//     node e2e/anmeldung.e2e.js /tmp/bilder
//
// Die Seite muss die Live-Verbindung unter <BASE>/ws erreichen. Lokal geht
// das mit e2e/testproxy.js vor Frontend (3010) und Backend (8010).
//
// NIE gegen den Produktivserver laufen lassen: Der Test koppelt und sperrt
// Geräte und meldet sich mit Fehlversuchen an.
const { chromium } = require('playwright');
const BASE = process.env.FWS_E2E_BASE || 'http://127.0.0.1:3020/fruelage';
const PASSWORT = process.env.FWS_E2E_PASSWORT || 'test-passwort-lang-genug';
const BILD = process.argv[2] || '.';
const fehler = [];
function pruefe(name, ok, info = '') {
  console.log(`${ok ? '  OK  ' : '  FEHL'} ${name}${info ? ' — ' + info : ''}`);
  if (!ok) fehler.push(name);
}

(async () => {
  const browser = await chromium.launch();
  const opts = { viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 };

  // --- Admin ---
  const admin = await browser.newContext(opts);
  const a = await admin.newPage();
  const konsole = [];
  a.on('console', (m) => { if (m.type() === 'error') konsole.push(m.text()); });
  await a.goto(BASE, { waitUntil: 'networkidle' });
  pruefe('pflicht: Anmeldemaske statt Dashboard', await a.getByRole('form', { name: 'Anmeldung' }).isVisible());
  pruefe('pflicht: keine Lagedaten sichtbar', !(await a.getByText('Gesamtrisiko').isVisible()));
  await a.screenshot({ path: `${BILD}/1-anmeldung.png` });

  await a.fill('#fws-passwort', 'falsch');
  await a.getByRole('button', { name: 'Anmelden' }).click();
  // Nur im Formular suchen: Next.js hat eine eigene Region mit role=alert.
  const meldungA = a.getByRole('form', { name: 'Anmeldung' }).getByRole('alert');
  await meldungA.waitFor();
  pruefe('falsches Passwort: Meldung', (await meldungA.innerText()).includes('falsch'), await meldungA.innerText());

  await a.fill('#fws-passwort', PASSWORT);
  await a.getByRole('button', { name: 'Anmelden' }).click();
  await a.getByText('Gesamtrisiko').waitFor({ timeout: 15000 });
  pruefe('Admin angemeldet: Dashboard da', true);
  const badge = await a.getByTestId('angemeldet-als').innerText();
  pruefe('Kopfzeile zeigt Admin', badge.includes('Admin'), badge);
  await a.getByText('LIVE').waitFor({ timeout: 10000 }).catch(() => {});
  pruefe('Live-Verbindung angemeldet', await a.getByText('LIVE').isVisible());
  const speicher = await a.evaluate(() => ({
    s: !!sessionStorage.getItem('fws_token'), l: !!localStorage.getItem('fws_token'),
  }));
  pruefe('Admin-Sitzung nur im sessionStorage', speicher.s && !speicher.l, JSON.stringify(speicher));
  await a.waitForTimeout(1500);
  await a.screenshot({ path: `${BILD}/2-dashboard-admin.png` });

  // Code für ein Display erzeugen
  await a.getByRole('button', { name: /Zugänge/ }).click();
  await a.getByRole('dialog', { name: 'Zugänge' }).waitFor();
  await a.getByRole('button', { name: /^Lesen/ }).click();
  await a.getByPlaceholder(/Name \(optional\)/).fill('Display Fahrzeughalle');
  await a.getByRole('dialog', { name: 'Zugänge' }).getByRole('button', { name: 'Code erzeugen', exact: true }).click();
  const code = (await a.getByTestId('kopplungscode').innerText()).trim();
  pruefe('Kopplungscode erzeugt', /^[A-Z0-9]{4}-[A-Z0-9]{4}$/.test(code), code);
  await a.screenshot({ path: `${BILD}/3-zugaenge-code.png` });

  // --- Display ---
  const display = await browser.newContext(opts);
  const d = await display.newPage();
  await d.goto(BASE, { waitUntil: 'networkidle' });
  await d.getByRole('button', { name: 'Display koppeln' }).first().click();
  await d.fill('#fws-code', code.toLowerCase().replace('-', ' '));
  await d.fill('#fws-name', 'Display Fahrzeughalle');
  await d.getByRole('button', { name: 'Display koppeln' }).last().click();
  await d.getByText('Gesamtrisiko').waitFor({ timeout: 15000 });
  const dbadge = await d.getByTestId('angemeldet-als').innerText();
  pruefe('Display gekoppelt mit Rolle Lesen', dbadge.includes('Lesen'), dbadge);
  const dsp = await d.evaluate(() => ({
    s: !!sessionStorage.getItem('fws_token'), l: (localStorage.getItem('fws_token') || '').startsWith('fws_'),
  }));
  pruefe('Display-Token dauerhaft im localStorage', dsp.l && !dsp.s, JSON.stringify(dsp));
  pruefe('Display: kein Zugänge-Knopf', !(await d.getByRole('button', { name: /Zugänge/ }).isVisible()));
  pruefe('Display (Lesen): kein Quittieren-Knopf', !(await d.getByRole('button', { name: 'Quittieren' }).isVisible()));
  await d.getByText('LIVE').waitFor({ timeout: 10000 }).catch(() => {});
  pruefe('Display live verbunden', await d.getByText('LIVE').isVisible());

  // Neu laden: bleibt angemeldet
  await d.reload({ waitUntil: 'networkidle' });
  await d.getByText('Gesamtrisiko').waitFor({ timeout: 15000 });
  pruefe('Display bleibt nach Neuladen angemeldet', true);

  // Admin sperrt das Display
  await a.getByRole('button', { name: 'Geräte' }).click();
  const zeile = a.getByText('Display Fahrzeughalle', { exact: true });
  await zeile.waitFor();
  await a.screenshot({ path: `${BILD}/4-geraete.png` });
  a.once('dialog', (dlg) => dlg.accept());
  await a.getByRole('button', { name: 'Sperren' }).first().click();
  const st = a.getByRole('dialog', { name: 'Zugänge' }).getByRole('status');
  await st.waitFor();
  const meldung = await st.innerText();
  pruefe('Sperren meldet getrennte Live-Verbindung', meldung.includes('gesperrt') && meldung.includes('Live-Verbindung'), meldung);

  // Display fällt sofort (ohne Neuladen) auf die Anmeldung zurück
  await d.getByRole('form', { name: 'Anmeldung' }).waitFor({ timeout: 10000 }).catch(() => {});
  pruefe('gesperrtes Display landet sofort bei der Anmeldung', await d.getByRole('form', { name: 'Anmeldung' }).isVisible());
  pruefe('gesperrtes Token wurde verworfen', !(await d.evaluate(() => localStorage.getItem('fws_token'))));
  await d.screenshot({ path: `${BILD}/5-display-gesperrt.png` });

  // Protokoll
  await a.getByRole('button', { name: 'Protokoll' }).click();
  await a.getByText(/DELETE/).first().waitFor();
  pruefe('Protokoll zeigt das Sperren', await a.getByText('/api/auth/geraete/{geraet_id}').first().isVisible());
  await a.screenshot({ path: `${BILD}/6-protokoll.png` });
  await a.keyboard.press('Escape');

  // Abmelden
  await a.getByRole('button', { name: 'Abmelden' }).click();
  await a.getByRole('form', { name: 'Anmeldung' }).waitFor({ timeout: 10000 });
  pruefe('Abmelden führt zur Anmeldung', true);
  pruefe('nach Abmelden kein Token mehr', !(await a.evaluate(() => sessionStorage.getItem('fws_token') || localStorage.getItem('fws_token'))));

  // Erwartete 401 (falsches Passwort, Abweisung) aus der Konsole filtern
  const echte = konsole.filter((t) => !/401|Unauthorized/.test(t));
  pruefe('keine unerwarteten Konsolenfehler', echte.length === 0, echte.slice(0, 3).join(' | '));

  await browser.close();
  console.log('\nFEHLER:', fehler.length ? fehler : 'keine');
  process.exit(fehler.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
