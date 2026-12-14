#!/usr/bin/env python3
"""Bookkeeping engine for the solo DM.

Everything that has a right answer (dice, HP, slots, resources, conditions,
initiative, rests, rules text) goes through this script so the DM never has
to hold numbers in its head. State lives in campaigns/<name>/ as JSON.

Usage (run from the repo root):
  python3 scripts/dm.py use <campaign>            create/select a campaign
  python3 scripts/dm.py roll 1d20+5 [--adv|--dis] [--label "Goblin attack"]
  python3 scripts/dm.py lookup <name> [--file monsters] [--all]
  python3 scripts/dm.py char new <name>           blank sheet to fill in
  python3 scripts/dm.py char show <name>
  python3 scripts/dm.py char set <name> <path> <value>   e.g. abilities.str 16
  python3 scripts/dm.py char hp <name> -7 | +5 | temp 5
  python3 scripts/dm.py char slot <name> use|restore <level>
  python3 scripts/dm.py char res <name> use|restore "<resource>" [n]
  python3 scripts/dm.py char cond <name> add|remove <condition>
  python3 scripts/dm.py char conc <name> "<spell>" | none
  python3 scripts/dm.py char item <name> add|remove "<item>" [qty]
  python3 scripts/dm.py char gold <name> +15 | -3   (gp; decimals ok)
  python3 scripts/dm.py char xp <name> +50
  python3 scripts/dm.py char hd <name> <n>        spend hit dice on a short rest
  python3 scripts/dm.py char save <name> death <d20 result>
  python3 scripts/dm.py combat start
  python3 scripts/dm.py combat pc <name> <initiative total>
  python3 scripts/dm.py combat monster "<SRD name>" [--count 3] [--label Goblin]
  python3 scripts/dm.py combat add <label> --hp N --ac N --dex N   (homebrew foe)
  python3 scripts/dm.py combat dmg <label> N  |  heal <label> N
  python3 scripts/dm.py combat cond <label> add|remove <condition>
  python3 scripts/dm.py combat next | status | end
  python3 scripts/dm.py rest short|long
  python3 scripts/dm.py status
"""
import json
import os
import re
import secrets
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAMPAIGNS = ROOT / "campaigns"
SRD = ROOT / "dnd-5e-srd" / "markdown"
ACTIVE_FILE = CAMPAIGNS / ".active"

ABILITIES = ["str", "dex", "con", "int", "wis", "cha"]
CONDITIONS = ["blinded", "charmed", "deafened", "exhaustion", "frightened",
              "grappled", "incapacitated", "invisible", "paralyzed",
              "petrified", "poisoned", "prone", "restrained", "stunned",
              "unconscious"]


def die(msg):
    print(f"ERROR: {msg}")
    sys.exit(1)


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def mod(score):
    return (int(score) - 10) // 2


def fmt_mod(n):
    return f"+{n}" if n >= 0 else str(n)


# ---------------------------------------------------------------- campaign

def campaign_dir():
    if not ACTIVE_FILE.exists():
        die("No active campaign. Run: python3 scripts/dm.py use <name>")
    d = CAMPAIGNS / ACTIVE_FILE.read_text().strip()
    if not d.exists():
        die(f"Active campaign folder missing: {d}")
    return d


def load(path, default):
    if path.exists():
        return json.loads(path.read_text())
    return default


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def log_event(text):
    d = campaign_dir()
    with open(d / "log.txt", "a") as f:
        f.write(f"[{datetime.now():%Y-%m-%d %H:%M}] {text}\n")


def cmd_use(args):
    if not args:
        die("use <campaign-name>")
    name = slug(" ".join(args))
    d = CAMPAIGNS / name
    new = not d.exists()
    (d / "characters").mkdir(parents=True, exist_ok=True)
    if not (d / "state.md").exists():
        (d / "state.md").write_text(
            f"# Campaign: {' '.join(args)}\n\n"
            "## Session\n- Session: 1\n- In-game date/time: \n\n"
            "## Current situation\n\n"
            "## Party location\n\n"
            "## Active quests & threads\n\n"
            "## NPCs met (name — who they are — attitude — what they know/promised)\n\n"
            "## House rules & dice preference\n\n"
            "## Secrets the DM knows (players have not discovered)\n\n"
            "## Timeline of what has happened\n"
        )
    ACTIVE_FILE.parent.mkdir(parents=True, exist_ok=True)
    ACTIVE_FILE.write_text(name)
    print(f"{'Created' if new else 'Loaded'} campaign '{name}' at {d.relative_to(ROOT)}")
    chars = sorted(p.stem for p in (d / "characters").glob("*.json"))
    print("Characters:", ", ".join(chars) if chars else "(none yet)")


# ---------------------------------------------------------------- dice

DICE_RE = re.compile(r"([+-]?)\s*(\d*)d(\d+)(?:(kh|kl)(\d+))?|([+-]?)\s*(\d+)")


