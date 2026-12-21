"""bcrypt-Hash fuer das Admin-Passwort erzeugen.

    docker exec -it fws-backend python -m app.werkzeuge.passwort

Den ausgegebenen Wert als FWS_ADMIN_PASSWORD_HASH in die .env eintragen und
FWS_ADMIN_PASSWORD entfernen. Das Passwort selbst steht dann nirgends mehr.

Achtung: In einer .env-Datei, die docker compose liest, muss jedes "$" im Hash
als "$$" geschrieben werden — sonst haelt compose es fuer eine Variable. Das
Werkzeug gibt beide Schreibweisen aus.
"""

import getpass
import sys

MIN_LAENGE = 12


def main() -> int:
    import bcrypt

    eins = getpass.getpass("Neues Admin-Passwort: ")
    if len(eins) < MIN_LAENGE:
        print(f"Zu kurz — mindestens {MIN_LAENGE} Zeichen.", file=sys.stderr)
        return 1
    if len(eins.encode()) > 72:
        print("Zu lang — bcrypt wertet hoechstens 72 Byte aus.", file=sys.stderr)
        return 1
    if getpass.getpass("Wiederholen: ") != eins:
        print("Stimmt nicht ueberein.", file=sys.stderr)
        return 1
    wert = bcrypt.hashpw(eins.encode(), bcrypt.gensalt(rounds=12)).decode()
    print()
    print("Fuer die .env (docker compose, $ verdoppelt):")
    print(f"  FWS_ADMIN_PASSWORD_HASH={wert.replace('$', '$$')}")
    print()
    print("Unveraendert (andere Umgebungen):")
    print(f"  {wert}")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
