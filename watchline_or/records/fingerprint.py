"""Neutral owner-fingerprint + cross-entity overlap for the pair view (records layer).

Pure aggregation over the assembled dossier: dedupe/count each side's owners of record (latest deed
grantee), PLUTO owners, and HPD principals; classify agency/financier/nonprofit/institutional names
against a public denylist; and surface the EXACT (normalized) identifiers shared across the two sides.

It computes **no label, no score, no probabilistic match**, and reuses **no** pipeline matching heuristic
— it is an *index* into the same primary records the dossier already carries, so a reviewer can assess a
95-building side at a glance and discount institutional co-occurrence noise (City / NYC HDC / HDFC) fast.
Name equivalence is exact after `norm_name`; near-matches (an abbreviation vs a full corporate name) are
left for the reviewer to read in the rollups. The reviewer draws every conclusion.
"""
from __future__ import annotations

import re
from collections import defaultdict

from watchline_or.records.db import norm_name

# High-precision public classifier for owner names that recur as co-occurrence NOISE (they attach to many
# unrelated buildings) or are non-accountability owners. Ordered so HDFC is caught before HDC. Advisory:
# a matched name is greyed as "discount", never auto-excluded — the reviewer decides.
_INSTITUTIONAL = (
    ("HOUSING DEVELOPMENT FUND", "HDFC (nonprofit form)"),
    ("HOUSING DEV FUND", "HDFC (nonprofit form)"),      # ACRIS abbreviates DEVELOPMENT -> DEV
    ("HDFC", "HDFC (nonprofit form)"),
    ("HOUSING DEVELOPMENT CORP", "HDC (city finance agency)"),
    ("HOUSING DEV CORP", "HDC (city finance agency)"),
    # NYC Dept of Housing Preservation & Development — the city custodian of in-rem (tax-foreclosed)
    # housing. Appears as owner/PLUTO-owner across every in-rem building citywide, so a shared HPD is
    # co-occurrence noise, not common private ownership (mirrors NYCHA/HDC/City). Both spellings occur.
    ("HOUSING PRESERVATION AND DEVELOPMENT", "HPD (city agency)"),
    ("HOUSING PRESERVATION & DEVELOPMENT", "HPD (city agency)"),
    ("HOUSING AUTHORITY", "NYCHA / authority"),
    ("NYCHA", "NYCHA / authority"),
    ("COMMISSIONER OF FINANCE", "city (in rem / tax)"),
    ("CITY OF NEW YORK", "city"),
    ("NEW YORK CITY", "city"),
    ("STATE OF NEW YORK", "state"),
    ("NEW YORK STATE", "state"),
    ("DORMITORY AUTHORITY", "state authority"),
    ("DEPARTMENT OF", "government dept"),
    ("UNIVERSITY", "university"),
    ("TRUSTEES OF", "university / trust"),
    ("HOSPITAL", "hospital"),
    ("MEDICAL CENTER", "hospital"),
)

# Owner-role HPD contacts that name a principal. Officer / Shareholder are included (an equity holder
# or corporate officer is an owner-role party): they surface real cross-side owners the head-officer /
# owner-of-record axes miss — e.g. Marinos Papadopoulos (officer on one side, head officer on the other),
# David Marx (shareholder), Joseph Levin (shareholder). Safe to include now that the busy-office /
# address_match / own-building guards contextualize each match (a management figure at a hub shows
# address_match_office_busy; a real co-owner at a private office shows a clean address_match). The Agent
# role stays MANAGEMENT — surfaced on its own line, never mixed into the owner/principal overlap.
_PRINCIPAL_TYPES = ("HeadOfficer", "CorporateOwner", "IndividualOwner", "JointOwner", "Officer", "Shareholder")
_ROLE_LABEL = {"HeadOfficer": "head officer", "CorporateOwner": "corp owner",
               "IndividualOwner": "individual owner", "JointOwner": "joint owner",
               "Officer": "officer", "Shareholder": "shareholder"}
# Roles that assert OWNERSHIP (vs. management). A shared name carrying any of these is an owner match,
# never discounted as a co-op/condo officer artifact. JointOwner is an ownership role (a co-owner of a
# jointly-held building) — it was previously dropped entirely, hiding co-owners from the overlap (P0439).
_OWNER_ROLES = frozenset({"owner of record", "PLUTO owner", "corp owner", "individual owner",
                          "joint owner", "shareholder"})

