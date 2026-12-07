// Einmal-Passwort für ein abgen-Konto, ausgeführt im laufenden app-Container
// (./install.sh app-reset abgen). Nutzt nur die Funktionen, die auch der
// Admin-Knopf "Passwort zurücksetzen" verwendet. Ausgabe nur am Terminal.
import fs from 'node:fs';
// Erst das Terminal öffnen, dann ändern: ohne Terminal bleibt alles, wie es ist.
const tty = fs.openSync('/dev/tty', 'w');
const say = (text) => fs.writeSync(tty, text);
const { createPostgresStorage } = await import('/app/apps/server/dist/repositories/postgres.js');
const { hashPassword } = await import('/app/apps/server/dist/auth/password.js');
const { oneTimePassword } = await import('/app/apps/server/dist/routes/users.js');
const email = (process.argv[1] || '').trim().toLowerCase();
const url = fs.readFileSync(process.env.DATABASE_URL_FILE || '/run/secrets/database_url', 'utf8').trim();
const storage = createPostgresStorage(url, '/app/data/assets');
let code = 0;
try {
  const user = email ? await storage.users.findUserByEmail(email) : null;
  if (!user) {
    say(email ? `Kein Konto ${email}. Vorhandene Konten:\n` : 'Vorhandene Konten:\n');
    for (const u of await storage.users.listUsers())
      say(`  ${u.role.padEnd(8)} ${u.active ? 'aktiv   ' : 'gesperrt'} ${u.email}  (${u.displayName})\n`);
    say('Nichts geändert.\n');
    code = email ? 2 : 0;
  } else {
    const password = oneTimePassword();
    await storage.users.setPassword(user.id, await hashPassword(password), true);
    await storage.users.deleteSessionsForUser(user.id);
    say(`\nEinmal-Passwort für ${user.email}: ${password}\n` +
        (user.active ? '' : 'Achtung: Das Konto ist gesperrt; ein Admin muss es erst wieder freigeben.\n') +
        'Beim Anmelden wird ein neues Passwort verlangt. Alle Sitzungen des Kontos sind beendet.\n\n');
  }
} finally {
  await storage.close();
}
process.exitCode = code;