def roll_expr(expr):
    """Roll an expression like 2d6+3, 4d6kh3, 1d8+1d6+2. Returns (total, detail)."""
    expr = expr.replace(" ", "").lower()
    if not expr or not re.fullmatch(r"([+-]?(\d*d\d+((kh|kl)\d+)?|\d+))+", expr):
        die(f"Can't parse dice expression '{expr}'")
    total, parts = 0, []
    for m in DICE_RE.finditer(expr):
        if m.group(3):
            sign = -1 if m.group(1) == "-" else 1
            n = int(m.group(2) or 1)
            sides = int(m.group(3))
            if n > 100 or sides > 1000:
                die("Too many dice")
            rolls = [secrets.randbelow(sides) + 1 for _ in range(n)]
            kept = rolls
            if m.group(4):
                k = int(m.group(5))
                kept = sorted(rolls, reverse=(m.group(4) == "kh"))[:k]
            sub = sum(kept)
            total += sign * sub
            shown = f"{n}d{sides}{m.group(4) or ''}{m.group(5) or ''}{rolls}"
            parts.append(("-" if sign < 0 else "+") + shown)
        else:
            sign = -1 if m.group(6) == "-" else 1
            v = int(m.group(7))
            total += sign * v
            parts.append(("-" if sign < 0 else "+") + str(v))
    detail = " ".join(parts).lstrip("+")
    return total, detail


def d20(modifier=0, adv=False, dis=False):
    a = secrets.randbelow(20) + 1
    if adv == dis:
        return a, a + modifier, f"d20[{a}]{fmt_mod(modifier)}"
    b = secrets.randbelow(20) + 1
    nat = max(a, b) if adv else min(a, b)
    tag = "adv" if adv else "dis"
    return nat, nat + modifier, f"d20 {tag}[{a},{b}]→{nat}{fmt_mod(modifier)}"


def cmd_roll(args):
    adv = "--adv" in args
    dis = "--dis" in args
    label = ""
    if "--label" in args:
        i = args.index("--label")
        label = args[i + 1] if i + 1 < len(args) else ""
        args = args[:i] + args[i + 2:]
    expr = "".join(a for a in args if not a.startswith("--"))
    m = re.fullmatch(r"1?d20([+-]\d+)?", expr.replace(" ", ""))
    if m and (adv or dis):
        nat, total, detail = d20(int(m.group(1) or 0), adv, dis)
    else:
        total, detail = roll_expr(expr)
        nat = None
        m2 = re.fullmatch(r"1?d20\[(\d+)\].*", detail)
        if m2:
            nat = int(m2.group(1))
    note = ""
    if nat == 20:
        note = "  NATURAL 20"
    elif nat == 1:
        note = "  NATURAL 1"
    line = f"{label + ': ' if label else ''}{detail} = {total}{note}"
    print(line)
    if ACTIVE_FILE.exists():
        log_event("ROLL " + line)


# ---------------------------------------------------------------- lookup

FILE_HINTS = {
    "races": "01", "classes": "02", "class": "02", "levels": "03",
    "equipment": "04", "items": "04", "feats": "05", "mechanics": "06",
    "combat": "07", "spells": "08", "spell": "08", "running": "09",
    "magic": "10", "monsters": "11", "monster": "11", "conditions": "12",
    "gods": "13", "planes": "14", "creatures": "15", "beasts": "15",
    "npcs": "16",
}


def srd_sections(files):
    for f in files:
        lines = f.read_text().splitlines()
        heads = [(i, len(m.group(1)), m.group(2).strip())
                 for i, l in enumerate(lines)
                 if (m := re.match(r"^(#{1,6})\s+(.*)$", l))]
        for idx, (i, lvl, title) in enumerate(heads):
            end = len(lines)
            for j, l2, _ in heads[idx + 1:]:
                if l2 <= lvl:
                    end = j
                    break
            yield f, title, "\n".join(lines[i:end]).strip()


def srd_files(hint=None):
    files = sorted(SRD.glob("*.md"))
    if hint:
        pre = FILE_HINTS.get(hint.lower(), hint)
        files = [f for f in files if f.name.startswith(pre) or pre.lower() in f.name.lower()]
    return files


def find_section(query, hint=None):
    q = query.lower().strip()
    exact, partial = [], []
    for f, title, body in srd_sections(srd_files(hint)):
        t = title.lower().strip("* ")
        if t == q:
            exact.append((f, title, body))
        elif q in t:
            partial.append((f, title, body))
    return exact, partial


def cmd_lookup(args):
    hint = None
    if "--file" in args:
        i = args.index("--file")
        hint = args[i + 1]
        args = args[:i] + args[i + 2:]
    show_all = "--all" in args
    args = [a for a in args if a != "--all"]
    query = " ".join(args)
    if not query:
        die("lookup <name>")
    exact, partial = find_section(query, hint)
    hits = exact or partial
    if not hits:
        # fall back to full-text search so rules buried in paragraphs are found
        found = []
        for f in srd_files(hint):
            for n, line in enumerate(f.read_text().splitlines(), 1):
                if query.lower() in line.lower():
                    found.append(f"{f.name}:{n}: {line.strip()[:160]}")
        if not found:
            print(f"Nothing in the SRD matches '{query}'. It may not be SRD content.")
        else:
            print(f"No heading named '{query}'. Text matches:")
            print("\n".join(found[:25]))
            if len(found) > 25:
                print(f"... {len(found) - 25} more")
        return
    for f, title, body in (hits if show_all else hits[:1]):
        print(f"=== {title}  ({f.name}) ===")
        out = body.splitlines()
        print("\n".join(out[:150]))
        if len(out) > 150:
            print(f"... ({len(out) - 150} more lines; read {f.name} directly)")
        print()
    if not show_all and len(hits) > 1:
        print("Other matches:", "; ".join(f"{t} ({f.name})" for f, t, _ in hits[1:12]))


