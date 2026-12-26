"""Smart preview di LightCraft per lo sviluppo dal telefono, per TUTTE le foto delle librerie del telefono.

La smart preview è una copia compatta della foto (~1,7 MB) che LightCraft tiene per la libreria: resta modificabile
anche senza l'originale. ViewerCraftStar la scarica quando apri «Modifica» e la sviluppa con lo stesso motore di
LightCraft, così il telefono vede esattamente ciò che vedrà il PC.

Per ogni libreria del telefono, nel processo in background (thread, LightCraft chiuso per i passi che toccano la
libreria):
  1. spostamento, una volta sola: le smart preview passano dalla cartella della libreria a quella di servizio,
     <cartella>/libraries/<libreria>/smart/<2 cifre>/<nome>.lcsp. PresetCraftAppLicator le copia (riprendendo da dove
     era rimasto, file per file in modo sicuro), poi dice a LightCraft di usare la cartella nuova
     (library.smartPreviewsLocation) e infine toglie le copie vecchie;
  2. pulizia: le smart preview di foto che non sono più nella libreria (cestino svuotato, CleanCraftNas) si cancellano,
     come le anteprime; LightCraft non lo fa da solo (provato il 25/11/2026). Il nome del file si calcola qui come in
     LightCraft (crates/engine/src/smart.rs: SipHash-1-3 a 128 bit della chiave di contenuto);
  3. creazione: le foto che non ce l'hanno la ricevono con library.smartPreviews {ids}, a gruppi (si può fermare tra
     un gruppo e l'altro).
Le foto nel cestino di LightCraft tengono la loro smart preview (si possono ripristinare) ma non se ne fanno di nuove.
"""
import datetime
import hashlib
import json
import os
import shutil
import struct
import threading
import time

from lightcraft import (BACKUPS_KEPT, DATA_DIR, DEFAULT_CLI, backup_library, backup_root, catalog_signature, is_cli,
                        library_open_reason, log, read_catalog, run_cli)

SMART_DIR = "smart"
LOOK_MARKER = "look-version"  # file di LightCraft nella cartella delle smart preview (smart.rs: LOOK_MARKER)
FORMAT = 1  # cambia se cambia il modo di lavorare: tutte le librerie si ricontrollano
BATCH = 50  # foto per giro di lightcraft-cli (~45 s): tra un giro e l'altro si può fermare
MAX_TRIES = 3
ORPHAN_MIN_AGE = 3600  # un file più giovane di così non si tocca (potrebbe essere di una foto appena importata)
_young = {}  # libreria -> smart preview orfane ancora troppo giovani per toglierle (vedi remove_orphans)
ORPHAN_MAX_SHARE = 0.5  # se risultassero orfane più di metà dei file, il calcolo dei nomi non torna: non si cancella
STATE = os.path.join(DATA_DIR, "watch", "smart-state.json")
STATUS = os.path.join(DATA_DIR, "watch", "smart-status.json")

_runner = None
_stop = threading.Event()


# ---------------------------------------------------------------- nome del file (come LightCraft)

_M = 0xFFFFFFFFFFFFFFFF
_K0, _K1 = 0x4C69_6768_7443_7261, 0x6674_2043_6F6E_7465  # chiavi di lightcraft_preview::Hasher128


def _rotl(x, b):
    return ((x << b) | (x >> (64 - b))) & _M


def _sipround(v0, v1, v2, v3):
    v0 = (v0 + v1) & _M
    v1 = _rotl(v1, 13) ^ v0
    v0 = _rotl(v0, 32)
    v2 = (v2 + v3) & _M
    v3 = _rotl(v3, 16) ^ v2
    v0 = (v0 + v3) & _M
    v3 = _rotl(v3, 21) ^ v0
    v2 = (v2 + v1) & _M
    v1 = _rotl(v1, 17) ^ v2
    v2 = _rotl(v2, 32)
    return v0, v1, v2, v3


def siphash13_128(data):
    """SipHash-1-3 a 128 bit (come la crate siphasher) con le chiavi di LightCraft: (h1, h2)."""
    v0 = _K0 ^ 0x736F6D6570736575
    v1 = _K1 ^ 0x646F72616E646F6D ^ 0xEE
    v2 = _K0 ^ 0x6C7967656E657261
    v3 = _K1 ^ 0x7465646279746573
    n = len(data)
    end = n - n % 8
    for i in range(0, end, 8):
        m = struct.unpack_from("<Q", data, i)[0]
        v3 ^= m
        v0, v1, v2, v3 = _sipround(v0, v1, v2, v3)
        v0 ^= m
    b = (n & 0xFF) << 56
    for j, c in enumerate(data[end:]):
        b |= c << (8 * j)
    v3 ^= b
    v0, v1, v2, v3 = _sipround(v0, v1, v2, v3)
    v0 ^= b
    v2 ^= 0xEE
    for _ in range(3):
        v0, v1, v2, v3 = _sipround(v0, v1, v2, v3)
    h1 = v0 ^ v1 ^ v2 ^ v3
    v1 ^= 0xDD
    for _ in range(3):
        v0, v1, v2, v3 = _sipround(v0, v1, v2, v3)
    return h1, v0 ^ v1 ^ v2 ^ v3