# A deed conveying more parcels than this is a bulk/mass instrument (portfolio trade, in rem, or a
# historical land assemblage like the 1916-24 Great Eastern / Tidewater waterfront deeds) — it never
# proves common ownership of any two specific buildings. Mirrors the pipeline's deed-edge 2-25 cap.
MEGA_PARCEL_MAX = 25

# Categories where the named party is a FINANCIER / agency / foreclosure grantee — NOT the beneficial
# owner. A shared name/deed of this kind is co-occurrence NOISE to discount (F5). The other institutional
# categories (HDFC, university, hospital) ARE real owners: a shared one is genuine same-owner evidence,
# just also a nonprofit/institution to flag for target-exclusion — so it stays "substantive" here.
_FINANCIER_CATEGORIES = frozenset({
    "HDC (city finance agency)", "HPD (city agency)", "NYCHA / authority", "city", "city (in rem / tax)",
    "state", "state authority", "government dept",
})


def institutional(name: str | None) -> str | None:
    """Public category if `name` is an agency/financier/nonprofit-form/institutional owner, else None."""
    if not name:
        return None
    u = name.upper()
    for pat, cat in _INSTITUTIONAL:
        if pat in u:
            return cat
    return None


def financier(name: str | None) -> bool:
    """True if `name` is a financier/agency/foreclosure party (co-occurrence noise, not a real owner)."""
    return institutional(name) in _FINANCIER_CATEGORIES


# Bank / lender grantees appear in deed chains via mortgages and foreclosure (referee -> bank) but are NOT
# owners. Token-based so a surname like "BANKS-LOTT" (token BANKS, not BANK) is not caught.
_BANK_TOKENS = frozenset({"BANK", "MORTGAGE", "SAVINGS", "FSB", "BANKING"})
_BANK_SUBSTRINGS = ("TRUST CO", "CREDIT UNION", "FANNIE MAE", "FREDDIE MAC", "NATIONAL ASSOCIATION")


def bank(name: str | None) -> bool:
    """True if `name` reads as a bank / mortgage lender (a mortgagee or foreclosure grantee, not an owner)."""
    if not name:
        return False
    u = name.upper()
    toks = set(t for t in "".join(ch if ch.isalnum() else " " for ch in u).split())
    return bool(toks & _BANK_TOKENS) or any(s in u for s in _BANK_SUBSTRINGS)


# Resident co-op / condominium recognition. HPD registrations carry an authoritative `contactdescription`
# that reads CO-OP / CONDO for shareholder- and unit-owner-controlled buildings; the corp-owner NAME form
# (…OWNERS CORP, …TENANTS CORP, …APARTMENT CORP, …CONDOMINIUM) is a fallback when the description is blank.
# In such a building the HPD HeadOfficer/Officer is a board member or the managing agent — NOT a beneficial
# owner — so a shared officer NAME between two DIFFERENT co-op/condo entities is common MANAGEMENT, not
# common ownership. (This never touches a match where the SAME co-op/condo corp is the owner on both sides:
# that is an owner-of-record/corp-owner ENTITY match, which keeps its ownership roles.)
_COOP_DESC = re.compile(r"CO-?OP|CONDO", re.I)
_COOP_NAME = re.compile(r"\b(OWNERS?\s+CORP|TENANTS?\s+CORP|APARTMENTS?\s+CORP|APT\s+CORP|"
                        r"HOUSING\s+CORP|CONDOMINIUM|CONDO\b|CO-?OP|MUTUAL\s+HOUSING|"
                        r"OWNERS?\s+INC|TENANTS?\s+INC)\b", re.I)


def _is_coop_contact(c: dict) -> bool:
    """True if this HPD contact marks its building as a resident co-op/condo — by the authoritative
    `contactdescription`, or (fallback) a CorporateOwner whose name reads as a co-op/condo entity."""
    if _COOP_DESC.search(c.get("contactdescription") or ""):
        return True
    return c.get("type") == "CorporateOwner" and bool(_COOP_NAME.search(c.get("corporationname") or ""))


def _principal_name(c: dict) -> str | None:
    if c.get("corporationname"):
        return c["corporationname"].strip()
    full = f"{(c.get('firstname') or '').strip()} {(c.get('lastname') or '').strip()}".strip()
    return full or None


def _addr(c: dict) -> str | None:
    a = " ".join(p for p in (str(c.get("businesshousenumber") or "").strip(),
                             str(c.get("businessstreetname") or "").strip()) if p).strip()
    return a or None


def _rollup(bbls_by: dict[str, set]) -> list[dict]:
    return [{"name": k, "n": len(v), "institutional": institutional(k)}
            for k, v in sorted(bbls_by.items(), key=lambda kv: (-len(kv[1]), kv[0]))]


