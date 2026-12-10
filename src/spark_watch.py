#!/usr/bin/env python3
"""spark_watch.py - catch new/changed AZGAAR notes and drop them as Sparks.

A Spark is the raw seed of future lore: the author's map note (her words,
verbatim) PLUS an apocryphal "Map context" block derived from the map data
(culture, religion, state, borders, goods/economy). The context reads game
data she authored, but the RELATIONSHIPS are machine-computed, so it is marked
apocryphal and only becomes canon when she speaks to it during kneading.

Each new/changed note becomes a Spark under <Vault>/sparks/<era>/ mirroring its
canon destination: burgs -> Locations/Cities/, rivers and markers ->
Locations/Geography/, states -> Locations/States/, anything else -> _unfiled/.
Events are excluded.

Usage:
  spark_watch.py [--vault ROOT] [--state PATH] [--baseline] [--backfill] [--dry-run]

Modes (default = watch):
  (default)   diff against state; emit new/changed notes; save state.
  --baseline  seed state from current saves, emit nothing (first run).
  --backfill  emit every current note as a Spark, then save state (one-time).
  --dry-run   report what WOULD change; write no sparks and no state.

State lives outside the repo (~/.local/state/luminara-sparks/state.json) so it
never gets committed to the content bible.
"""
import glob
import hashlib
import html
import json
import os
import re
import sys
from collections import Counter

VAULT_DEFAULT = os.path.expanduser(
    "~/Documents/Chronicler/Luminara-Chronicler-Vault")
STATE_DEFAULT = os.path.expanduser(
    "~/.local/state/luminara-sparks/state.json")

# Map data folder slug (lowercased) -> vault era folder name.
# Foundation (Luminara-A) and Council (Luminara-C) eras are wired up; Kingdom
# (Luminara-B) is left out until its content/resource model is settled.
ERA_BY_SLUG = {
    "luminara-a": "1. Foundation Era",
    "luminara-c": "3. Council Era",
}

# Explicit full nation names for states whose own name collides with a city.
# Azgaar's `form` field is auto-assigned (it stamped "Monarchy" on the Vaeloran
# coalition) and is NOT the author's lore; these are. Edit freely.
STATE_FULL_NAMES = {
    "Vaelora": "Vaeloran Coalition",
    "Vespera": "Vesperan Tribe",
}

# Section index (in the J() array) -> note type label.
# 56 "event" is excluded deliberately: AZGAAR auto-generates the relations
# history ("X declared independence from Y"), not the author's own lore.
NOTE_SECTIONS = {
    13: "culture", 14: "state", 15: "burg", 29: "religion",
    30: "province", 32: "river", 35: "marker", 42: "market",
    52: "journey",
}


def load_map(path):
    # Binary read + own decode: text mode collapses the CRLF join separator.
    raw = open(path, "rb").read().decode("utf-8")
    return raw.split("\r\n")


def jsection(parts, idx):
    s = parts[idx].strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except (ValueError, json.JSONDecodeError):
        return None


def dicts(lst):
    return [x for x in lst if isinstance(x, dict)]


def newest_save(folder):
    files = glob.glob(os.path.join(folder, "*.map"))
    ts = []
    for p in files:
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})",
                      os.path.basename(p))
        if m:
            ts.append(("".join(m.groups()), p))
    if ts:
        return sorted(ts)[-1][1]
    if files:
        return max(files, key=os.path.getmtime)
    return None