def content_key(photo):
    """lightcraft_engine::media::content_key: l'impronta del contenuto, altrimenti percorso e dimensione."""
    if photo.get("content_hash"):
        return photo["content_hash"]
    return f"file:{(photo.get('source') or {}).get('path')}:{photo.get('file_size')}"


def _hash_str(text):
    b = text.encode("utf-8")
    return struct.pack("<Q", len(b)) + b


def old_file_name(photo):
    """Il nome fino a LightCraft 0.23: solo l'impronta del contenuto."""
    h1, h2 = siphash13_128(_hash_str(content_key(photo)))
    return f"{(h2 << 64) | h1:032x}.lcsp"


ORF_DECODER = "orf-shared-sensor-v1"  # lightcraft_raw::ORF_DECODER_VERSION
FITTED = ("ARW", "NEF", "RW2", "RAF", "CR3", "CR2", "PEF", "SRW", "ORF", "RWL", "RAW")  # Photo::fitted_look


def decoder_key(photo):
    """lightcraft_engine::media::decoder_key: 0, tranne gli ORF e le foto a infrarosso."""
    fmt = str(photo.get("format") or "").upper()
    dev = photo.get("develop") or {}
    preview_only = photo.get("preview_only") is not None
    infrared = bool(dev.get("infrared")) and fmt in FITTED and not preview_only and \
        not str((dev.get("profile") or {}).get("id") or "").startswith("dcp:")
    if fmt != "ORF" and not infrared:
        return 0
    data = b""
    if fmt == "ORF":
        data += _hash_str(ORF_DECODER) + struct.pack("<Q", int(preview_only))
    if infrared:
        data += _hash_str("infrared")
    h1, h2 = siphash13_128(data)
    return (h1 ^ h2) | 1


def file_name(photo):
    """Il nome del file della smart preview di una foto (le copie virtuali condividono quella dell'originale). Da
    LightCraft 0.24 i raw hanno un nome che comprende anche il modo in cui sono stati decodificati."""
    if photo.get("kind") != "raw":
        return old_file_name(photo)
    data = _hash_str(content_key(photo)) + _hash_str("raw-proxy-v1") + \
        struct.pack("<QQ", int(photo.get("preview_only") is None), decoder_key(photo))
    h1, h2 = siphash13_128(data)
    return f"{(h2 << 64) | h1:032x}.lcsp"


def new_naming(lib):
    """True se la libreria è di LightCraft 0.24 o più recente (formato del catalogo 18 o più): i nomi nuovi."""
    try:
        with open(os.path.join(lib, "catalog.snap"), encoding="utf-8") as f:
            head = f.read(200)
        return int(head.split('"version":', 1)[1].split(",", 1)[0]) >= 18
    except (OSError, ValueError, IndexError):
        return False


def _rel(name):
    return os.path.join(name[:2], name)


def rel_path(photo, new=True):
    """Percorso dentro la cartella delle smart preview: <prime 2 cifre>/<nome>."""
    return _rel(file_name(photo) if new else old_file_name(photo))


# ---------------------------------------------------------------- utilità

def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if default is None else default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def enabled(settings):
    """Smart preview per il telefono (settings["phone"]["smart"], di base sì)."""
    return bool((settings.get("phone") or {}).get("smart", True))


def cleanup_enabled(settings):
    """Pulizia delle smart preview orfane (settings["phone"]["smart_cleanup"], di base sì)."""
    return bool((settings.get("phone") or {}).get("smart_cleanup", True))


def target_dir(folder, lib):
    import watcher
    return os.path.join(watcher.library_dir(folder, lib), SMART_DIR)


def same_dir(a, b):
    return os.path.normcase(os.path.normpath(a or "")) == os.path.normcase(os.path.normpath(b or ""))


