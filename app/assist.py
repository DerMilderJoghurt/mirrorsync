"""Sprachsteuerung ueber Home Assistant Assist (seit 1.61.0).

MirrorSync erzeugt zwei YAML-Bloecke fuer Home Assistant:
1. custom_sentences/<sprache>/mirrorsync.yaml: Saetze wie „Starte die Sicherung Fotos“ oder „Wie geht es MirrorSync“,
   mit einer Liste aller Aufgaben (gesprochener Name -> Aufgaben-Kennung fuer MQTT).
2. intent_script fuer configuration.yaml: schickt den Befehl per mqtt.publish an MirrorSync und gibt eine Antwort.
Voraussetzung: MQTT ist eingerichtet und „Befehle aus Home Assistant annehmen“ ist an (Bereich „Aufgaben“).
Ohne YAML kann Assist auch die MirrorSync-Knöpfe direkt druecken, wenn sie fuer Assist freigegeben sind."""
import re

core = None

SENTENCES = {
    "de": {
        "run": ["(starte|start) [die] [Sicherung|Aufgabe] {ms_job}", "{ms_job} (starten|sichern)", "sichere {ms_job}"],
        "dry": ["[starte] [einen] Testlauf [für|von] {ms_job}"],
        "stop": ["(stoppe|stopp|beende|halte) [die] [Sicherung|Aufgabe] {ms_job} [an]"],
        "pause": ["pausiere [die] [Sicherung|Aufgabe] {ms_job}"],
        "resume": ["(setze [die] [Sicherung|Aufgabe] {ms_job} fort|{ms_job} fortsetzen)"],
        "status": ["wie (geht es|steht es um) MirrorSync", "(MirrorSync Status|Status von MirrorSync)", "läuft [gerade] eine Sicherung"],
        "read": ["(markiere|setze) [alle] MirrorSync[-]Meldungen [als] gelesen"],
        "speech": {"run": "Ich starte {{ slots.ms_job }}.", "dry": "Ich starte einen Testlauf für {{ slots.ms_job }}.",
                   "stop": "Ich stoppe {{ slots.ms_job }}.", "pause": "{{ slots.ms_job }} ist pausiert.",
                   "resume": "{{ slots.ms_job }} läuft wieder nach Zeitplan.", "read": "Alle Meldungen sind gelesen.",
                   "status": "Es laufen {{ states('sensor.mirrorsync_laufende_aufgaben') }} Aufgaben, "
                             "{{ states('sensor.mirrorsync_fehlgeschlagene_aufgaben') }} sind fehlgeschlagen und es gibt "
                             "{{ states('sensor.mirrorsync_ungelesene_meldungen') }} ungelesene Meldungen."},
    },
    "en": {
        "run": ["(start|run) [the] [backup|job] {ms_job}", "back up {ms_job}"],
        "dry": ["[start] [a] dry run [for|of] {ms_job}"],
        "stop": ["stop [the] [backup|job] {ms_job}"],
        "pause": ["pause [the] [backup|job] {ms_job}"],
        "resume": ["resume [the] [backup|job] {ms_job}"],
        "status": ["how is MirrorSync [doing]", "MirrorSync status", "is a backup running"],
        "read": ["mark [all] MirrorSync (messages|notifications) [as] read"],
        "speech": {"run": "Starting {{ slots.ms_job }}.", "dry": "Starting a dry run for {{ slots.ms_job }}.",
                   "stop": "Stopping {{ slots.ms_job }}.", "pause": "{{ slots.ms_job }} is paused.",
                   "resume": "{{ slots.ms_job }} is back on schedule.", "read": "All messages are marked as read.",
                   "status": "{{ states('sensor.mirrorsync_running_jobs') }} jobs are running, "
                             "{{ states('sensor.mirrorsync_failed_jobs') }} failed and there are "
                             "{{ states('sensor.mirrorsync_unread_messages') }} unread messages."},
    },
}
INTENTS = {"run": "MirrorSyncRun", "dry": "MirrorSyncDryRun", "stop": "MirrorSyncStop", "pause": "MirrorSyncPause",
           "resume": "MirrorSyncResume", "status": "MirrorSyncStatus", "read": "MirrorSyncReadAll"}


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _spoken(name):
    """Name so, dass man ihn sprechen kann (Pfeile und Sonderzeichen weg)."""
    n = re.sub(r"[→⇄>/\\_\-|:]+", " ", name)
    n = re.sub(r"[^\w\s.]", "", n, flags=re.U)
    return re.sub(r"\s+", " ", n).strip() or name


def config(lang="de", jobs=None, topic=None):
    lang = lang if lang in SENTENCES else "en"
    S = SENTENCES[lang]
    jobs = jobs if jobs is not None else core.load_jobs()
    b = topic or (core.load_settings().get("mqtt_topic") or "mirrorsync").strip("/")
    slug = core.mqttbridge._slug
    lines = ["# custom_sentences/" + lang + "/mirrorsync.yaml", f'language: "{lang}"', "intents:"]
    for key in ("run", "dry", "stop", "pause", "resume", "status", "read"):
        lines.append(f"  {INTENTS[key]}:")
        lines.append("    data:")
        lines.append("      - sentences:")
        for s in S[key]:
            lines.append(f"          - {_q(s)}")
    lines.append("lists:")
    lines.append("  ms_job:")
    lines.append("    values:")
    for jid, j in sorted(jobs.items(), key=lambda kv: kv[1].get("name", "").lower()):
        lines.append(f"      - in: {_q(_spoken(j.get('name', jid)))}")
        lines.append(f"        out: {_q(slug(jid))}")
    sentences = "\n".join(lines) + "\n"
    cmd = {"run": "run", "dry": "dry", "stop": "stop", "pause": "pause", "resume": "resume"}
    y = ["# configuration.yaml", "intent_script:"]
    for key in ("run", "dry", "stop", "pause", "resume"):
        y += [f"  {INTENTS[key]}:", "    action:", "      - action: mqtt.publish", "        data:",
              f'          topic: "{b}/job/{{{{ ms_job }}}}/set"', f'          payload: "{cmd[key]}"',
              "    speech:", f"      text: {_q(S['speech'][key])}"]
    y += [f"  {INTENTS['read']}:", "    action:", "      - action: mqtt.publish", "        data:",
          f'          topic: "{b}/bell/set"', '          payload: "read_all"', "    speech:", f"      text: {_q(S['speech']['read'])}"]
    y += [f"  {INTENTS['status']}:", "    speech:", f"      text: {_q(S['speech']['status'])}"]
    script = "\n".join(y) + "\n"
    return {"lang": lang, "sentences": sentences, "intent_script": script, "topic": b,
            "mqtt_ok": bool(core.load_settings().get("mqtt_enabled")), "commands_ok": bool(core.load_settings().get("mqtt_commands")),
            "jobs": len(jobs)}