# ---------------------------------------------------------------- characters

def char_template(name):
    return {
        "name": name, "player": "", "race": "", "class": "", "subclass": "",
        "level": 1, "background": "", "alignment": "", "xp": 0,
        "abilities": {a: 10 for a in ABILITIES},
        "proficiency_bonus": 2,
        "saving_throws": [], "skills": [], "expertise": [],
        "other_proficiencies": [], "languages": [],
        "ac": 10, "ac_note": "", "speed": 30,
        "hp": {"max": 0, "current": 0, "temp": 0},
        "hit_dice": {"die": "d8", "max": 1, "remaining": 1},
        "death_saves": {"successes": 0, "failures": 0},
        "spellcasting": {"ability": "", "save_dc": 0, "attack": 0,
                         "slots": {}, "pact_magic": False,
                         "known_or_prepared": [], "cantrips": []},
        "concentration": None,
        "resources": {},
        "conditions": [], "exhaustion": 0,
        "attacks": [],
        "features": [],
        "inventory": [], "gold": 0.0,
        "notes": "",
    }


def char_path(name):
    d = campaign_dir() / "characters"
    p = d / f"{slug(name)}.json"
    if p.exists():
        return p
    matches = [q for q in d.glob("*.json") if slug(name) in q.stem]
    if len(matches) == 1:
        return matches[0]
    die(f"No character '{name}'. Have: {', '.join(q.stem for q in d.glob('*.json')) or 'none'}")


def load_char(name):
    p = char_path(name)
    return p, json.loads(p.read_text())


def save_char(p, c):
    save(p, c)
    p.with_suffix(".md").write_text(render_char(c))


SKILL_ABILITY = {
    "acrobatics": "dex", "animal handling": "wis", "arcana": "int",
    "athletics": "str", "deception": "cha", "history": "int",
    "insight": "wis", "intimidation": "cha", "investigation": "int",
    "medicine": "wis", "nature": "int", "perception": "wis",
    "performance": "cha", "persuasion": "cha", "religion": "int",
    "sleight of hand": "dex", "stealth": "dex", "survival": "wis",
}


def render_char(c):
    a = c["abilities"]
    pb = c["proficiency_bonus"]
    hp = c["hp"]
    L = [f"# {c['name']}",
         f"*Level {c['level']} " + " ".join(x for x in (c['race'], c['class']) if x)
         + (f" ({c['subclass']})" if c.get("subclass") else "")
         + (f" — {c['background']}" if c.get("background") else "") + "*", "",
         f"**HP** {hp['current']}/{hp['max']}" + (f" (+{hp['temp']} temp)" if hp["temp"] else "")
         + f" | **AC** {c['ac']}" + (f" ({c['ac_note']})" if c.get("ac_note") else "")
         + f" | **Speed** {c['speed']} ft | **Prof** +{pb} | **XP** {c['xp']}",
         f"**Hit dice** {c['hit_dice']['remaining']}/{c['hit_dice']['max']}{c['hit_dice']['die']}"
         + f" | **Initiative** {fmt_mod(mod(a['dex']))}"
         + f" | **Passive Perception** {10 + skill_bonus(c, 'perception')}", "",
         "| " + " | ".join(x.upper() for x in ABILITIES) + " |",
         "|" + "---|" * 6,
         "| " + " | ".join(f"{a[x]} ({fmt_mod(mod(a[x]))})" for x in ABILITIES) + " |", ""]
    saves = ", ".join(f"{x.upper()} {fmt_mod(mod(a[x]) + (pb if x in c['saving_throws'] else 0))}"
                      for x in ABILITIES)
    L.append(f"**Saves** {saves}")
    sk = ", ".join(f"{s.title()} {fmt_mod(skill_bonus(c, s))}" for s in c["skills"])
    L.append(f"**Proficient skills** {sk or '—'}")
    if c.get("languages"):
        L.append(f"**Languages** {', '.join(c['languages'])}")
    if c.get("other_proficiencies"):
        L.append(f"**Other proficiencies** {', '.join(c['other_proficiencies'])}")
    if c["conditions"] or c.get("exhaustion"):
        conds = list(c["conditions"]) + ([f"exhaustion {c['exhaustion']}"] if c.get("exhaustion") else [])
        L.append(f"**Conditions** {', '.join(conds)}")
    if c.get("concentration"):
        L.append(f"**Concentrating on** {c['concentration']}")
    if hp["current"] == 0:
        ds = c["death_saves"]
        L.append(f"**DYING** — death saves: {ds['successes']} successes, {ds['failures']} failures")
    if c["attacks"]:
        L += ["", "## Attacks"]
        for atk in c["attacks"]:
            L.append(f"- {atk}")
    sc = c["spellcasting"]
    if sc.get("ability"):
        L += ["", "## Spellcasting",
              f"Ability {sc['ability'].upper()} | Save DC {sc['save_dc']} | Attack {fmt_mod(sc['attack'])}"]
        if sc["slots"]:
            L.append("Slots: " + ", ".join(f"L{k} {v['remaining']}/{v['max']}"
                                           for k, v in sorted(sc["slots"].items())))
        if sc["cantrips"]:
            L.append("Cantrips: " + ", ".join(sc["cantrips"]))
        if sc["known_or_prepared"]:
            L.append("Spells: " + ", ".join(sc["known_or_prepared"]))
    if c["resources"]:
        L += ["", "## Limited resources"]
        for k, v in c["resources"].items():
            L.append(f"- {k}: {v['remaining']}/{v['max']} (recharges on {v['recharge']} rest)")
    if c["features"]:
        L += ["", "## Features & traits"] + [f"- {f}" for f in c["features"]]
    L += ["", "## Inventory", f"Gold: {c['gold']:g} gp"]
    L += [f"- {i['name']}" + (f" x{i['qty']}" if i.get("qty", 1) != 1 else "") for i in c["inventory"]]
    if c.get("notes"):
        L += ["", "## Notes", c["notes"]]
    return "\n".join(L) + "\n"