def listing(folder):
    """{percorso relativo: (dimensione, data)} dei .lcsp in folder (anche nella disposizione vecchia, senza
    sottocartelle)."""
    out = {}
    if not os.path.isdir(folder):
        return out
    for d, _sub, files in os.walk(folder):
        for f in files:
            if f.endswith(".lcsp"):
                p = os.path.join(d, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                out[os.path.relpath(p, folder)] = (st.st_size, st.st_mtime)
    return out


def copy_durable(src, dest):
    """Copia sicura: file temporaneo scritto sul disco, poi il nome giusto."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".tmp"
    with open(src, "rb") as fi, open(tmp, "wb") as fo:
        shutil.copyfileobj(fi, fo, 4 << 20)
        fo.flush()
        os.fsync(fo.fileno())
    st = os.stat(src)
    os.utime(tmp, (st.st_atime, st.st_mtime))  # la data vera: la pulizia delle orfane guarda quanto sono vecchie
    os.replace(tmp, dest)


def cli_json(cli, lib, commands):
    """Risposte di lightcraft-cli (accetta errori: il chiamante guarda "ok")."""
    return run_cli(cli, lib, commands, check=False)


def location(cli, lib):
    """Dove la libreria tiene le smart preview: (percorso, personalizzato)."""
    r = cli_json(cli, lib, [("library.smartPreviewsLocation", {})])
    res = (r[0].get("result") or {}) if r and r[0].get("ok") else {}
    return res.get("path"), bool(res.get("custom"))


# ---------------------------------------------------------------- il lavoro in background

def stop():
    _stop.set()


def running():
    return bool(_runner and _runner.is_alive())


def signature(lib):
    return catalog_signature(lib) + [FORMAT]


def catalog_size(lib):
    """Dimensione di catalog.snap: per fare prima le librerie piccole (le modifiche lì non aspettano ore dietro le grandi)."""
    try:
        return os.path.getsize(os.path.join(lib, "catalog.snap"))
    except OSError:
        return 0


def maybe_start(settings):
    """Avvia il lavoro se una libreria del telefono è cambiata dall'ultima volta. True se l'ha avviato."""
    global _runner
    import watcher
    if running() or not enabled(settings):
        return False
    folder, libs = watcher.phone_settings(settings)
    cli = settings.get("cli") or DEFAULT_CLI
    if not folder or not libs or not is_cli(cli) or watcher.old_layout_folders(folder):
        return False
    state = load_json(STATE)
    todo = []
    for lib in libs:
        try:
            sig = signature(lib)
        except OSError:
            continue
        st = state.get(lib) or {}
        # orfane trovate ma ancora troppo giovani per toglierle: si ripassa quando lo sono abbastanza
        recheck = st.get("recheck") and time.time() >= st["recheck"]
        if (st.get("sig") == sig and same_dir(st.get("dir"), target_dir(folder, lib)) and not recheck) or library_open_reason(lib):
            continue
        todo.append((lib, sig))
    if not todo:
        return False
    todo.sort(key=lambda t: catalog_size(t[0]))  # prima le librerie piccole
    _stop.clear()
    _runner = threading.Thread(target=_work, args=(settings, folder, cli, todo), name="smart", daemon=True)
    _runner.start()
    return True


def _status(**values):
    try:
        save_json(STATUS, {"pid": os.getpid(), **values})
    except OSError:
        pass


def _work(settings, folder, cli, todo):
    try:
        for lib, sig in todo:
            if _stop.is_set():
                return
            name = os.path.basename(os.path.normpath(lib))
            try:
                done = _library(settings, folder, cli, lib, name)
            except Exception as e:  # noqa: BLE001 — una libreria che non si legge non ferma le altre
                log(f"smart ERROR {name}: {e!r}")
                done = False
            if done:
                state = load_json(STATE)
                st = state.setdefault(lib, {})
                st.update(sig=signature(lib), dir=target_dir(folder, lib),
                          checked=datetime.datetime.now().isoformat(timespec="seconds"))
                young = _young.pop(lib, 0)
                if young:
                    st["recheck"] = time.time() + ORPHAN_MIN_AGE + 60
                else:
                    st.pop("recheck", None)
                save_json(STATE, state)
    finally:
        _status(running=False)


def _library(settings, folder, cli, lib, name):
    """Sposta, pulisce e completa le smart preview di una libreria. True se è tutto fatto."""
    started = time.time()
    dest = target_dir(folder, lib)
    if not relocate(settings, cli, lib, name, dest, started):
        return False
    cat = read_catalog(lib)
    photos = [p for p in cat["photos"].values() if p.get("kind") in ("raw", "image")]
    files = listing(dest)
    if cleanup_enabled(settings):
        remove_orphans(name, dest, photos, files, lib)
        files = listing(dest)
    done = build_missing(cli, lib, name, dest, photos, files, started)
    if done and new_naming(lib) and cleanup_enabled(settings):
        # rifatte tutte con il nome nuovo: quelle col nome di prima non servono più
        remove_orphans(name, dest, photos, listing(dest), lib)
    return done


def relocate(settings, cli, lib, name, dest, started):
    """Le smart preview passano nella cartella di servizio (una volta sola). True se ora stanno lì."""
    if library_open_reason(lib):
        return False
    old, _custom = location(cli, lib)
    if not old:
        log(f"smart ERROR {name}: location not readable")
        return False
    if same_dir(old, dest):
        return True
    os.makedirs(dest, exist_ok=True)
    src = listing(old)
    have = listing(dest)
    todo = [rel for rel, (size, _t) in src.items() if (have.get(_sharded(rel)) or (None,))[0] != size]
    if todo:
        log(f"smart: {name}: copying {len(todo)} of {len(src)} smart previews to the service folder")
    for i, rel in enumerate(todo, 1):
        if _stop.is_set():
            return False
        try:
            copy_durable(os.path.join(old, rel), os.path.join(dest, _sharded(rel)))
        except OSError as e:
            log(f"smart ERROR {name}: copying {rel}: {e!r}")
            return False
        if i % 100 == 0 or i == len(todo):
            _status(running=True, library=name, phase="move", done=i, total=len(todo), started=started)
    if _stop.is_set() or library_open_reason(lib):
        return False
    # le ultime arrivate mentre si copiava (LightCraft aperto nel frattempo): un giro veloce prima di cambiare
    src = listing(old)
    have = listing(dest)
    for rel, (size, _t) in src.items():
        if (have.get(_sharded(rel)) or (None,))[0] != size:
            copy_durable(os.path.join(old, rel), os.path.join(dest, _sharded(rel)))
    # il segno di LightCraft con la versione con cui sono state fatte (senza, le ricontrollerebbe tutte)
    marker = os.path.join(old, LOOK_MARKER)
    if os.path.isfile(marker) and not os.path.isfile(os.path.join(dest, LOOK_MARKER)):
        copy_durable(marker, os.path.join(dest, LOOK_MARKER))
    # cambia un'impostazione della libreria: prima un backup, come per ogni modifica
    backup_library(lib, backup_root(lib, settings), settings.get("backups_kept", BACKUPS_KEPT))
    r = cli_json(cli, lib, [("library.smartPreviewsLocation", {"path": dest.replace("\\", "/"), "existing": "leave"})])
    res = (r[0].get("result") or {}) if r and r[0].get("ok") else {}
    if not same_dir(res.get("path"), dest):
        log(f"smart ERROR {name}: LightCraft did not take the new folder ({(r[0] if r else {}).get('error')})")
        return False
    # copiate e verificate: le vecchie si tolgono
    have = listing(dest)
    removed = 0
    for rel, (size, _t) in src.items():
        if (have.get(_sharded(rel)) or (None,))[0] == size:
            try:
                os.remove(os.path.join(old, rel))
                removed += 1
            except OSError:
                pass
    # avanzi di LightCraft (il segno della versione, file temporanei), poi le cartelle rimaste vuote
    for d, _sub, files in sorted(os.walk(old), key=lambda x: -len(x[0])):
        for f in files:
            if f == LOOK_MARKER or f.endswith(".tmp"):
                try:
                    os.remove(os.path.join(d, f))
                except OSError:
                    pass
        try:
            os.rmdir(d)
        except OSError:
            pass
    log(f"smart: {name}: smart previews now in the service folder ({len(have)} files, {removed} old copies removed)")
    return True


def _sharded(rel):
    """Percorso nella disposizione con sottocartelle (quelle vecchie senza sottocartella ci finiscono dentro)."""
    name = os.path.basename(rel)
    return os.path.join(name[:2], name)


def remove_orphans(name, dest, photos, files, lib=None):
    """Toglie le smart preview delle foto che non sono più nella libreria. Torna quante. Quelle ancora troppo giovani
    si contano in _young[lib]: la libreria si ricontrolla più tardi (prima restavano lì: il giro risultava finito,
    25/11/2026, 1.751 smart preview orfane rimaste dopo lo spostamento sul NAS)."""
    expected = {rel_path(p) for p in photos}
    # il nome di prima della 0.24 vale finché la foto non ha la smart preview nuova: il telefono intanto usa quella
    expected |= {rel_path(p, new=False) for p in photos if rel_path(p) not in files}
    replaced = {rel_path(p, new=False) for p in photos if rel_path(p) in files} - expected
    now = time.time()
    orphans = [rel for rel, (_s, mtime) in files.items() if rel not in expected and now - mtime > ORPHAN_MIN_AGE]
    if lib is not None:
        _young[lib] = sum(1 for rel, (_s, mtime) in files.items() if rel not in expected and now - mtime <= ORPHAN_MIN_AGE)
    if not orphans:
        return 0
    matched = sum(1 for rel in files if rel in expected)
    unknown = sum(1 for rel in orphans if rel not in replaced)  # le sostituite si riconoscono: non sono un dubbio
    if unknown > ORPHAN_MAX_SHARE * len(files) or not matched:
        log(f"smart: {name}: {len(orphans)} of {len(files)} smart previews look unused: too many, nothing removed "
            "(file naming may have changed in LightCraft)")
        return 0
    removed = 0
    for rel in orphans:
        try:
            os.remove(os.path.join(dest, rel))
            removed += 1
        except OSError:
            pass
    log(f"smart: {name}: {removed} smart previews no longer used removed ({len(orphans) - unknown} replaced by a new one)")
    return removed


def refusals(result):
    """Le foto rifiutate da library.smartPreviews: {id: motivo}. LightCraft le dà come [id, motivo]; si accettano anche
    il solo id e {"id", "error"}. Una voce che non si capisce non ferma le altre (26/12/2026: int() su una lista faceva
    ripartire il lavoro a ogni controllo)."""
    out = {}
    for x in (result or {}).get("failed") or []:
        if isinstance(x, dict):
            pid, why = x.get("id"), x.get("error") or x.get("reason")
        elif isinstance(x, (list, tuple)):
            pid, why = (x[0] if x else None), (x[1] if len(x) > 1 else None)
        else:
            pid, why = x, None
        try:
            out[int(pid)] = str(why or "no reason given")
        except (TypeError, ValueError):
            log(f"smart: refusal not understood: {str(x)[:200]}")
    return out


def source_signature(photo):
    """Cambia se la foto si ricarica dal disco («Reload from Disk»): una foto rifiutata allora si riprova."""
    data = [photo.get(k) for k in ("source", "file_size", "width", "height", "content_hash", "as_shot_wb", "meta")]
    return hashlib.md5(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def build_missing(cli, lib, name, dest, photos, files, started):
    """Crea le smart preview che mancano (foto non nel cestino), a gruppi. True se non manca niente."""
    state = load_json(STATE)
    # {id: [firma del file, tentativi]}; i soli numeri di prima della 1.38.1 si ignorano: si riparte da zero
    failed = {int(k): v for k, v in ((state.get(lib) or {}).get("failed") or {}).items() if isinstance(v, list)}
    seen, todo = set(), []
    new = new_naming(lib)
    for p in photos:
        rel = rel_path(p, new)
        if p.get("deleted") or rel in files or rel in seen:
            continue
        tries = failed.get(int(p["id"]))
        if tries and tries[1] >= MAX_TRIES and tries[0] == source_signature(p):
            continue
        seen.add(rel)  # le copie virtuali condividono la smart preview dell'originale: una sola
        todo.append(p)
    if not todo:
        return True
    todo.sort(key=lambda p: p.get("captured") or "", reverse=True)  # prima le più recenti
    log(f"smart: {name}: {len(todo)} smart previews to build")
    done = refused = 0
    for i in range(0, len(todo), BATCH):
        if _stop.is_set() or library_open_reason(lib):
            break
        batch = todo[i:i + BATCH]
        _status(running=True, library=name, phase="build", done=done, total=len(todo), started=started)
        r = cli_json(cli, lib, [("library.smartPreviews", {"ids": [int(p["id"]) for p in batch]})])
        if not r or not r[0].get("ok"):
            log(f"smart ERROR {name}: {(r[0] if r else {}).get('error') or 'no reply'}")
            break
        bad = refusals(r[0].get("result"))
        for p in batch:
            pid = int(p["id"])
            if pid not in bad:
                failed.pop(pid, None)
                continue
            refused += 1
            sig = source_signature(p)
            old = failed.get(pid)
            failed[pid] = [sig, (old[1] if old and old[0] == sig else 0) + 1]
            log(f"smart: {name}: {p.get('file_name') or pid} refused by LightCraft "
                f"(try {failed[pid][1]} of {MAX_TRIES}): {bad[pid]}")
        done += len(batch)
    st = load_json(STATE)
    st.setdefault(lib, {})["failed"] = {str(k): v for k, v in failed.items()}
    save_json(STATE, st)
    log(f"smart: {name}: {done - refused} smart previews built"
        + (f", {refused} refused" if refused else "") + (" (stopped)" if done < len(todo) else ""))
    return done >= len(todo)