def html_to_text(s):
    s = re.sub(r"<\s*(/p|br|/h\d|/div|/li|/tr)\s*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def extract_notes(parts):
    """Return {key: (type, id, name, plain_text)} for every entity note."""
    out = {}
    for idx, type_label in NOTE_SECTIONS.items():
        if idx >= len(parts):
            continue
        obj = jsection(parts, idx)
        if obj is None:
            continue
        if isinstance(obj, dict):
            obj = [obj]
        for item in dicts(obj):
            if item.get("removed"):
                continue
            note = item.get("note")
            if not isinstance(note, str) or not note.strip():
                continue
            raw_name = item.get("name")
            # Unnamed entities carry AZGAAR auto-generated filler, not the
            # author's lore; there is no target to knead, so skip them.
            if not raw_name:
                continue
            eid = item.get("i")  # events carry no id
            key = (f"{type_label}:{eid}" if eid is not None
                   else f"{type_label}:{raw_name}")
            out[key] = (type_label, eid, raw_name, html_to_text(note))
    return out


class MapIndex:
    """Id -> entity lookups, plus context builders, for the apocryphal block."""

    def __init__(self, parts):
        self.cultures = {c["i"]: c for c in dicts(jsection(parts, 13) or [])
                         if c.get("i") and not c.get("removed")}
        self.states = {s["i"]: s for s in dicts(jsection(parts, 14) or [])
                       if s.get("i") and not s.get("removed")}
        self.burgs = {b["i"]: b for b in dicts(jsection(parts, 15) or [])
                      if b.get("i") and not b.get("removed")}
        self.religions = [r for r in dicts(jsection(parts, 29) or [])
                          if r.get("i") and not r.get("removed")]
        self.provinces = {p["i"]: p for p in dicts(jsection(parts, 30) or [])
                          if p.get("i") and not p.get("removed")}
        self.biomes = {b["i"]: b for b in dicts(jsection(parts, 3) or [])
                       if b.get("i") is not None}
        # cell -> biome / province live as numeric CSV (not JSON): [16] and [27].
        self.cell_biome = self._load_cell_csv(parts, 16)
        self.cell_province = self._load_cell_csv(parts, 27)
        # provincial capital = a province's first burg (province.capital is always None)
        self.province_capitals = set()
        self.burg_province = {}
        self.province_biomes = {}
        for p in self.provinces.values():
            blist = p.get("burgs") or []
            if blist:
                self.province_capitals.add(blist[0])
                for bid in blist:
                    self.burg_province[bid] = p["i"]
        if self.cell_biome and self.cell_province:
            for c, bid in enumerate(self.cell_biome):
                pid = self.cell_province[c] if c < len(self.cell_province) else 0
                if pid:
                    self.province_biomes.setdefault(pid, set()).add(bid)
        self.state_capitals = {st.get("capital") for st in self.states.values()
                               if st.get("capital")}
        self.burg_names = {b.get("name") for b in self.burgs.values()
                           if b.get("name")}
        settings = jsection(parts, 1) or {}
        self.goods = {g["i"]: g for g in dicts(settings.get("goods") or [])
                      if g.get("i") and not g.get("removed", False)}
        # classify goods: raw (natural: biomeOutput/deposits/distribution),
        # manufactured (recipes only); "both" (raw AND manufactured) defaults to raw.
        self.raw_goods = set()
        self.manuf_goods = set()
        self.biome_goods_map = {}  # biome id (str) -> set of good names
        for g in self.goods.values():
            raw = bool(g.get("biomeOutput") or g.get("deposits")
                       or g.get("distribution"))
            manuf = bool(g.get("recipes") or g.get("recipe"))
            if raw:
                self.raw_goods.add(g["i"])
            elif manuf:
                self.manuf_goods.add(g["i"])
            # biome sources for raw goods: biomeOutput + biome() in a PURELY-biome
            # distribution. (Skip biome() from compound rules like Stone's
            # "(minHeight(40) || ...) && biome(1,2,3,4)" — those also need height,
            # and treating them as biome-only over-counts them.)
            biomes = set(str(b) for b in (g.get("biomeOutput") or {}))
            dist = g.get("distribution") or ""
            if self._is_pure_biome(dist):
                for m in re.findall(r"biome\(\s*([^)]*)\)", dist):
                    for tok in m.split(","):
                        tok = tok.strip()
                        if tok.isdigit():
                            biomes.add(tok)
            if biomes:
                for b in biomes:
                    self.biome_goods_map.setdefault(b, set()).add(g["name"])
        # cell-level culture / religion / state (numeric CSV): [19], [26], [25].
        self.cell_culture = self._load_cell_csv(parts, 19)
        self.cell_religion = self._load_cell_csv(parts, 26)
        self.cell_state = self._load_cell_csv(parts, 25)
        # population: people = points * scale * urbanization
        pop = (settings.get("units") or {}).get("population", {})
        self.pop_scale = pop.get("scale", 250)
        self.pop_urban = (pop.get("urbanization") or {}).get("rate", 5)
        self.religions_by_id = {r["i"]: r for r in self.religions}
        # demographics: state -> {religion/culture id -> cell count}
        self.state_culture = {}
        self.state_religion = {}
        # natural resources: state -> {good name -> cell count}
        self.state_resources = {}
        for c, sid in enumerate(self.cell_state or []):
            if not sid:
                continue
            if self.cell_culture and c < len(self.cell_culture):
                self.state_culture.setdefault(sid, Counter())[self.cell_culture[c]] += 1
            if self.cell_religion and c < len(self.cell_religion):
                self.state_religion.setdefault(sid, Counter())[self.cell_religion[c]] += 1
            if self.cell_biome and c < len(self.cell_biome):
                for g in self.biome_goods(self.cell_biome[c]):
                    self.state_resources.setdefault(sid, Counter())[g] += 1
        self.state_top_culture = {s: max(cn, key=cn.get)
                                  for s, cn in self.state_culture.items() if cn}
        self.state_top_religion = {s: max(cn, key=cn.get)
                                   for s, cn in self.state_religion.items() if cn}
        self.culture_main_states = {}
        for s, cid in self.state_top_culture.items():
            self.culture_main_states.setdefault(cid, []).append(s)
        self.religion_main_states = {}
        for s, rid in self.state_top_religion.items():
            self.religion_main_states.setdefault(rid, []).append(s)
        # burg -> religion (via its cell); culture/religion -> burg ids
        self.burg_religion = {}
        for bid, b in self.burgs.items():
            cell = b.get("cell")
            if cell is not None and self.cell_religion and 0 <= cell < len(self.cell_religion):
                self.burg_religion[bid] = self.cell_religion[cell]
        self.culture_burgs = {}
        for bid, b in self.burgs.items():
            cid = b.get("culture")
            if cid:
                self.culture_burgs.setdefault(cid, []).append(bid)
        self.religion_burgs = {}
        for bid, rid in self.burg_religion.items():
            if rid:
                self.religion_burgs.setdefault(rid, []).append(bid)

    def culture_name(self, cid):
        c = self.cultures.get(cid)
        if not c:
            return None
        return f"{c['name']} (`{c.get('code', '')}`, {c.get('type', '')})"

    def religions_of_culture(self, cid):
        hits = [r for r in self.religions if r.get("culture") == cid]
        out = []
        for r in hits:
            out.append(f"{r['name']} - {r.get('form', '')}, {r.get('type', '')}; "
                       f"deity {r.get('deity', '')}")
        return out

    def good_name(self, gid):
        g = self.goods.get(gid)
        return g["name"] if g else f"#{gid}"

    BURG_TYPES = {
        "River": "river settlement",
        "Naval": "coastal port",
        "Highland": "highland settlement",
        "Nomadic": "nomadic settlement",
        "Hunting": "hunting settlement",
    }

    def biome_for_cell(self, cell):
        if self.cell_biome and cell is not None and 0 <= cell < len(self.cell_biome):
            b = self.biomes.get(self.cell_biome[cell])
            return b.get("name") if b else None
        return None

    def location_for(self, b):
        t = (b.get("type") or "").strip()
        if t in self.BURG_TYPES:
            base = self.BURG_TYPES[t]
        else:
            base = f"{t.lower()} settlement" if t else "settlement"
        biome = self.biome_for_cell(b.get("cell"))
        if biome and biome != "Marine":
            return f"{base} in {biome.lower()}"
        return base

    def state_name(self, sid):
        """The state's display name, or its explicit full nation name on collision."""
        st = self.states.get(sid)
        if not st:
            return None
        name = st.get("name") or ""
        return STATE_FULL_NAMES.get(name, name)

    def pop_people(self, b):
        p = b.get("population") or 0
        return round(p * self.pop_scale * self.pop_urban)

    def majority_culture(self, b):
        cell = b.get("cell")
        if cell is not None and self.cell_culture and 0 <= cell < len(self.cell_culture):
            return self.cultures.get(self.cell_culture[cell], {}).get("name")
        cid = b.get("culture")
        return self.cultures.get(cid, {}).get("name") if cid else None

    def majority_religion(self, b):
        cell = b.get("cell")
        if cell is not None and self.cell_religion and 0 <= cell < len(self.cell_religion):
            return self.religions_by_id.get(self.cell_religion[cell], {}).get("name")
        return None

    @staticmethod
    def _load_cell_csv(parts, idx):
        if idx >= len(parts):
            return None
        s = parts[idx].strip()
        if not s or s.startswith("{"):
            return None
        try:
            return [int(x) for x in s.split(",")]
        except ValueError:
            return None

    @staticmethod
    def _is_pure_biome(dist):
        """True if a distribution is only biome(...) conditions (no height/temp/
        river/elevation/etc.), so biome membership alone decides the good."""
        without_biome = re.sub(r"biome\(\s*[^)]*\)", "", dist)
        return re.sub(r"[\s\d,()&|!]+", "", without_biome) == ""

    def biome_goods(self, biome_id):
        bid = str(biome_id)
        return sorted(self.biome_goods_map.get(bid, ()))

    def resources_for(self, eid, burg):
        goods = set()
        cell = burg.get("cell")
        if cell is not None and self.cell_biome and 0 <= cell < len(self.cell_biome):
            goods.update(self.biome_goods(self.cell_biome[cell]))
        pid = self.burg_province.get(eid)
        if pid and pid in self.province_biomes:
            for b in self.province_biomes[pid]:
                goods.update(self.biome_goods(b))
        return sorted(goods)

    def state_production(self, eid):
        """Manufactured goods produced across the state, {name: total amount}."""
        totals = Counter()
        for b in self.burgs.values():
            if b.get("state") != eid:
                continue
            for gid, amt in (b.get("production") or []):
                if gid in self.manuf_goods:  # exclude raw + "both" goods
                    totals[self.good_name(gid)] += amt
        return totals

    def context_for(self, type_label, eid):
        """Return a list of '## Map context' body lines, or [] for no context."""
        if type_label == "burg":
            return self._burg_context(eid)
        if type_label == "state":
            return self._state_context(eid)
        if type_label == "culture":
            return self._culture_context(eid)
        if type_label == "religion":
            return self._religion_context(eid)
        if type_label in ("marker", "river"):
            return [f"_(type '{type_label}': no direct culture/state link is "
                    f"extracted from this save; cell resolution is not yet "
                    f"implemented.)_"]
        if type_label == "event":
            return ["_(map-level event; no single-entity context.)_"]
        return []

    def _burg_context(self, eid):
        b = self.burgs.get(eid)
        if not b:
            return []
        lines = []
        # geographic location + population
        lines.append(f"- **Location:** {self.location_for(b)}")
        pop = self.pop_people(b)
        if pop:
            lines.append(f"- **Population:** ~{pop:,}")
        # political affiliation
        sid = b.get("state")
        if sid and sid in self.states:
            st = self.states[sid]
            cap = " - capital" if (b.get("capital") == 1 or
                                   st.get("capital") == eid) else ""
            lines.append(f"- **State:** [[{self.state_name(sid)}]] "
                         f"({st.get('type', '')}){cap}")
            pid = self.burg_province.get(eid)
            if pid and pid in self.provinces:
                lines.append(f"- **Province:** {self.provinces[pid]['name']}")
        # majority religion + culture (from the burg's cell)
        mc = self.majority_culture(b)
        if mc:
            lines.append(f"- **Culture:** {mc}")
        mr = self.majority_religion(b)
        if mr:
            lines.append(f"- **Religion:** {mr}")
        # resources: natural (biome) of the burg's cell + its province (it is its capital)
        res = self.resources_for(eid, b)
        if res:
            lines.append(f"- **Resources:** {', '.join(res)}")
        # manufactured production (separate from natural resources)
        prod = b.get("production")
        if prod:
            names = [f"{self.good_name(p[0])} (\u00d7{p[1]})"
                     for p in prod if isinstance(p, list) and p]
            if names:
                lines.append(f"- **Produces:** {', '.join(names)}")
        return lines

    def _state_context(self, eid):
        st = self.states.get(eid)
        if not st:
            return []
        lines = []
        cap = st.get("capital")
        if cap and cap in self.burgs:
            lines.append(f"- **Capital:** [[{self.burgs[cap]['name']}]]")
        provs = [self.provinces[pid]["name"]
                 for pid in (st.get("provinces") or [])
                 if pid in self.provinces]
        if provs:
            lines.append(f"- **Provinces:** {', '.join(provs)}")
        nb = [self.states[n]["name"] for n in (st.get("neighbors") or [])
              if n in self.states]
        if nb:
            lines.append(f"- **Borders:** {', '.join(nb)}")
        res = self.state_resources.get(eid)
        if res:
            ordered = sorted(res.items(), key=lambda kv: (-kv[1], kv[0]))
            parts = [f"{g} (×{n})" for g, n in ordered]
            lines.append(f"- **Resources:** {', '.join(parts)}")
        prod = self.state_production(eid)
        if prod:
            ordered = sorted(prod.items(), key=lambda kv: -kv[1])
            parts = [f"{g} (×{n:g})" for g, n in ordered]
            lines.append(f"- **Produces:** {', '.join(parts)}")
        # demographics (Wikipedia-style religion + culture breakdown)
        rc = self.state_religion.get(eid)
        if rc:
            named = {rid: v for rid, v in rc.items() if rid in self.religions_by_id}
            total = sum(named.values())
            parts = [f"{self.religions_by_id[rid]['name']} {round(v / total * 100)}%"
                     for rid, v in sorted(named.items(), key=lambda kv: -kv[1])]
            if parts:
                lines.append(f"- **Religion:** {', '.join(parts)}")
        cc = self.state_culture.get(eid)
        if cc:
            named = {cid: v for cid, v in cc.items() if cid in self.cultures}
            total = sum(named.values())
            parts = [f"{self.cultures[cid]['name']} {round(v / total * 100)}%"
                     for cid, v in sorted(named.items(), key=lambda kv: -kv[1])]
            if parts:
                lines.append(f"- **Culture:** {', '.join(parts)}")
        return lines

    def _culture_context(self, eid):
        c = self.cultures.get(eid)
        if not c:
            return []
        lines = [f"- **Type:** {c.get('type', '')} (code `{c.get('code', '')}`)"]
        bids = sorted(self.culture_burgs.get(eid, []),
                      key=lambda bi: -(self.burgs.get(bi, {}).get("population") or 0))
        cities = [f"[[{self.burgs[bi]['name']}]]" for bi in bids[:6] if bi in self.burgs]
        if cities:
            lines.append(f"- **Major cities:** {', '.join(cities)}")
        sts = [self.state_name(s) for s in self.culture_main_states.get(eid, [])
               if s in self.states]
        if sts:
            lines.append(f"- **Main culture of:** {', '.join(sts)}")
        return lines

    def _religion_context(self, eid):
        r = self.religions_by_id.get(eid)
        if not r:
            return []
        bits = [x for x in (r.get("form"), r.get("type")) if x]
        if r.get("deity"):
            bits.append(f"deity {r.get('deity')}")
        lines = [f"- **Belief:** {', '.join(bits)}"] if bits else []
        bids = sorted(self.religion_burgs.get(eid, []),
                      key=lambda bi: -(self.burgs.get(bi, {}).get("population") or 0))
        cities = [f"[[{self.burgs[bi]['name']}]]" for bi in bids[:6] if bi in self.burgs]
        if cities:
            lines.append(f"- **Major cities:** {', '.join(cities)}")
        sts = [self.state_name(s) for s in self.religion_main_states.get(eid, [])
               if s in self.states]
        if sts:
            lines.append(f"- **Main religion of:** {', '.join(sts)}")
        return lines


def note_hash(type_label, eid, name, text):
    h = hashlib.sha256()
    h.update(f"{type_label}|{eid}|{name}|{text}".encode("utf-8"))
    return h.hexdigest()


def safe_name(name):
    return re.sub(r"[\\/:*?\"<>|]", "_", name).strip()


# Canon placement mirror: where a spark will live once promoted.
FOLDER_MAP = {
    "burg": ("Locations", "Cities"),
    "river": ("Locations", "Geography"),
    "marker": ("Locations", "Geography"),
    "state": ("Locations", "States"),
    "culture": ("Classes", "Cultures"),
    "religion": ("Classes", "Religions"),
}


def spark_relpath(type_label, name):
    if type_label in FOLDER_MAP:
        root, sub = FOLDER_MAP[type_label]
        return os.path.join(root, sub, f"{safe_name(name)}.md")
    return os.path.join("_unfiled", f"{safe_name(name)}.md")


def build_spark(era, save, type_label, eid, name, text, ctx_lines):
    """Return (filename, markdown_body, had_em_dash)."""
    text = text or ""
    had_em_dash = "\u2014" in text
    body_text = text.replace("\u2014", " - ") if had_em_dash else text
    fm = {
        "title": name,
        "status": "spark",
        "type": type_label,
        "entity_id": eid,
        "era": era,
        "source": "map",
        "save": os.path.basename(save),
    }
    if had_em_dash:
        fm["em_dash"] = True
    lines = ["---"]
    for k, v in fm.items():
        if v is None:
            continue
        if isinstance(v, bool):
            lines.append(f"{k}: {str(v).lower()}")
        elif isinstance(v, int):
            lines.append(f"{k}: {v}")
        else:
            lines.append(f"{k}: {v}")
    lines.append("---")
    lines.append("")
    if body_text.strip():
        for para in body_text.split("\n"):
            lines.append(f"> {para}" if para.strip() else ">")
    if ctx_lines:
        lines.append("")
        lines.append("## Map context")
        lines.append("")
        lines.append("_(derived from map data, not your dictation - apocryphal "
                     "until you speak to it.)_")
        lines.append("")
        lines.extend(ctx_lines)
    lines.append("")
    return spark_relpath(type_label, name), "\n".join(lines), had_em_dash


def slug(folder):
    return os.path.basename(os.path.normpath(folder)).lower()


def gather_saves(vault, map_root=None):
    map_dir = map_root or os.path.join(vault, "map data")
    result = {}
    if not os.path.isdir(map_dir):
        return result
    for sub in sorted(os.listdir(map_dir)):
        full = os.path.join(map_dir, sub)
        if not os.path.isdir(full):
            continue
        era = ERA_BY_SLUG.get(sub.lower())
        if not era:
            continue
        save = newest_save(full)
        if save:
            result[era] = (full, save)
    return result


def load_state(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def save_state(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)


def main():
    argv = sys.argv[1:]
    vault = VAULT_DEFAULT
    state_path = STATE_DEFAULT
    baseline = "--baseline" in argv
    backfill = "--backfill" in argv
    dry_run = "--dry-run" in argv

    for i, a in enumerate(argv):
        if a == "--vault" and i + 1 < len(argv):
            vault = os.path.expanduser(argv[i + 1])
        if a == "--state" and i + 1 < len(argv):
            state_path = os.path.expanduser(argv[i + 1])

    if baseline and backfill:
        sys.exit("--baseline and --backfill are mutually exclusive")

    state = load_state(state_path)
    saves = gather_saves(vault)
    if not saves:
        sys.exit(f"no era map folders found under {vault}/map data")

    total_emitted = 0
    total_dash = 0
    for era, (folder, save) in sorted(saves.items()):
        parts = load_map(save)
        notes = extract_notes(parts)
        index = MapIndex(parts)
        # capture burgs: province capitals + state capitals, regardless of note
        capture_burgs = index.province_capitals | index.state_capitals
        notes = {k: v for k, v in notes.items()
                 if v[0] != "burg" or v[1] in capture_burgs}
        for bid in capture_burgs:
            if bid in index.burgs and f"burg:{bid}" not in notes:
                notes[f"burg:{bid}"] = ("burg", bid, index.burgs[bid]["name"], None)
        # capture every state (allegiance unit) even without a hand-written note
        for sid in index.states:
            key = f"state:{sid}"
            if key not in notes:
                notes[key] = ("state", sid, index.states[sid]["name"], None)
        # capture every culture and religion even without a hand-written note
        for cid in index.cultures:
            key = f"culture:{cid}"
            if key not in notes:
                notes[key] = ("culture", cid, index.cultures[cid]["name"], None)
        for rid in index.religions_by_id:
            key = f"religion:{rid}"
            if key not in notes:
                notes[key] = ("religion", rid, index.religions_by_id[rid]["name"], None)
        # disambiguate every state whose name collides with a city name
        for k, v in list(notes.items()):
            if v[0] == "state":
                display = index.state_name(v[1])
                if display != v[2]:
                    notes[k] = (v[0], v[1], display, v[3])
        save_name = os.path.basename(save)
        era_state = state.get(folder, {})
        old = era_state.get("notes", {})

        new_hashes = {k: note_hash(*v) for k, v in notes.items()}
        added = [k for k in new_hashes if k not in old]
        changed = [k for k in new_hashes if k in old and old[k] != new_hashes[k]]
        removed = [k for k in old if k not in new_hashes]

        mode = "backfill" if backfill else ("baseline" if baseline else "watch")
        print(f"[{era}] save={save_name} mode={mode} "
              f"notes={len(notes)} new={len(added)} changed={len(changed)} "
              f"removed={len(removed)}")

        if backfill:
            emit_keys = list(new_hashes)
        elif baseline:
            emit_keys = []
        else:
            emit_keys = added + changed

        if dry_run:
            if emit_keys:
                print(f"  (dry-run) would emit {len(emit_keys)} sparks")
            continue

        spark_root = os.path.join(vault, "sparks")
        if not os.path.isdir(spark_root) and os.path.isdir(os.path.join(vault, ".sparks")):
            spark_root = os.path.join(vault, ".sparks")
        spark_dir = os.path.join(spark_root, era)
        for k in emit_keys:
            type_label, eid, name, text = notes[k]
            ctx = index.context_for(type_label, eid)
            rel, body, had_dash = build_spark(
                era, save, type_label, eid, name, text, ctx)
            out_path = os.path.join(spark_dir, rel)
            # preserve any AI-written "## Description" section across re-emits
            if os.path.exists(out_path):
                prev = open(out_path, encoding="utf-8").read()
                m = re.search(r"\n## Description\b.*", prev, flags=re.S)
                if m and "## Description" not in body:
                    body = body.rstrip() + "\n\n" + m.group(0).lstrip("\n")
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as fh:
                fh.write(body)
            total_emitted += 1
            total_dash += 1 if had_dash else 0
            print(f"    + {os.path.relpath(out_path, vault)}")

        state[folder] = {"save": save_name, "notes": new_hashes}

    if not dry_run:
        save_state(state_path, state)

    tag = " (dry-run)" if dry_run else ""
    if baseline:
        print(f"BASELINED state, 0 emitted{tag}")
    elif backfill:
        print(f"BACKFILL {total_emitted} sparks{tag}")
    else:
        print(f"EMITTED {total_emitted} sparks, {total_dash} note(s) had em dashes "
              f"substituted{tag}")


if __name__ == "__main__":
    main()