def skill_bonus(c, skill):
    s = skill.lower()
    ab = SKILL_ABILITY.get(s, "wis")
    b = mod(c["abilities"][ab])
    if s in [x.lower() for x in c["skills"]]:
        b += c["proficiency_bonus"]
    if s in [x.lower() for x in c.get("expertise", [])]:
        b += c["proficiency_bonus"]
    return b


def parse_value(v):
    try:
        return json.loads(v)
    except (json.JSONDecodeError, ValueError):
        return v


def apply_damage(c, amount):
    """Damage a PC. Returns list of message lines."""
    msgs = []
    hp = c["hp"]
    if hp["temp"]:
        absorbed = min(hp["temp"], amount)
        hp["temp"] -= absorbed
        amount -= absorbed
        if absorbed:
            msgs.append(f"{absorbed} absorbed by temp HP")
    was_zero = hp["current"] == 0
    overflow = amount - hp["current"]
    hp["current"] = max(0, hp["current"] - amount)
    if c.get("concentration") and amount > 0 and hp["current"] > 0:
        msgs.append(f"CONCENTRATION CHECK on {c['concentration']}: CON save DC {max(10, amount // 2)}")
    if was_zero and amount > 0:
        c["death_saves"]["failures"] += 1
        msgs.append("Damage while at 0 HP: +1 death save failure (2 if it was a critical hit — use 'char save <name> fail')")
        if c["death_saves"]["failures"] >= 3:
            msgs.append(f"{c['name']} HAS DIED (3 death save failures).")
    elif hp["current"] == 0:
        if overflow >= hp["max"]:
            msgs.append(f"MASSIVE DAMAGE: remaining {overflow} ≥ max HP {hp['max']}. {c['name']} DIES INSTANTLY.")
        else:
            if "unconscious" not in c["conditions"]:
                c["conditions"].append("unconscious")
            if c.get("concentration"):
                msgs.append(f"Concentration on {c['concentration']} ends (unconscious).")
                c["concentration"] = None
            msgs.append(f"{c['name']} DROPS TO 0 HP — unconscious, making death saves.")
    return msgs


def apply_heal(c, amount):
    hp = c["hp"]
    was_zero = hp["current"] == 0
    hp["current"] = min(hp["max"], hp["current"] + amount)
    if was_zero and hp["current"] > 0:
        c["death_saves"] = {"successes": 0, "failures": 0}
        if "unconscious" in c["conditions"]:
            c["conditions"].remove("unconscious")
        return [f"{c['name']} regains consciousness."]
    return []