def fingerprint(e: dict) -> dict:
    """Per-side rollups of owner of record / PLUTO owner / HPD principal / business address (deduped,
    counted, institutional-tagged). Pure over an entity dossier (`bbls`, `deeds`, `buildings`, `hpd`)."""
    bbls = e.get("bbls", [])
    owner_bbls: dict[str, set] = defaultdict(set)   # latest deed grantee
    pluto_bbls: dict[str, set] = defaultdict(set)
    prin_bbls: dict[str, set] = defaultdict(set)
    prin_addr: dict[str, set] = defaultdict(set)
    prin_addr_norm: dict[str, set] = defaultdict(set)  # normalized owner/principal name -> its biz address(es)
    addr_bbls: dict[str, set] = defaultdict(set)
    agent_bbls: dict[str, set] = defaultdict(set)   # HPD managing Agent (management, not ownership)
    roles_by_norm: dict[str, set] = defaultdict(set)  # normalized name -> which owner/officer roles it plays
    owner_deed_by_norm: dict[str, dict] = {}          # norm owner-of-record name -> its most-recent (current) deed

    deed_index: dict[str, dict] = {}                 # documentid -> {facts, bbls touched on THIS side}
    latest_deed_by_bbl: dict[str, str] = {}          # bbl -> documentid of its most-recent deed (staleness)
    coop_condo_bbls: set[str] = set()                # buildings HPD marks as resident co-op / condominium
    for bbl in bbls:
        rows = e.get("deeds", {}).get(bbl, [])
        if rows and rows[0].get("documentid"):       # rows are newest-first
            latest_deed_by_bbl[bbl] = rows[0]["documentid"]
        # Current PRIVATE owner: the latest deed grantee that isn't a bank/lender — skip a foreclosure or
        # mortgage deed sitting on top so the owner-of-record reads as the real owner, not the mortgagee.
        for r in rows:                               # newest-first
            gs = [g.strip() for g in (r.get("grantees") or []) if g and not bank(g)]
            if gs:
                for g in gs:
                    k = norm_name(g)
                    owner_bbls[g].add(bbl)
                    roles_by_norm[k].add("owner of record")
                    # Record the deed that makes g the CURRENT owner of record (the most recent such across
                    # this side's buildings) so the panel can show currency inline — "current since <date>,
                    # $<amt>" — rather than leaving a reviewer to re-derive it from the chain and risk
                    # misreading an undated FT_ deed (see the null-docdate hazard noted in the findings).
                    prev = owner_deed_by_norm.get(k)
                    if prev is None or _dkey(r.get("date")) >= _dkey(prev.get("date")):
                        owner_deed_by_norm[k] = {"date": r.get("date"), "docamount": r.get("docamount")}
                break
        for r in rows:                               # index EVERY deed (a bridge need not be the latest)
            did = r.get("documentid")
            if not did:
                continue
            d = deed_index.setdefault(did, {"documentid": did, "date": r.get("date"),
                                            "doctype": r.get("doctype"), "docamount": r.get("docamount"),
                                            "grantees": r.get("grantees") or [], "n_parcels": r.get("n_parcels"),
                                            "source_url": r.get("source_url"), "bbls": set()})
            d["bbls"].add(bbl)
        o = (e.get("buildings", {}).get(bbl, {}) or {}).get("ownername")
        if o:
            pluto_bbls[o.strip()].add(bbl)
            roles_by_norm[norm_name(o)].add("PLUTO owner")
        for c in e.get("hpd", {}).get(bbl, []):
            if _is_coop_contact(c):
                coop_condo_bbls.add(bbl)
            a = _addr(c)
            if a:
                addr_bbls[a].add(bbl)
            if c.get("type") in _PRINCIPAL_TYPES:
                nm = _principal_name(c)
                if nm:
                    prin_bbls[nm].add(bbl)
                    roles_by_norm[norm_name(nm)].add(_ROLE_LABEL[c["type"]])
                    if a:
                        prin_addr[nm].add(a)
                        prin_addr_norm[norm_name(nm)].add(a)
            elif c.get("type") == "Agent":
                nm = _principal_name(c)
                if nm:
                    agent_bbls[nm].add(bbl)

    # DOS principals: PERSON names designated CEO / process on this side's LLC filings. DOS is loaded
    # lazily, so this is populated only when the caller attached `dos` before fingerprinting (the agent
    # does; the app's fast pair page does not). It surfaces bridges that live only in DOS — e.g. an LLC
    # whose process agent is the same individual who owns the other side (Serach Neustadt, Da Dian Yang).
    dos_prin: dict[str, set] = defaultdict(set)     # display name -> business address(es)
    for _lname, rows in (e.get("dos") or {}).items():
        for r in (rows or []):
            addr = (r.get("dosprocessaddress1") or "").strip()
            for field in ("ceoname", "dosprocessname", "registeredagentname"):
                nm = (r.get(field) or "").strip()
                if nm and _looks_like_person(nm):
                    dos_prin[nm].add(addr) if addr else dos_prin[nm]
                    k = norm_name(nm)
                    roles_by_norm[k].add("DOS principal")
                    if addr:
                        prin_addr_norm[k].add(addr)
    dos_principals = [{"name": nm, "addrs": sorted(a for a in addrs if a)}
                      for nm, addrs in sorted(dos_prin.items())]

    principals = [{"name": k, "n": len(v), "institutional": institutional(k),
                   "addrs": sorted(prin_addr.get(k, []))}
                  for k, v in sorted(prin_bbls.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    addresses = [{"addr": k, "n": len(v)}
                 for k, v in sorted(addr_bbls.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    # How many of THIS side's buildings each name covers (union across owner/pluto/principal dimensions):
    # the share that distinguishes "the owner" (dominant) from "an owner" (a minority/program intermediary).
    name_bbls: dict[str, set] = defaultdict(set)
    for dct in (owner_bbls, pluto_bbls, prin_bbls):
        for nm, bs in dct.items():
            name_bbls[norm_name(nm)] |= bs
    agent_norm: dict[str, set] = defaultdict(set)
    for nm, bs in agent_bbls.items():
        agent_norm[norm_name(nm)] |= bs
    # Owner-occupant / per-building registration: a principal whose business address(es) are all just
    # this side's building's own address (not a separate office). When both sides do this, a cross-side
    # address mismatch is EXPECTED (two different buildings) and non-informative — not a collision.
    bldg_addrs = {_canon_addr(b.get("address")) for b in (e.get("buildings") or {}).values()
                  if b.get("address")}
    own_building_by_norm = {k: bool(v) and all(_canon_addr(a) in bldg_addrs for a in v)
                            for k, v in prin_addr_norm.items()}
    return {"n_buildings": len(bbls), "owners_of_record": _rollup(owner_bbls),
            "pluto_owners": _rollup(pluto_bbls), "hpd_principals": principals,
            "dos_principals": dos_principals,
            "agents": _rollup(agent_bbls), "biz_addresses": addresses, "deed_index": deed_index,
            "latest_deed_by_bbl": latest_deed_by_bbl, "owner_deed_by_norm": owner_deed_by_norm,
            "name_coverage": {k: len(v) for k, v in name_bbls.items()},
            "agent_coverage": {k: len(v) for k, v in agent_norm.items()},
            "roles_by_norm": {k: sorted(v) for k, v in roles_by_norm.items()},
            "principal_addr_by_norm": {k: sorted(v) for k, v in prin_addr_norm.items()},
            "own_building_by_norm": own_building_by_norm,
            # This side is a resident co-op/condo portfolio when a majority of its buildings are HPD-marked
            # co-op/condo (see `_is_coop_contact`). Used to discount a shared officer NAME as management.
            "coop_condo_frac": (len(coop_condo_bbls) / len(bbls)) if bbls else 0.0,
            "coop_condo": bool(bbls) and len(coop_condo_bbls) / len(bbls) >= 0.5}


def _dkey(d) -> str:
    """Sort key for a deed date that may be a date object, an ISO string, or None (None sorts oldest).
    ISO dates compare correctly lexically, so this ranks the current deed above superseded ones."""
    return str(d) if d else ""


def _house_join(toks: list[str]) -> list[str]:
    """Collapse a LEADING run of >=2 pure-digit tokens into one, so a Queens hyphenated house number
    normalizes the same however it's written: '25-50' / '25 50' / '2550' -> '2550' (likewise
    '140-06' -> '14006'). Only the leading numeric run is joined — street tokens are untouched — so
    it reconciles the hyphen/no-hyphen split without merging genuinely different addresses."""
    i = 0
    while i < len(toks) and toks[i].isdigit():
        i += 1
    return (["".join(toks[:i])] + toks[i:]) if i >= 2 else toks


def _norm_addr(a: str | None) -> str:
    """Fold a business address (house# + street) for matching: uppercase, non-alphanumerics -> single
    spaces, trimmed, and a Queens hyphenated house number collapsed (:func:`_house_join`, so
    '25-50'=='2550'). Conservative otherwise — it does NOT reconcile typos (EDGEWOOD vs EDGEWATER), so
    a genuine data-entry variant reads as a non-match rather than being optimistically merged."""
    return " ".join(_house_join(re.sub(r"[^A-Z0-9]+", " ", (a or "").upper()).split()))


def address_match(a_addrs, b_addrs) -> bool | None:
    """Cross-side business-address concordance for one shared owner/principal name:
    True  — some normalized address is shared across the two sides (same person, address-confirmed);
    False — both sides carry an address for the name and NONE coincide (a same-name collision risk);
    None  — at least one side has no business address for the name, so it cannot be judged (and is a
            natural cue to escalate rather than a negative). Never upgrades a near-miss to True."""
    a = {n for x in (a_addrs or []) if (n := _norm_addr(x))}
    b = {n for x in (b_addrs or []) if (n := _norm_addr(x))}
    if not a or not b:
        return None
    return bool(a & b)


# Street-suffix / Saint / directional canonicalization — used ONLY to test whether a principal's
# business address equals their building's own PLUTO address (an owner-occupant registration), where
# the two sources abbreviate differently (SAINT vs ST, AVENUE vs AVE).
_ADDR_CANON = {
    "STREET": "ST", "STR": "ST", "SAINT": "ST", "AVENUE": "AVE", "AV": "AVE", "PLACE": "PL",
    "ROAD": "RD", "BOULEVARD": "BLVD", "BLVD": "BLVD", "DRIVE": "DR", "LANE": "LN", "COURT": "CT",
    "TERRACE": "TER", "TERR": "TER", "PARKWAY": "PKWY", "PKY": "PKWY", "HIGHWAY": "HWY",
    "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W",
}


def _canon_addr(a: str | None) -> str:
    toks = _house_join(re.sub(r"[^A-Z0-9]+", " ", (a or "").upper()).split())
    return " ".join(_ADDR_CANON.get(t, t) for t in toks)


def _nominal(amount) -> bool:
    try:
        return float(amount or 0) == 0.0
    except (TypeError, ValueError):
        return True


def _tokens(name: str) -> list[str]:
    return [t for t in re.sub(r"[^A-Z0-9]+", " ", (name or "").upper()).split() if t]


def _lev(a: str, b: str) -> int:
    """Levenshtein edit distance (small strings)."""
    if a == b:
        return 0
    if not a or not b:
        return max(len(a), len(b))
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# Tokens that mark a name as a company / registered-agent service, not an individual.
_CORP_TOKENS = frozenset({
    "LLC", "INC", "CORP", "CORPORATION", "CO", "COMPANY", "LP", "LTD", "LLP", "PC", "PLLC",
    "REALTY", "HOLDING", "HOLDINGS", "PROPERTIES", "PROPERTY", "PARTNERS", "PARTNERSHIP",
    "ASSOCIATES", "GROUP", "MGMT", "MANAGEMENT", "DEVELOPMENT", "ENTERPRISES", "EQUITIES",
    "VENTURES", "TRUST", "AGENTS", "AGENT", "SERVICE", "SERVICES", "REGISTERED", "LIMITED",
    "LIABILITY", "ORGANIZATION", "FUND", "AUTHORITY", "BANK",
})


def _looks_like_person(name: str) -> bool:
    """Heuristic: a name that reads as an INDIVIDUAL (2–4 word tokens, no corporate/agency word, no
    digits, not a 'c/o …' care-of string) — used to gate fuzzy matching and DOS-principal harvesting to
    people, never entity names or address fragments."""
    toks = _tokens(name)
    if not (2 <= len(toks) <= 4):
        return False
    if toks[0] == "C" and toks[1] == "O":                 # "c/o …" care-of, not a person
        return False
    if any(t in _CORP_TOKENS for t in toks):
        return False
    if any(ch.isdigit() for t in toks for ch in t):
        return False
    return True


def _same_token_multiset(na: str, nb: str) -> bool:
    """Two PERSON names with the same tokens in a different order — the 'Last, First' (deed) vs
    'First Last' (HPD/DOS) format difference, e.g. NEUSTADT, SERACH ↔ SERACH NEUSTADT. Order reversal
    is essentially always the same person, so this needs no address gate."""
    ta, tb = _tokens(na), _tokens(nb)
    return len(ta) >= 2 and ta != tb and sorted(ta) == sorted(tb)


def fuzzy_same_person(na: str, nb: str) -> bool:
    """Conservative fuzzy equivalence for two PERSON names (used ONLY when address-confirmed). Matches:
    - subset — the shorter name's multi-char tokens are all in the longer (a dropped/added middle name:
      DA YANG ⊆ DA DIAN YANG);
    - initials — one side is all single-letter tokens equal to the other's token first-letters
      (A L ↔ ARI LOWY);
    - typo — same token count and spaceless forms within edit distance 2, min length 8 (NICHOLAS ↔
      NICHLOAS KOTSONIS, MARVIN ↔ MARVN BASCH).
    It deliberately does NOT match same-surname / different-first-name pairs (ADAM vs JEFFREY PELDMAN,
    ANNE vs JOHN ZACCARO), which is the false-merge this guards against."""
    ta, tb = _tokens(na), _tokens(nb)
    if not ta or not tb or ta == tb:
        return False
    sa, sb = [t for t in ta if len(t) > 1], [t for t in tb if len(t) > 1]
    if len(sa) >= 2 and len(sb) >= 2:                      # subset: added/dropped middle name
        short, long_ = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
        if len(short) < len(long_) and all(t in long_ for t in short):
            return True
    if len(ta) == len(tb) >= 2:                            # initials vs full tokens
        a_init, b_init = all(len(t) == 1 for t in ta), all(len(t) == 1 for t in tb)
        if a_init and not b_init and ta == [t[0] for t in tb]:
            return True
        if b_init and not a_init and tb == [t[0] for t in ta]:
            return True
    if len(ta) == len(tb):                                 # typo / OCR variant
        ja, jb = "".join(ta), "".join(tb)
        if min(len(ja), len(jb)) >= 8 and _lev(ja, jb) <= 2:
            return True
    return False


def _name_index(fp: dict) -> dict[str, str]:
    """normalized owner/principal name -> a display representative, across the name dimensions
    (owners of record / PLUTO owners / HPD principals, plus DOS principals when DOS is loaded)."""
    idx: dict[str, str] = {}
    for dim in ("owners_of_record", "pluto_owners", "hpd_principals", "dos_principals"):
        for row in fp.get(dim, []):
            key = norm_name(row["name"])
            if key:
                idx.setdefault(key, row["name"])
    return idx


def overlap(fp_a: dict, fp_b: dict) -> dict:
    """EXACT (normalized) identifiers shared across A and B — names and business addresses — each name
    tagged institutional (a shared institutional name is co-occurrence noise, not shared ownership).
    `substantive_names` = the shared names that are NOT institutional. No label is emitted."""
    ia, ib = _name_index(fp_a), _name_index(fp_b)
    ca, cb = fp_a.get("name_coverage", {}), fp_b.get("name_coverage", {})
    ra, rb = fp_a.get("roles_by_norm", {}), fp_b.get("roles_by_norm", {})
    oda, odb = fp_a.get("owner_deed_by_norm", {}), fp_b.get("owner_deed_by_norm", {})
    paa, pab = fp_a.get("principal_addr_by_norm", {}), fp_b.get("principal_addr_by_norm", {})
    oba, obb = fp_a.get("own_building_by_norm", {}), fp_b.get("own_building_by_norm", {})
    ta, tb = fp_a.get("n_buildings", 0), fp_b.get("n_buildings", 0)
    a_cc, b_cc = bool(fp_a.get("coop_condo")), bool(fp_b.get("coop_condo"))

    def _entry(ka: str, kb: str, name_match: str) -> dict:
        """One shared-name row. `ka`/`kb` are the (possibly different) normalized keys on each side —
        equal for an exact match, distinct for a fuzzy one."""
        a_roles, b_roles = sorted(ra.get(ka, [])), sorted(rb.get(kb, []))
        a_addrs, b_addrs = paa.get(ka, []), pab.get(kb, [])
        name = ia[ka]
        e = {
            "name": name, "name_match": name_match,
            "institutional": institutional(name), "financier": financier(name),
            "roles": sorted(set(a_roles) | set(b_roles)),        # merged (kept for back-compat)
            "a_roles": a_roles, "b_roles": b_roles,
            # Each side's business address(es) for this shared owner/principal name, and whether they
            # coincide — the codebook's "same person" test, pre-computed so it is read, not narrated. A
            # shared officer NAME earns T3 only when address_match is True; False is a same-name-collision
            # risk; None means one side lacks an address (escalate to confirm the person another way).
            "a_addrs": a_addrs, "b_addrs": b_addrs, "address_match": address_match(a_addrs, b_addrs),
            "a_owner_deed": oda.get(ka), "b_owner_deed": odb.get(kb),
            "a_pluto_only": ("PLUTO owner" in a_roles) and ("owner of record" not in a_roles),
            "b_pluto_only": ("PLUTO owner" in b_roles) and ("owner of record" not in b_roles),
            "a_share": ca.get(ka, 0), "a_total": ta, "b_share": cb.get(kb, 0), "b_total": tb}
        # Owner-occupant registration: each side's address is just that side's building. When both are,
        # the address mismatch is expected (two different buildings), not a same-name-collision signal.
        e["a_addr_own_building"] = bool(oba.get(ka))
        e["b_addr_own_building"] = bool(obb.get(kb))
        e["own_building_addresses"] = e["a_addr_own_building"] and e["b_addr_own_building"]
        # Co-op/condo management artifact: both sides are resident co-op/condo portfolios and this shared
        # name plays ONLY officer/manager roles (no owner-of-record/PLUTO/corp-owner/individual-owner/
        # shareholder). In that context a shared HeadOfficer is a board member or managing agent — common
        # management, not common ownership. A shared OWNING entity (the same co-op corp on both sides) keeps
        # an ownership role, so it is never flagged here.
        e["coop_condo_officer"] = bool(a_cc and b_cc and e["roles"]
                                       and not (set(e["roles"]) & _OWNER_ROLES))
        if name_match == "fuzzy":
            e["b_name"] = ib[kb]                              # the (differently-spelled) B-side name
        return e

    exact = set(ia) & set(ib)
    shared_names = [_entry(k, k, "exact") for k in sorted(exact)]
    # Fuzzy PERSON-name matches that exact normalization misses. Two kinds, both restricted to names
    # that read as people (never entity names), so neither merges two distinct LLCs:
    #   • order reversal ("Last, First" deed vs "First Last" HPD/DOS) — ungated, essentially always one
    #     person (NEUSTADT, SERACH ↔ SERACH NEUSTADT);
    #   • dropped middle name / initials / typo — ADDRESS-GATED (a shared business address), so it never
    #     merges same-surname/different-first-name pairs (ADAM vs JEFFREY PELDMAN) (DA YANG↔DA DIAN YANG,
    #     A L↔ARI LOWY, NICHLOAS↔NICHOLAS).
    fa = sorted(k for k in ia if k not in exact and _looks_like_person(ia[k]))
    fb = [k for k in ib if k not in exact and _looks_like_person(ib[k])]
    used_b: set[str] = set()
    for ka in fa:
        for kb in fb:
            if kb in used_b:
                continue
            na, nb = ia[ka], ib[kb]
            gated = (paa.get(ka) and pab.get(kb) and fuzzy_same_person(na, nb)
                     and address_match(paa.get(ka, []), pab.get(kb, [])) is True)
            if _same_token_multiset(na, nb) or gated:
                shared_names.append(_entry(ka, kb, "fuzzy"))
                used_b.add(kb)
                break
    # Shared managing AGENT — surfaced separately because it is MANAGEMENT, not ownership (points DIFFERENT).
    aga = {norm_name(r["name"]): r["name"] for r in fp_a.get("agents", [])}
    agb = {norm_name(r["name"]): r["name"] for r in fp_b.get("agents", [])}
    aca, acb = fp_a.get("agent_coverage", {}), fp_b.get("agent_coverage", {})
    shared_agents = [{"name": aga[k], "a_share": aca.get(k, 0), "a_total": ta,
                      "b_share": acb.get(k, 0), "b_total": tb}
                     for k in sorted(set(aga) & set(agb))]
    aa = {norm_name(r["addr"]): r["addr"] for r in fp_a.get("biz_addresses", [])}
    ab = {norm_name(r["addr"]): r["addr"] for r in fp_b.get("biz_addresses", [])}
    shared_addresses = [{"addr": aa[k]} for k in sorted(set(aa) & set(ab)) if k]

    # A single ACRIS deed appearing in BOTH sides' chains = a co-conveyance bridging an A building and a
    # B building — the veil-pierce that exact-name overlap misses. Flag an institutional grantee (City /
    # in rem) or a nominal ($0) amount so a bulk in rem bundle is not mistaken for shared private ownership.
    da, db = fp_a.get("deed_index", {}), fp_b.get("deed_index", {})
    la, lb = fp_a.get("latest_deed_by_bbl", {}), fp_b.get("latest_deed_by_bbl", {})
    shared_deeds = []
    for did in sorted(set(da) & set(db)):
        r = da[did]
        grantees = r.get("grantees") or []
        inst = next((institutional(g) for g in grantees if institutional(g)), None)
        is_fin = any(financier(g) for g in grantees)
        is_bank = grantees and all(bank(g) for g in grantees)   # a bank-only grantee = mortgagee/foreclosure
        np = r.get("n_parcels")
        is_mega = bool(np) and np > MEGA_PARCEL_MAX
        a_bbls, b_bbls = sorted(r.get("bbls", [])), sorted(db[did].get("bbls", []))
        # Stale = this deed is no longer the LATEST deed on some building it links (that building has since
        # been re-deeded), so it doesn't prove *current* common ownership. Mirrors deed_edges.py's guard.
        is_stale = not (all(la.get(a) == did for a in a_bbls) and all(lb.get(b) == did for b in b_bbls))
        shared_deeds.append({"documentid": did, "date": r.get("date"), "doctype": r.get("doctype"),
                             "docamount": r.get("docamount"), "grantees": grantees,
                             "source_url": r.get("source_url"), "n_parcels": np,
                             "a_bbls": a_bbls, "b_bbls": b_bbls,
                             "institutional": inst, "financier": is_fin, "mega": is_mega, "bank": bool(is_bank),
                             "stale": is_stale, "nominal": _nominal(r.get("docamount"))})
    # A real bridge = a shared deed to a genuine owner that is STILL current, discounting financier/City/in-rem
    # grantees, mega/bulk deeds, bank/mortgagee grantees, and stale (superseded) deeds. $0 stays advisory-only.
    substantive_deeds = [d for d in shared_deeds
                         if not (d["financier"] or d["mega"] or d["bank"] or d["stale"])]

    # Collapse shared deeds to distinct co-conveyed BUILDING-PAIRS (N deeds re-conveying one pair = one link).
    # Mega/bulk deeds don't define a meaningful pair, so they're excluded from the collapse.
    pair_map: dict = {}
    for d in shared_deeds:
        if d["mega"]:
            continue
        for a in d["a_bbls"]:
            for b in d["b_bbls"]:
                e = pair_map.setdefault((a, b), {"a_bbl": a, "b_bbl": b, "deeds": 0,
                                                 "substantive": False, "grantees": set()})
                e["deeds"] += 1
                if not (d["financier"] or d["bank"] or d["stale"]):
                    e["substantive"] = True
                e["grantees"].update(g for g in d["grantees"] if g)
    shared_deed_pairs = [{"a_bbl": k[0], "b_bbl": k[1], "deeds": v["deeds"], "substantive": v["substantive"],
                          "grantees": sorted(v["grantees"])[:6]}
                         for k, v in sorted(pair_map.items(),
                                            key=lambda kv: (not kv[1]["substantive"], -kv[1]["deeds"]))]

    # ROLE STRUCTURE — the owner-operator vs management discriminator, computed (not left to prose). A
    # shared HEAD OFFICER on both sides is an owner-operator link (a genuine shared owner, even at a busy
    # office). When the head officers are DISJOINT and the only cross-side principal is an officer / agent
    # at a hub, the link is MANAGEMENT. A shared SHAREHOLDER is an equity-owner link that is easy to miss
    # among the roles (the P0390 case: Bob saw differing head officers and overlooked a shared shareholder).
    def _named_with(roles_map, idx, role):
        return {idx.get(k, k): k for k, rs in roles_map.items() if role in (rs or [])}
    a_heads, b_heads = _named_with(ra, ia, "head officer"), _named_with(rb, ib, "head officer")
    a_shar, b_shar = _named_with(ra, ia, "shareholder"), _named_with(rb, ib, "shareholder")
    a_hk, b_hk = set(a_heads.values()), set(b_heads.values())          # normalized-name keys
    role_structure = {
        "a_head_officers": sorted(a_heads), "b_head_officers": sorted(b_heads),
        "shared_head_officer": sorted(n for n, k in a_heads.items() if k in b_hk),
        "head_officers_disjoint": bool(a_hk and b_hk and not (a_hk & b_hk)),
        "shared_shareholder": sorted(n for n, k in a_shar.items() if k in set(b_shar.values())),
    }
    return {"shared_names": shared_names, "shared_addresses": shared_addresses,
            "shared_agents": shared_agents,
            "a_coop_condo": a_cc, "b_coop_condo": b_cc, "role_structure": role_structure,
            "substantive_names": [s for s in shared_names if not s["financier"]],
            "shared_deeds": shared_deeds, "substantive_deeds": substantive_deeds,
            "shared_deed_pairs": shared_deed_pairs,
            "substantive_deed_pairs": [p for p in shared_deed_pairs if p["substantive"]]}