def cmd_char(args):
    if len(args) < 2 and not (args and args[0] == "list"):
        die("char <subcommand> <name> ...")
    sub = args[0]
    if sub == "list":
        for p in sorted((campaign_dir() / "characters").glob("*.json")):
            c = json.loads(p.read_text())
            print(f"{c['name']}: L{c['level']} {c['race']} {c['class']} HP {c['hp']['current']}/{c['hp']['max']}")
        return
    name = args[1]
    rest = args[2:]
    if sub == "new":
        p = campaign_dir() / "characters" / f"{slug(name)}.json"
        if p.exists():
            die(f"{p.name} already exists")
        save_char(p, char_template(name))
        print(f"Created {p.relative_to(ROOT)}. Fill it in (edit the JSON or use 'char set').")
        return
    p, c = load_char(name)
    out = []
    if sub == "show":
        print(render_char(c))
        return
    elif sub == "set":
        if len(rest) < 2:
            die("char set <name> <path> <value>")
        path, val = rest[0].split("."), parse_value(" ".join(rest[1:]))
        obj = c
        for k in path[:-1]:
            obj = obj.setdefault(k, {})
        obj[path[-1]] = val
        out.append(f"{c['name']}: {rest[0]} = {val!r}")
    elif sub == "hp":
        if not rest:
            die("char hp <name> -7|+5|temp N|max N")
        if rest[0] == "temp":
            n = int(rest[1])
            c["hp"]["temp"] = max(c["hp"]["temp"], n)
            out.append(f"Temp HP now {c['hp']['temp']} (temp HP doesn't stack; kept the higher)")
        elif rest[0] == "max":
            c["hp"]["max"] = int(rest[1])
            c["hp"]["current"] = min(c["hp"]["current"], c["hp"]["max"])
        else:
            n = int(rest[0])
            out += apply_damage(c, -n) if n < 0 else apply_heal(c, n)
        out.insert(0, f"{c['name']} HP {c['hp']['current']}/{c['hp']['max']}"
                   + (f" (+{c['hp']['temp']} temp)" if c["hp"]["temp"] else ""))
    elif sub == "slot":
        action, lvl = rest[0], str(rest[1])
        slots = c["spellcasting"]["slots"]
        if lvl not in slots:
            die(f"No level {lvl} slots. Has: {list(slots) or 'none'}")
        s = slots[lvl]
        if action == "use":
            if s["remaining"] <= 0:
                die(f"NO LEVEL {lvl} SLOTS LEFT. Can't cast at that level. Remaining: "
                    + ", ".join(f"L{k} {v['remaining']}" for k, v in sorted(slots.items())))
            s["remaining"] -= 1
        else:
            s["remaining"] = min(s["max"], s["remaining"] + 1)
        out.append(f"Level {lvl} slots: {s['remaining']}/{s['max']}")
    elif sub == "res":
        action, rname = rest[0], rest[1]
        n = int(rest[2]) if len(rest) > 2 else 1
        key = next((k for k in c["resources"] if k.lower() == rname.lower()), None)
        if key is None:
            die(f"No resource '{rname}'. Has: {list(c['resources']) or 'none'}")
        r = c["resources"][key]
        if action == "use":
            if r["remaining"] < n:
                die(f"NOT ENOUGH {key}: {r['remaining']}/{r['max']} left")
            r["remaining"] -= n
        else:
            r["remaining"] = min(r["max"], r["remaining"] + n)
        out.append(f"{key}: {r['remaining']}/{r['max']}")
    elif sub == "cond":
        action, cond = rest[0], " ".join(rest[1:]).lower()
        if cond.startswith("exhaustion"):
            c["exhaustion"] = max(0, min(6, c.get("exhaustion", 0) + (1 if action == "add" else -1)))
            out.append(f"Exhaustion level {c['exhaustion']}")
            if c["exhaustion"] >= 6:
                out.append(f"{c['name']} DIES from exhaustion level 6.")
        elif action == "add":
            if cond not in CONDITIONS:
                out.append(f"(note: '{cond}' isn't an SRD condition — tracked anyway)")
            if cond not in c["conditions"]:
                c["conditions"].append(cond)
            if cond in ("incapacitated", "paralyzed", "petrified", "stunned", "unconscious") and c.get("concentration"):
                out.append(f"Concentration on {c['concentration']} ends ({cond}).")
                c["concentration"] = None
        else:
            c["conditions"] = [x for x in c["conditions"] if x != cond]
        out.append(f"Conditions: {', '.join(c['conditions']) or 'none'}")
        if cond in CONDITIONS:
            _, body = next(((t, b) for _, t, b in srd_sections(srd_files("12")) if t.lower() == cond), (None, ""))
            if body and action == "add":
                out.append(body)
    elif sub == "conc":
        spell = " ".join(rest)
        old = c.get("concentration")
        c["concentration"] = None if spell.lower() in ("none", "") else spell
        if old and c["concentration"]:
            out.append(f"Concentration on {old} ENDS (can only concentrate on one spell).")
        out.append(f"Concentrating on: {c['concentration'] or 'nothing'}")
    elif sub == "item":
        action, iname = rest[0], rest[1]
        qty = int(rest[2]) if len(rest) > 2 else 1
        inv = c["inventory"]
        it = next((i for i in inv if i["name"].lower() == iname.lower()), None)
        if action == "add":
            if it:
                it["qty"] = it.get("qty", 1) + qty
            else:
                inv.append({"name": iname, "qty": qty})
        else:
            if not it:
                die(f"{c['name']} doesn't have '{iname}'")
            it["qty"] = it.get("qty", 1) - qty
            if it["qty"] < 0:
                die(f"Only had {it['qty'] + qty} {iname}")
            if it["qty"] == 0:
                inv.remove(it)
        out.append(f"Inventory: " + ", ".join(f"{i['name']} x{i.get('qty', 1)}" for i in inv))
    elif sub == "gold":
        n = float(rest[0])
        if c["gold"] + n < 0:
            die(f"Not enough gold: has {c['gold']:g} gp, needs {-n:g}")
        c["gold"] = round(c["gold"] + n, 2)
        out.append(f"Gold: {c['gold']:g} gp")
    elif sub == "xp":
        c["xp"] += int(rest[0])
        thresholds = [0, 300, 900, 2700, 6500, 14000, 23000, 34000, 48000, 64000,
                      85000, 100000, 120000, 140000, 165000, 195000, 225000, 265000, 305000, 355000]
        lvl = sum(1 for t in thresholds if c["xp"] >= t)
        out.append(f"XP: {c['xp']}")
        if lvl > c["level"]:
            out.append(f"LEVEL UP AVAILABLE: enough XP for level {lvl}.")
    elif sub == "hd":
        n = int(rest[0])
        hd = c["hit_dice"]
        if hd["remaining"] < n:
            die(f"Only {hd['remaining']} hit dice left")
        con = mod(c["abilities"]["con"])
        healed = 0
        for _ in range(n):
            t, d = roll_expr(f"1{hd['die']}")
            got = max(0, t + con)
            healed += got
            out.append(f"Hit die {d}{fmt_mod(con)} = {got}")
        hd["remaining"] -= n
        out += apply_heal(c, healed)
        out.append(f"Healed {healed}. HP {c['hp']['current']}/{c['hp']['max']}. Hit dice left {hd['remaining']}/{hd['max']}")
    elif sub == "save" and rest and rest[0] in ("death", "fail", "success"):
        ds = c["death_saves"]
        if rest[0] == "fail":
            ds["failures"] += 1
        elif rest[0] == "success":
            ds["successes"] += 1
        else:
            r = int(rest[1])
            if r == 20:
                c["hp"]["current"] = 1
                c["death_saves"] = {"successes": 0, "failures": 0}
                if "unconscious" in c["conditions"]:
                    c["conditions"].remove("unconscious")
                out.append("NATURAL 20: regains 1 HP and is conscious!")
            elif r == 1:
                ds["failures"] += 2
            elif r >= 10:
                ds["successes"] += 1
            else:
                ds["failures"] += 1
        if c["hp"]["current"] == 0:
            out.append(f"Death saves: {ds['successes']} successes, {ds['failures']} failures")
            if ds["failures"] >= 3:
                out.append(f"{c['name']} HAS DIED.")
            elif ds["successes"] >= 3:
                out.append(f"{c['name']} is STABLE (0 HP, unconscious, regains 1 HP in 1d4 hours).")
    else:
        die(f"Unknown char subcommand '{sub}'")
    save_char(p, c)
    print("\n".join(out))
    log_event(f"CHAR {c['name']} {sub} {' '.join(rest)}")


# ---------------------------------------------------------------- combat

def combat_path():
    return campaign_dir() / "combat.json"


def load_combat():
    cb = load(combat_path(), None)
    if not cb or not cb.get("active"):
        die("No active combat. Run: combat start")
    return cb


def parse_statblock(body):
    def grab(pattern):
        m = re.search(pattern, body)
        return m.group(1) if m else None
    ac = grab(r"\*\*Armor Class\*\*\s*(\d+)")
    hp = grab(r"\*\*Hit Points\*\*\s*(\d+)")
    hpdice = grab(r"\*\*Hit Points\*\*\s*\d+\s*\(([^)]+)\)")
    rows = [l for l in body.splitlines() if l.startswith("|") and re.search(r"\d+\s*\(", l)]
    dex = 10
    if rows:
        cells = [x.strip() for x in rows[0].strip("|").split("|")]
        if len(cells) >= 2:
            dex = int(re.match(r"\d+", cells[1]).group(0))
    cr = grab(r"\*\*Challenge\*\*\s*([\d/]+\s*\([\d,]+ XP\))")
    return {"ac": int(ac) if ac else None, "hp": int(hp) if hp else None,
            "hp_dice": hpdice, "dex": dex, "cr": cr}


def combat_order(cb):
    return sorted(cb["combatants"], key=lambda x: (-x["init"], -x["dex"], x["label"]))


def find_combatant(cb, label):
    exact = [x for x in cb["combatants"] if x["label"].lower() == label.lower()]
    if exact:
        return exact[0]
    part = [x for x in cb["combatants"] if label.lower() in x["label"].lower()]
    if len(part) == 1:
        return part[0]
    die(f"No unique combatant '{label}'. Combatants: {', '.join(x['label'] for x in cb['combatants'])}")


def print_status(cb):
    print(f"=== COMBAT — Round {cb['round']} ===")
    order = combat_order(cb)
    for i, x in enumerate(order):
        cur = "▶" if i == cb["turn"] else " "
        if x["pc"]:
            c = json.loads(char_path(x["label"]).read_text())
            hp = f"{c['hp']['current']}/{c['hp']['max']}" + (f"+{c['hp']['temp']}t" if c["hp"]["temp"] else "")
            conds = c["conditions"] + ([f"conc: {c['concentration']}"] if c.get("concentration") else [])
            ac = c["ac"]
        else:
            hp = f"{x['hp']}/{x['max_hp']}"
            conds = x["conditions"]
            ac = x["ac"]
        dead = " DEAD" if (not x["pc"] and x["hp"] <= 0) else ""
        print(f"{cur} [{x['init']:>2}] {x['label']:<22} HP {hp:<9} AC {ac:<3}"
              + (f" {', '.join(conds)}" if conds else "") + dead)


def cmd_combat(args):
    if not args:
        die("combat start|pc|monster|add|dmg|heal|cond|next|status|end")
    sub, rest = args[0], args[1:]
    if sub == "start":
        save(combat_path(), {"active": True, "round": 1, "turn": 0, "combatants": [], "defeated": []})
        print("Combat started. Add PCs with 'combat pc', foes with 'combat monster'.")
        log_event("COMBAT START")
        return
    cb = load_combat()
    if sub == "pc":
        name, init = rest[0], int(rest[1])
        p, c = load_char(name)
        cb["combatants"].append({"label": c["name"], "pc": True, "init": init,
                                 "dex": c["abilities"]["dex"], "conditions": []})
        print(f"{c['name']} joins at initiative {init}")
    elif sub == "monster":
        count, label = 1, None
        if "--count" in rest:
            i = rest.index("--count")
            count = int(rest[i + 1])
            rest = rest[:i] + rest[i + 2:]
        if "--label" in rest:
            i = rest.index("--label")
            label = rest[i + 1]
            rest = rest[:i] + rest[i + 2:]
        name = " ".join(rest)
        exact, partial = find_section(name)
        blocks = [(f, t, b) for f, t, b in (exact or partial) if "**Armor Class**" in b]
        if not blocks:
            die(f"No SRD stat block for '{name}'. Use 'combat add' for homebrew foes.")
        f, title, body = blocks[0]
        st = parse_statblock(body)
        label = label or title
        group_init, detail = d20(mod(st["dex"]))[1:]  # one initiative roll for identical monsters
        for n in range(count):
            hp = st["hp"]
            hpnote = ""
            if st["hp_dice"]:
                hp, hpnote = roll_expr(st["hp_dice"])
                hp = max(1, hp)
            lab = label if count == 1 else f"{label} {n + 1}"
            cb["combatants"].append({"label": lab, "pc": False, "init": group_init,
                                     "dex": st["dex"], "hp": hp, "max_hp": hp, "ac": st["ac"],
                                     "conditions": [], "srd": title, "cr": st["cr"]})
            print(f"{lab}: AC {st['ac']}, HP {hp} (rolled {st['hp_dice']}: {hpnote}), initiative {detail} = {group_init}")
        print(f"Stat block: python3 scripts/dm.py lookup \"{title}\"   CR {st['cr']}")
    elif sub == "add":
        label = rest[0]
        opts = dict(zip(rest[1::2], rest[2::2]))
        hp = int(opts.get("--hp", 1))
        dexs = int(opts.get("--dex", 10))
        init = int(opts["--init"]) if "--init" in opts else d20(mod(dexs))[1]
        cb["combatants"].append({"label": label, "pc": False, "init": init, "dex": dexs,
                                 "hp": hp, "max_hp": hp, "ac": int(opts.get("--ac", 10)),
                                 "conditions": []})
        print(f"{label}: HP {hp}, AC {opts.get('--ac', 10)}, initiative {init}")
    elif sub in ("dmg", "heal"):
        label, n = " ".join(rest[:-1]), int(rest[-1])
        x = find_combatant(cb, label)
        if x["pc"]:
            p, c = load_char(x["label"])
            msgs = apply_damage(c, n) if sub == "dmg" else apply_heal(c, n)
            save_char(p, c)
            print(f"{c['name']} HP {c['hp']['current']}/{c['hp']['max']}")
            print("\n".join(msgs))
        else:
            if sub == "dmg":
                x["hp"] = max(0, x["hp"] - n)
            else:
                x["hp"] = min(x["max_hp"], x["hp"] + n)
            hurt = x["hp"] / x["max_hp"]
            look = ("unhurt" if hurt == 1 else "lightly wounded" if hurt > 0.66 else
                    "bloodied" if hurt > 0.33 else "badly wounded" if hurt > 0 else "down")
            print(f"{x['label']} HP {x['hp']}/{x['max_hp']} — looks {look}")
            if x["hp"] == 0:
                print(f"{x['label']} is DEFEATED.")
        log_event(f"COMBAT {sub} {label} {n}")
    elif sub == "cond":
        action, label, cond = rest[0], rest[1], " ".join(rest[2:]).lower()
        x = find_combatant(cb, label)
        if x["pc"]:
            save(combat_path(), cb)
            return cmd_char(["cond", x["label"], action, cond])
        if action == "add" and cond not in x["conditions"]:
            x["conditions"].append(cond)
        elif action == "remove":
            x["conditions"] = [k for k in x["conditions"] if k != cond]
        print(f"{x['label']}: {', '.join(x['conditions']) or 'no conditions'}")
    elif sub == "next":
        order = combat_order(cb)
        for _ in range(len(order)):
            cb["turn"] += 1
            if cb["turn"] >= len(order):
                cb["turn"] = 0
                cb["round"] += 1
                print(f"--- Round {cb['round']} ---")
            x = order[cb["turn"]]
            if x["pc"] or x["hp"] > 0:
                break
        x = order[cb["turn"]]
        print(f"Turn: {x['label']}" + (" (player character)" if x["pc"] else ""))
        if x["pc"]:
            c = json.loads(char_path(x["label"]).read_text())
            if c["hp"]["current"] == 0:
                print(f"{c['name']} is at 0 HP: roll a death saving throw (d20, 10+ success).")
        save(combat_path(), cb)
        print_status(cb)
        return
    elif sub == "status":
        print_status(cb)
        return
    elif sub == "end":
        foes = [x for x in cb["combatants"] if not x["pc"]]
        xp_total = 0
        for x in foes:
            if x["hp"] <= 0 and x.get("cr"):
                m = re.search(r"\(([\d,]+) XP\)", x["cr"])
                if m:
                    xp_total += int(m.group(1).replace(",", ""))
        cb["active"] = False
        save(combat_path(), cb)
        pcs = [x["label"] for x in cb["combatants"] if x["pc"]]
        print(f"Combat over after {cb['round']} rounds.")
        if xp_total and pcs:
            print(f"XP from defeated SRD foes: {xp_total} total, {xp_total // len(pcs)} each "
                  f"(apply with: char xp <name> +{xp_total // len(pcs)})")
        log_event(f"COMBAT END round {cb['round']}, XP {xp_total}")
        return
    else:
        die(f"Unknown combat subcommand '{sub}'")
    save(combat_path(), cb)


# ---------------------------------------------------------------- rest & status

def cmd_rest(args):
    kind = args[0] if args else ""
    if kind not in ("short", "long"):
        die("rest short|long")
    for p in sorted((campaign_dir() / "characters").glob("*.json")):
        c = json.loads(p.read_text())
        msgs = []
        for k, r in c["resources"].items():
            if r["recharge"] == "short" or (kind == "long" and r["recharge"] == "long"):
                if r["remaining"] < r["max"]:
                    msgs.append(f"{k} restored")
                r["remaining"] = r["max"]
        sc = c["spellcasting"]
        if kind == "long" or sc.get("pact_magic"):
            for v in sc["slots"].values():
                v["remaining"] = v["max"]
            if sc["slots"]:
                msgs.append("spell slots restored")
        if kind == "long":
            if c["hp"]["current"] == 0 and c["death_saves"]["failures"] >= 3:
                msgs.append("is dead — no rest benefit")
            else:
                c["hp"]["current"] = c["hp"]["max"]
                c["hp"]["temp"] = 0
                hd = c["hit_dice"]
                regain = max(1, hd["max"] // 2)
                hd["remaining"] = min(hd["max"], hd["remaining"] + regain)
                c["death_saves"] = {"successes": 0, "failures": 0}
                c["conditions"] = [x for x in c["conditions"] if x != "unconscious"]
                if c.get("exhaustion"):
                    c["exhaustion"] -= 1
                    msgs.append(f"exhaustion reduced to {c['exhaustion']} (only if they ate and drank)")
                msgs.append(f"HP full ({c['hp']['max']}), hit dice {hd['remaining']}/{hd['max']}")
        else:
            msgs.append(f"may spend hit dice ({c['hit_dice']['remaining']} left): char hd {c['name']} <n>")
        c["concentration"] = None
        save_char(p, c)
        print(f"{c['name']}: " + "; ".join(msgs))
    log_event(f"REST {kind}")


def cmd_status(args):
    d = campaign_dir()
    print(f"Campaign: {d.name}")
    for p in sorted((d / "characters").glob("*.json")):
        c = json.loads(p.read_text())
        line = (f"- {c['name']} (L{c['level']} {c['class']}): HP {c['hp']['current']}/{c['hp']['max']}"
                + (f"+{c['hp']['temp']}t" if c["hp"]["temp"] else "")
                + f", AC {c['ac']}, gold {c['gold']:g}")
        slots = c["spellcasting"]["slots"]
        if slots:
            line += ", slots " + " ".join(f"L{k}:{v['remaining']}/{v['max']}" for k, v in sorted(slots.items()))
        if c["resources"]:
            line += ", " + ", ".join(f"{k} {v['remaining']}/{v['max']}" for k, v in c["resources"].items())
        if c["conditions"]:
            line += f", [{', '.join(c['conditions'])}]"
        if c.get("concentration"):
            line += f", concentrating: {c['concentration']}"
        print(line)
    cb = load(combat_path(), None)
    if cb and cb.get("active"):
        print()
        print_status(cb)


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, args = sys.argv[1], sys.argv[2:]
    {"use": cmd_use, "roll": cmd_roll, "lookup": cmd_lookup, "char": cmd_char,
     "combat": cmd_combat, "rest": cmd_rest, "status": cmd_status}.get(
        cmd, lambda a: die(f"Unknown command '{cmd}'"))(args)


if __name__ == "__main__":
    main()
