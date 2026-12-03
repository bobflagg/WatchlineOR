"""The owner-fingerprint overlay: neutral dedupe/count rollups, institutional tagging, exact overlap."""
from watchline_or.records.fingerprint import (fingerprint, overlap, institutional, bank, address_match,
                                              fuzzy_same_person)
from watchline_or.records.db import norm_name


def test_fuzzy_same_person_matches_variants():
    assert fuzzy_same_person("DA YANG", "DA DIAN YANG")            # dropped/added middle name
    assert fuzzy_same_person("A L", "ARI LOWY")                    # initials vs full
    assert fuzzy_same_person("NICHOLAS KOTSONIS", "NICHLOAS KOTSONIS")  # OCR transposition
    assert fuzzy_same_person("MARVIN BASCH", "MARVN BASCH")        # dropped letter


def test_fuzzy_same_person_does_not_merge_different_people():
    # The false-merge guard: same surname, genuinely different first names must NOT match.
    assert not fuzzy_same_person("ADAM PELDMAN", "JEFFREY PELDMAN")
    assert not fuzzy_same_person("ANNE ZACCARO", "JOHN ZACCARO")
    assert not fuzzy_same_person("LEON GOLDENBERG", "MARVIN BASCH")
    assert not fuzzy_same_person("JOSEPH TEICHMAN", "JOSEPH TEICHMAN")  # equal -> handled as exact, not fuzzy
    assert not fuzzy_same_person("JOHN SMITH", "JANE SMITH")            # short first names, distinct


def _person(first, last, house, street, typ="HeadOfficer"):
    return {"type": typ, "firstname": first, "lastname": last,
            "businesshousenumber": house, "businessstreetname": street}


def test_overlap_fuzzy_name_is_address_gated():
    # DA YANG (A) vs DA DIAN YANG (B) at the SAME address -> a fuzzy shared name, address-confirmed.
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [_person("DA", "YANG", "772", "44TH ST")]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [_person("DA DIAN", "YANG", "772", "44TH ST")]}))
    s = {x["name"]: x for x in overlap(a, b)["shared_names"]}
    assert "DA YANG" in s and s["DA YANG"]["name_match"] == "fuzzy"
    assert s["DA YANG"]["address_match"] is True and s["DA YANG"]["b_name"] == "DA DIAN YANG"


def test_overlap_fuzzy_requires_shared_address():
    # Same fuzzy names but DIFFERENT addresses -> NOT surfaced (the gate protects against name-only merges).
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [_person("DA", "YANG", "772", "44TH ST")]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [_person("DA DIAN", "YANG", "500", "OTHER AVE")]}))
    assert overlap(a, b)["shared_names"] == []


def test_overlap_does_not_fuzzy_merge_same_surname_at_shared_office():
    # P0473 shape: Adam vs Jeffrey Peldman at the SAME family office must NOT be merged.
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [_person("ADAM", "PELDMAN", "2054", "RALPH AVE")]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [_person("JEFFREY", "PELDMAN", "2054", "RALPH AVE")]}))
    assert overlap(a, b)["shared_names"] == []


def test_overlap_matches_last_first_name_order():
    # P0397 shape: A's DOS principal "SERACH NEUSTADT" vs B's deed grantee "NEUSTADT, SERACH" (Last,First)
    # — same person, different token order, no shared address needed.
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"ownername": "SB & DS HOLDINGS LLC"}},
                            dos={"SB & DS HOLDINGS LLC": [{"dosprocessname": "SERACH NEUSTADT",
                                                          "dosprocessaddress1": "5308 13TH AVE"}]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [{"documentid": "D", "date": "2015",
                                                        "grantees": ["NEUSTADT, SERACH"]}]}))
    s = {x["name"]: x for x in overlap(a, b)["shared_names"]}
    assert "SERACH NEUSTADT" in s and s["SERACH NEUSTADT"]["name_match"] == "fuzzy"


def test_care_of_string_is_not_a_person():
    from watchline_or.records.fingerprint import _looks_like_person
    assert not _looks_like_person("C/O GOLDMONT")
    assert not _looks_like_person("C/O THE COMPANY")
    assert _looks_like_person("SERACH NEUSTADT")


def test_officer_and_shareholder_are_principals():
    # P0168 shape: a person who is HeadOfficer on one side and OFFICER on the other is a shared
    # principal (address-confirmed at a private office). Also covers Shareholder (P0503/P0390).
    a = fingerprint(_entity("A", ["a1"],
                            hpd={"a1": [_person("MARINOS", "PAPADOPOULOS", "76", "SYCAMORE AVE",
                                                "HeadOfficer")]}))
    b = fingerprint(_entity("B", ["b1"],
                            hpd={"b1": [_person("MARY", "PAPADOPOULOS", "76", "SYCAMORE AVE", "HeadOfficer"),
                                        _person("MARINOS", "PAPADOPOULOS", "76", "SYCAMORE AVE", "Officer")]}))
    s = {x["name"]: x for x in overlap(a, b)["shared_names"]}
    assert "MARINOS PAPADOPOULOS" in s
    assert s["MARINOS PAPADOPOULOS"]["b_roles"] == ["officer"]
    assert s["MARINOS PAPADOPOULOS"]["address_match"] is True     # both 76 Sycamore Ave
    assert "MARY PAPADOPOULOS" not in s                            # only on B -> not shared


def test_queens_hyphenated_house_number_normalization():
    from watchline_or.records.fingerprint import _norm_addr, _canon_addr
    # "25-50" / "25 50" / "2550" all fold to the same normalized address.
    assert _norm_addr("25-50 CRESCENT ST") == _norm_addr("2550 CRESCENT ST") == "2550 CRESCENT ST"
    assert _canon_addr("25-50 CRESCENT STREET") == _canon_addr("2550 CRESCENT STREET")
    assert address_match(["2550 CRESCENT STREET"], ["25-50 CRESCENT STREET"]) is True
    # genuinely different Queens house numbers stay distinct (no over-merge)
    assert address_match(["25-50 CRESCENT STREET"], ["25-52 CRESCENT STREET"]) is False


def test_own_building_flag_with_queens_hyphenation():
    # Owner-occupant on both sides, but the two sources spell the house number differently
    # ("2550" HPD vs "25-50" PLUTO). The Queens normalization makes own_building fire.
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"address": "25-50 CRESCENT STREET"}},
                            hpd={"a1": [_person("MARY", "PAPPAS", "2550", "CRESCENT STREET",
                                                "IndividualOwner")]}))
    b = fingerprint(_entity("B", ["b1"], buildings={"b1": {"address": "140-06 ROCKAWAY BLVD"}},
                            hpd={"b1": [_person("MARY", "PAPPAS", "14006", "ROCKAWAY BLVD",
                                                "IndividualOwner")]}))
    s = {x["name"]: x for x in overlap(a, b)["shared_names"]}["MARY PAPPAS"]
    assert s["a_addr_own_building"] is True and s["b_addr_own_building"] is True
    assert s["own_building_addresses"] is True


def test_own_building_address_flag():
    # P0449 shape: a distinctive individual owner registered at EACH building's own address (owner-
    # occupant). Addresses differ (two buildings) but that's expected — own_building_addresses True.
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"address": "683 ST JOHNS PLACE"}},
                            hpd={"a1": [_person("ALEXANDRINA", "JOSEY", "683", "SAINT JOHNS PLACE",
                                                "IndividualOwner")]}))
    b = fingerprint(_entity("B", ["b1"], buildings={"b1": {"address": "17 HUBBARD PLACE"}},
                            hpd={"b1": [_person("ALEXANDRINA", "JOSEY", "17", "HUBBARD PLACE",
                                                "IndividualOwner")]}))
    s = {x["name"]: x for x in overlap(a, b)["shared_names"]}["ALEXANDRINA JOSEY"]
    assert s["address_match"] is False          # SAINT JOHNS PLACE vs HUBBARD PLACE
    assert s["own_building_addresses"] is True   # …but each is just its own building (Saint/St folded)


def test_own_building_flag_false_for_separate_office():
    # A shared principal at a separate office (not the building) is NOT owner-occupant.
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"address": "683 ST JOHNS PLACE"}},
                            hpd={"a1": [_person("JANE", "DOE", "5", "OFFICE PARK", "HeadOfficer")]}))
    b = fingerprint(_entity("B", ["b1"], buildings={"b1": {"address": "17 HUBBARD PLACE"}},
                            hpd={"b1": [_person("JANE", "DOE", "5", "OFFICE PARK", "HeadOfficer")]}))
    s = {x["name"]: x for x in overlap(a, b)["shared_names"]}["JANE DOE"]
    assert s["own_building_addresses"] is False and s["address_match"] is True


def test_dos_principal_folds_into_shared_names():
    # A's LLC lists a person as its DOS process agent who is B's owner -> exact match via DOS principal.
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"ownername": "XD YANG & DAUGHTER LLC"}},
                            dos={"XD YANG & DAUGHTER LLC": [
                                {"dosprocessname": "DA DIAN YANG", "dosprocessaddress1": "772 44TH ST"}]}))
    b = fingerprint(_entity("B", ["b1"],
                            hpd={"b1": [_person("DA DIAN", "YANG", "772", "44TH ST")]}))
    s = {x["name"]: x for x in overlap(a, b)["shared_names"]}
    assert "DA DIAN YANG" in s
    assert "DOS principal" in s["DA DIAN YANG"]["a_roles"]


def test_institutional_classifier_precise_and_ordered():
    assert institutional("BROOKLYN NEIGHBORHOOD HOUSING DEV FUND CORPORATION") == "HDFC (nonprofit form)"
    assert institutional("SOME HDFC") == "HDFC (nonprofit form)"
    assert institutional("NYC HOUSING DEVELOPMENT CORP") == "HDC (city finance agency)"
    # HPD (the city in-rem custodian) — both spellings; must NOT be confused with HDC/HDFC.
    assert institutional("NYC HOUSING PRESERVATION AND DEVELOPMENT") == "HPD (city agency)"
    assert institutional("NYC HOUSING PRESERVATION & DEVELOPMENT") == "HPD (city agency)"
    assert institutional("NEW YORK CITY") == "city"
    assert institutional("COMMISSIONER OF FINANCE") == "city (in rem / tax)"
    assert institutional("WMW REALTY MANAGEMENT LLC") is None      # private operator, not flagged
    assert institutional(None) is None


def test_joint_owner_is_a_recognized_owner_principal():
    # P0439 shape: a person is a JointOwner of one building and IndividualOwner of another. JointOwner
    # must be captured as an owner principal (it was previously dropped, hiding the co-owner link).
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [
        {"type": "JointOwner", "firstname": "WILSON", "lastname": "JARA",
         "businesshousenumber": "244", "businessstreetname": "NICHOLAS AVENUE"},
        {"type": "JointOwner", "firstname": "JOSE", "lastname": "JARA",
         "businesshousenumber": "202", "businessstreetname": "DONGAN STREET"}]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [
        {"type": "IndividualOwner", "firstname": "WILSON", "lastname": "JARA",
         "businesshousenumber": "178-35", "businessstreetname": "107TH AVENUE"}]}))
    # JointOwner surfaces as an owner-role principal on side A
    assert "joint owner" in a["roles_by_norm"].get(norm_name("WILSON JARA"), [])
    ov = overlap(a, b)
    row = next(s for s in ov["shared_names"] if s["name"] == "WILSON JARA")
    assert "joint owner" in row["a_roles"] and "individual owner" in row["b_roles"]
    assert row in ov["substantive_names"]                 # the co-owner link is now visible
    assert row["coop_condo_officer"] is False             # a real owner, not a co-op officer artifact


def test_hpd_pluto_owner_excluded_from_substantive_names():
    # The P0272 shape: two City/HPD in-rem buildings share 'NYC HOUSING PRESERVATION AND DEVELOPMENT'
    # as PLUTO owner. HPD is the city custodian (financier category), so it is co-occurrence noise and
    # must NOT appear as a substantive shared owner.
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"ownername": "NYC HOUSING PRESERVATION AND DEVELOPMENT"}}))
    b = fingerprint(_entity("B", ["b1"], buildings={"b1": {"ownername": "NYC HOUSING PRESERVATION AND DEVELOPMENT"}}))
    ov = overlap(a, b)
    hpd = next(s for s in ov["shared_names"] if s["name"] == "NYC HOUSING PRESERVATION AND DEVELOPMENT")
    assert hpd["institutional"] == "HPD (city agency)" and hpd["financier"] is True
    assert ov["substantive_names"] == []                           # HPD is a financier category -> excluded


def _entity(ref, bbls, *, deeds=None, buildings=None, hpd=None, dos=None):
    return {"ref": ref, "bbls": bbls, "deeds": deeds or {}, "buildings": buildings or {},
            "hpd": hpd or {}, "dos": dos or {}}


def test_fingerprint_rolls_up_and_counts_latest_owner():
    e = _entity("A", ["b1", "b2"],
                deeds={"b1": [{"grantees": ["ACME LLC"], "date": "2020"},   # newest first -> latest owner
                              {"grantees": ["OLD OWNER"], "date": "1990"}],
                       "b2": [{"grantees": ["ACME LLC"]}]},
                buildings={"b1": {"ownername": "ACME LLC"}, "b2": {"ownername": "NYC HOUSING DEVELOPMENT CORP"}},
                hpd={"b1": [{"type": "HeadOfficer", "firstname": "JANE", "lastname": "DOE",
                            "businesshousenumber": "5", "businessstreetname": "MAIN ST"}]})
    fp = fingerprint(e)
    assert fp["n_buildings"] == 2
    owners = {o["name"]: o["n"] for o in fp["owners_of_record"]}
    assert owners == {"ACME LLC": 2}                       # latest only; OLD OWNER not counted
    pl = {p["name"]: p["institutional"] for p in fp["pluto_owners"]}
    assert pl["NYC HOUSING DEVELOPMENT CORP"] == "HDC (city finance agency)" and pl["ACME LLC"] is None
    assert fp["hpd_principals"][0]["name"] == "JANE DOE" and fp["hpd_principals"][0]["addrs"] == ["5 MAIN ST"]


def test_overlap_substantive_vs_institutional_only():
    # A and B share a real private owner (SAME evidence) AND an institutional one (noise).
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"ownername": "SHARED OWNER LLC"}},
                            hpd={"a1": [{"type": "CorporateOwner", "corporationname": "NYC HOUSING DEVELOPMENT CORP",
                                        "businesshousenumber": "2", "businessstreetname": "KINGSLAND AVE"}]}))
    b = fingerprint(_entity("B", ["b1"], buildings={"b1": {"ownername": "SHARED OWNER LLC"}},
                            hpd={"b1": [{"type": "CorporateOwner", "corporationname": "NYC HOUSING DEVELOPMENT CORP",
                                        "businesshousenumber": "2", "businessstreetname": "KINGSLAND AVE"}]}))
    ov = overlap(a, b)
    names = {s["name"]: s["institutional"] for s in ov["shared_names"]}
    assert names["SHARED OWNER LLC"] is None
    assert names["NYC HOUSING DEVELOPMENT CORP"] == "HDC (city finance agency)"
    assert [s["name"] for s in ov["substantive_names"]] == ["SHARED OWNER LLC"]   # institutional excluded
    assert ov["shared_addresses"] == [{"addr": "2 KINGSLAND AVE"}]


def test_overlap_institutional_only_has_no_substantive():
    # The CUT-0003 shape: only a shared institutional financier ties them -> no substantive overlap.
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"ownername": "NYC HOUSING DEVELOPMENT CORP"}},
                            hpd={"a1": [{"type": "HeadOfficer", "lastname": "LANG", "firstname": "FRANK",
                                        "businesshousenumber": "2", "businessstreetname": "KINGSLAND AVE"}]}))
    b = fingerprint(_entity("B", ["b1"], buildings={"b1": {"ownername": "NYC HOUSING DEVELOPMENT CORP"}},
                            hpd={"b1": [{"type": "HeadOfficer", "lastname": "WEBLER", "firstname": "RYAN",
                                        "businesshousenumber": "3092", "businessstreetname": "HULL AVE"}]}))
    ov = overlap(a, b)
    assert ov["substantive_names"] == []                  # only NYC HDC shared -> institutional
    assert ov["shared_addresses"] == []                   # different offices
    assert len(ov["shared_names"]) == 1 and ov["shared_names"][0]["institutional"]


def test_shared_name_carries_roles():
    # A shared name tagged with the role(s) it plays (owner of record / head officer), for direction-at-a-glance.
    a = fingerprint(_entity("A", ["a1"], deeds={"a1": [{"documentid": "D", "grantees": ["VALIOTIS LLC"]}]},
                            hpd={"a1": [{"type": "HeadOfficer", "corporationname": "VALIOTIS LLC"}]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [{"documentid": "E", "grantees": ["VALIOTIS LLC"]}]},
                            hpd={"b1": [{"type": "HeadOfficer", "corporationname": "VALIOTIS LLC"}]}))
    s = overlap(a, b)["shared_names"][0]
    assert set(s["roles"]) == {"owner of record", "head officer"}


def _officer(first, last, house, street):
    return {"type": "HeadOfficer", "firstname": first, "lastname": last,
            "businesshousenumber": house, "businessstreetname": street}


def test_address_match_helper_true_false_null():
    # Pure helper: exact match after normalization -> True; disjoint -> False; a missing side -> None.
    assert address_match(["5 MAIN ST"], ["5 main st."]) is True     # case/punctuation folded
    assert address_match(["219-16 LINDEN BOULEVARD"], ["228-18 EDGEWOOD AVENUE"]) is False
    assert address_match(["5 MAIN ST"], []) is None                 # one side has no address
    assert address_match([], []) is None


def test_shared_officer_address_mismatch_is_false():
    # The P0147 shape: the same head-officer NAME on both sides, but at DIFFERENT business addresses
    # (side A 219-16 Linden Blvd, side B 228-18 Edgewood Ave) -> address_match False, a same-name-collision
    # risk. This is the pre-computed fact that keeps the model from asserting an address match that isn't
    # in the record; the shared officer name alone does NOT earn T3 here.
    a = fingerprint(_entity("A", ["a1"],
                            hpd={"a1": [_officer("ANTHONY", "GOSCOTT", "219-16", "LINDEN BOULEVARD")]}))
    b = fingerprint(_entity("B", ["b1"],
                            hpd={"b1": [_officer("ANTHONY", "GOSCOTT", "228-18", "EDGEWOOD AVENUE")]}))
    s = overlap(a, b)["shared_names"][0]
    assert s["name"] == "ANTHONY GOSCOTT"
    assert s["a_addrs"] == ["219-16 LINDEN BOULEVARD"] and s["b_addrs"] == ["228-18 EDGEWOOD AVENUE"]
    assert s["address_match"] is False


def test_shared_officer_address_match_is_true_when_addresses_coincide():
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [_officer("JANE", "DOE", "5", "MAIN ST")]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [_officer("JANE", "DOE", "5", "MAIN ST")]}))
    s = overlap(a, b)["shared_names"][0]
    assert s["address_match"] is True                    # same person, address-confirmed -> T3-eligible


def test_shared_officer_address_match_null_when_a_side_lacks_address():
    # One side's officer carries no business address -> cannot judge (None), a cue to escalate.
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [_officer("JANE", "DOE", "5", "MAIN ST")]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [{"type": "HeadOfficer",
                                                      "firstname": "JANE", "lastname": "DOE"}]}))
    s = overlap(a, b)["shared_names"][0]
    assert s["a_addrs"] == ["5 MAIN ST"] and s["b_addrs"] == []
    assert s["address_match"] is None


def test_shared_owner_of_record_carries_currency():
    # The deed that makes a shared name the CURRENT owner of record is surfaced per side (date + amount),
    # so a reviewer can confirm currency inline instead of re-reading the chain (CUT-0028).
    a = fingerprint(_entity("A", ["a1"], deeds={"a1": [
        {"documentid": "D2", "grantees": ["HTHI INC"], "date": "2013-07-01", "docamount": 10},
        {"documentid": "D1", "grantees": ["OLD HDFC"], "date": "1992-04-10", "docamount": 0}]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [
        {"documentid": "E2", "grantees": ["HTHI INC"], "date": "2013-07-01", "docamount": 10}]}))
    s = overlap(a, b)["shared_names"][0]
    assert "owner of record" in s["a_roles"] and "owner of record" in s["b_roles"]
    assert s["a_owner_deed"] == {"date": "2013-07-01", "docamount": 10}   # the latest deed, not the 1992 one
    assert s["a_pluto_only"] is False and s["b_pluto_only"] is False


def test_pluto_only_shared_owner_flagged_when_deed_disagrees():
    # A name that is PLUTO owner on a building but NOT its current deed grantee (the deed has since sold on)
    # is flagged PLUTO-only on that side — recorded-owner vs deed disagreement, surfaced not silently trusted.
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"ownername": "STALE OWNER LLC"}},
                            deeds={"a1": [{"documentid": "D", "grantees": ["NEW BUYER LLC"],
                                           "date": "2022-01-01", "docamount": 500000}]}))
    b = fingerprint(_entity("B", ["b1"], buildings={"b1": {"ownername": "STALE OWNER LLC"}}))
    s = overlap(a, b)["shared_names"][0]
    assert s["name"] == "STALE OWNER LLC"
    assert s["a_pluto_only"] is True and s["b_pluto_only"] is True   # PLUTO owner, never a deed grantee
    assert s["a_owner_deed"] is None                                 # no owner-of-record deed backs it


def test_shared_managing_agent_is_its_own_line():
    # Agent role is NOT in the owner/principal overlap; a shared agent appears only in shared_agents.
    hpd = [{"type": "Agent", "corporationname": "US REALTY CORP"},
           {"type": "HeadOfficer", "firstname": "JONATHAN", "lastname": "SAMET"}]
    a = fingerprint(_entity("A", ["a1", "a2"], hpd={"a1": hpd, "a2": hpd}))
    hpd_b = [{"type": "Agent", "corporationname": "US REALTY CORP"},
             {"type": "HeadOfficer", "firstname": "MARVIN", "lastname": "BASCH"}]
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": hpd_b}))
    ov = overlap(a, b)
    assert ov["shared_names"] == []                           # different head officers -> no owner overlap
    ag = ov["shared_agents"]
    assert len(ag) == 1 and ag[0]["name"] == "US REALTY CORP"
    assert (ag[0]["a_share"], ag[0]["b_share"]) == (2, 1)     # per-side shares carried


def test_shared_hdfc_name_is_substantive_but_financier_name_is_not():
    # F5 nuance: a shared HDFC OWNER name is real same-owner evidence; a shared financier (HDC) is noise.
    def side(ref, bbl, owner):
        return fingerprint(_entity(ref, [bbl], buildings={bbl: {"ownername": owner}}))
    hd = overlap(side("A", "a1", "BROOKLYN NEIGHBORHOOD HDFC"), side("B", "b1", "BROOKLYN NEIGHBORHOOD HDFC"))
    assert [s["name"] for s in hd["substantive_names"]] == ["BROOKLYN NEIGHBORHOOD HDFC"]   # owner, kept
    assert hd["shared_names"][0]["institutional"] and hd["shared_names"][0]["financier"] is False
    fin = overlap(side("A", "a1", "NYC HOUSING DEVELOPMENT CORP"), side("B", "b1", "NYC HOUSING DEVELOPMENT CORP"))
    assert fin["substantive_names"] == [] and fin["shared_names"][0]["financier"] is True   # financier, noise


def test_shared_name_carries_per_side_building_share():
    # CUT-0005 shape: the shared HDFC is a MINORITY owner on a big side (2/3) vs small side (1/1) —
    # the share distinguishes "an owner" (incidental) from "the owner" (dominant).
    a = fingerprint(_entity("A", ["a1", "a2", "a3"], buildings={
        "a1": {"ownername": "SHARED HDFC"}, "a2": {"ownername": "SHARED HDFC"},
        "a3": {"ownername": "OTHER OWNER LLC"}}))
    b = fingerprint(_entity("B", ["b1"], buildings={"b1": {"ownername": "SHARED HDFC"}}))
    s = {x["name"]: x for x in overlap(a, b)["shared_names"]}["SHARED HDFC"]
    assert (s["a_share"], s["a_total"]) == (2, 3)          # minority of A
    assert (s["b_share"], s["b_total"]) == (1, 1)          # all of B


def test_shared_deed_veil_pierce_is_substantive():
    # One private deed conveys an A building and a B building -> the veil-pierce (SAME) evidence.
    deed = {"documentid": "D1", "date": "2013", "doctype": "DEED", "docamount": 2430591,
            "grantees": ["BROOKLYN NEIGHBORHOOD HOUSING DEV FUND CORPORATION"], "source_url": "http://x"}
    a = fingerprint(_entity("A", ["a1"], deeds={"a1": [dict(deed)]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [dict(deed)]}))
    ov = overlap(a, b)
    assert [d["documentid"] for d in ov["shared_deeds"]] == ["D1"]
    assert ov["shared_deeds"][0]["a_bbls"] == ["a1"] and ov["shared_deeds"][0]["b_bbls"] == ["b1"]
    assert len(ov["substantive_deeds"]) == 1               # private, non-nominal -> a real bridge


def test_shared_mega_deed_is_discounted_not_substantive():
    # CUT-0013 shape: the only shared deed is a historical bulk assemblage (2437 parcels) to a private
    # corp — not a financier, but a mega/bulk instrument that proves nothing about two specific buildings.
    deed = {"documentid": "FT_1", "date": "1917", "doctype": "DEED", "docamount": 0, "n_parcels": 2437,
            "grantees": ["GREAT EASTERN WATERFRONT CORPORATION"], "source_url": "http://x"}
    a = fingerprint(_entity("A", ["a1"], deeds={"a1": [dict(deed)]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [dict(deed)]}))
    ov = overlap(a, b)
    assert len(ov["shared_deeds"]) == 1
    assert ov["shared_deeds"][0]["mega"] is True and ov["shared_deeds"][0]["financier"] is False
    assert ov["substantive_deeds"] == []                   # mega -> discounted despite non-financier grantee


def test_small_private_deed_stays_substantive_despite_zero_dollar():
    # A 2-parcel private co-conveyance is NOT mega and NOT financier -> substantive (guards over-discounting).
    deed = {"documentid": "D2", "date": "2016", "doctype": "DEED", "docamount": 1000000, "n_parcels": 2,
            "grantees": ["SMITH FAMILY LLC"], "source_url": "http://x"}
    a = fingerprint(_entity("A", ["a1"], deeds={"a1": [dict(deed)]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [dict(deed)]}))
    assert len(overlap(a, b)["substantive_deeds"]) == 1


def test_bank_classifier_tokenized():
    assert bank("NEW YORK COMMUNITY BANK") and bank("DIME COMMUNITY BANK") and bank("BNB BANK")
    assert bank("US BANK NATIONAL ASSOCIATION") and bank("AMALGAMATED BANK")
    assert bank("EMIGRANT MORTGAGE COMPANY") and bank("DOLLAR SAVINGS")
    assert not bank("BANKS-LOTT, FLORENCE")                  # surname token BANKS, not BANK
    assert not bank("GREENE METRO LLC") and not bank("SMITH FAMILY TRUST")   # family trust != bank


def test_current_private_owner_skips_foreclosure_bank_deed():
    # Latest deed is a foreclosure to a bank; owner-of-record should skip it to the prior private owner.
    e = _entity("A", ["a1"], deeds={"a1": [
        {"documentid": "D2", "grantees": ["U.S. BANK NATIONAL ASSOCIATION"], "date": "2025"},
        {"documentid": "D1", "grantees": ["HAYES-COTTOY, PAULA R"], "date": "2005"}]})
    owners = {o["name"] for o in fingerprint(e)["owners_of_record"]}
    assert owners == {"HAYES-COTTOY, PAULA R"}               # bank foreclosure skipped


def test_shared_bank_deed_is_discounted_and_not_substantive():
    deed = {"documentid": "M1", "date": "2014", "doctype": "DEED", "docamount": 2145000, "n_parcels": 2,
            "grantees": ["NEW YORK COMMUNITY BANK"], "source_url": "http://x"}
    a = fingerprint(_entity("A", ["a1"], deeds={"a1": [dict(deed)]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [dict(deed)]}))
    ov = overlap(a, b)
    assert ov["shared_deeds"][0]["bank"] is True
    assert ov["substantive_deeds"] == []                      # bank grantee -> not a real ownership bridge


def test_stale_shared_deed_discounted_current_one_substantive():
    # CUT-0020 shape: an old co-conveyance (D_OLD) is superseded on both sides by later per-side deeds, so
    # it's stale; a co-conveyance that IS the latest on both sides is current/substantive.
    old = {"documentid": "D_OLD", "date": "2006", "doctype": "DEED", "docamount": 1000000, "n_parcels": 2,
           "grantees": ["OLD SHARED LLC"], "source_url": "u"}
    a = fingerprint(_entity("A", ["a1"], deeds={"a1": [
        {"documentid": "A_NEW", "date": "2020", "grantees": ["ASHLEY ESTATES LLC"], "n_parcels": 1}, old]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [
        {"documentid": "B_NEW", "date": "2011", "grantees": ["PASKAL I LLC"], "n_parcels": 1}, old]}))
    ov = overlap(a, b)
    d = {x["documentid"]: x for x in ov["shared_deeds"]}["D_OLD"]
    assert d["stale"] is True                                  # superseded on both sides
    assert ov["substantive_deeds"] == [] and ov["substantive_deed_pairs"] == []

    # Same deed, but now it IS the latest on both -> current, substantive.
    a2 = fingerprint(_entity("A", ["a1"], deeds={"a1": [dict(old)]}))
    b2 = fingerprint(_entity("B", ["b1"], deeds={"b1": [dict(old)]}))
    ov2 = overlap(a2, b2)
    assert ov2["shared_deeds"][0]["stale"] is False and len(ov2["substantive_deeds"]) == 1


def test_shared_deeds_collapse_to_building_pairs():
    # Four deeds all re-conveying ONE a/b building-pair -> one pair, conveyed 4x (the CUT-0018 shape).
    def d(did, grantee, amt):
        return {"documentid": did, "date": "x", "doctype": "DEED", "docamount": amt, "n_parcels": 2,
                "grantees": [grantee], "source_url": "u"}
    a = fingerprint(_entity("A", ["a1"], deeds={"a1": [d("D1", "Q&H LLC", 1700000), d("D2", "FCCF LLC", 0),
                                                       d("D3", "AFFORDABLE FLATBUSH ASSOC", 0),
                                                       d("D4", "NEW YORK CITY", 0)]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [d("D1", "Q&H LLC", 1700000), d("D2", "FCCF LLC", 0),
                                                       d("D3", "AFFORDABLE FLATBUSH ASSOC", 0),
                                                       d("D4", "NEW YORK CITY", 0)]}))
    ov = overlap(a, b)
    assert len(ov["shared_deed_pairs"]) == 1                  # 4 deeds -> 1 distinct building-pair
    p = ov["shared_deed_pairs"][0]
    assert (p["a_bbl"], p["b_bbl"]) == ("a1", "b1") and p["deeds"] == 4 and p["substantive"] is True


def test_shared_in_rem_deed_is_flagged_not_substantive():
    # The CUT-0002 shape: a $0 City in rem deed touches both sides -> shared but discounted (not a bridge).
    deed = {"documentid": "FT_1", "date": "1983", "doctype": "DEED", "docamount": 0,
            "grantees": ["NEW YORK CITY"], "source_url": "http://x"}
    a = fingerprint(_entity("A", ["a1"], deeds={"a1": [dict(deed)]}))
    b = fingerprint(_entity("B", ["b1"], deeds={"b1": [dict(deed)]}))
    ov = overlap(a, b)
    assert len(ov["shared_deeds"]) == 1
    assert ov["shared_deeds"][0]["institutional"] == "city" and ov["shared_deeds"][0]["nominal"] is True
    assert ov["substantive_deeds"] == []                   # institutional + nominal -> discounted


def test_coop_condo_flag_from_contactdescription():
    # HPD's authoritative CO-OP contactdescription marks the side as a resident co-op/condo portfolio.
    e = _entity("A", ["a1"], hpd={"a1": [
        {"type": "HeadOfficer", "firstname": "ASHLEY", "lastname": "BLILIUOS", "contactdescription": "CO-OP",
         "businesshousenumber": "231", "businessstreetname": "WEST 29TH STREET"},
        {"type": "CorporateOwner", "corporationname": "520 APARTMENT CORP.", "contactdescription": "CO-OP"}]})
    fp = fingerprint(e)
    assert fp["coop_condo"] is True and fp["coop_condo_frac"] == 1.0


def test_coop_condo_flag_from_owner_name_fallback():
    # No contactdescription, but the CorporateOwner name reads as a co-op/condo entity.
    e = _entity("A", ["a1"], hpd={"a1": [
        {"type": "CorporateOwner", "corporationname": "126 WEST 73RD OWNERS CORP"}]})
    assert fingerprint(e)["coop_condo"] is True


def test_shared_coop_officer_is_management_not_ownership():
    # P0218 shape: same HeadOfficer across two DIFFERENT co-op buildings, at different addresses, with no
    # shared owning entity and no shared deed -> a managing-agent artifact, not common ownership.
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [
        {"type": "HeadOfficer", "firstname": "ASHLEY", "lastname": "BLILIUOS", "contactdescription": "CO-OP",
         "businesshousenumber": "231", "businessstreetname": "WEST 29TH STREET"}]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [
        {"type": "HeadOfficer", "firstname": "ASHLEY", "lastname": "BLILIUOS", "contactdescription": "CO-OP",
         "businesshousenumber": "226", "businessstreetname": "15TH STREET"}]}))
    ov = overlap(a, b)
    assert ov["a_coop_condo"] and ov["b_coop_condo"]
    row = next(s for s in ov["shared_names"] if s["name"] == "ASHLEY BLILIUOS")
    assert row["coop_condo_officer"] is True                # officer-only role in a co-op context
    assert ov["substantive_deeds"] == []


def test_shared_coop_corp_owner_keeps_ownership_role():
    # The guardrail: the SAME co-op corp appearing as owner on both sides is a genuine entity match and
    # must NOT be discounted as a management artifact.
    a = fingerprint(_entity("A", ["a1"], buildings={"a1": {"ownername": "126 WEST 73RD OWNERS CORP"}},
                            hpd={"a1": [{"type": "CorporateOwner", "corporationname": "126 WEST 73RD OWNERS CORP",
                                         "contactdescription": "CO-OP"}]}))
    b = fingerprint(_entity("B", ["b1"], buildings={"b1": {"ownername": "126 WEST 73RD OWNERS CORP"}},
                            hpd={"b1": [{"type": "CorporateOwner", "corporationname": "126 WEST 73RD OWNERS CORP",
                                         "contactdescription": "CO-OP"}]}))
    ov = overlap(a, b)
    row = next(s for s in ov["shared_names"] if s["name"] == "126 WEST 73RD OWNERS CORP")
    assert row["coop_condo_officer"] is False              # carries corp-owner/PLUTO-owner (ownership) role


def test_role_structure_shared_head_officer_is_owner_operator():
    # Owner-operator: the same person is HEAD OFFICER on both sides (genuine shared owner).
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [
        {"type": "HeadOfficer", "firstname": "SIMEON", "lastname": "FARBER"}]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [
        {"type": "HeadOfficer", "firstname": "SIMEON", "lastname": "FARBER"}]}))
    rs = overlap(a, b)["role_structure"]
    assert rs["shared_head_officer"] == ["SIMEON FARBER"]
    assert rs["head_officers_disjoint"] is False


def test_role_structure_disjoint_head_officers_is_management():
    # Management: head officers DIFFER across sides; a shared OFFICER ties them (the manager's staff).
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [
        {"type": "HeadOfficer", "firstname": "LORA", "lastname": "PAPETSAS"},
        {"type": "Officer", "firstname": "PERRY", "lastname": "LEVITT"}]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [
        {"type": "HeadOfficer", "firstname": "JEREMY", "lastname": "SHEFF"},
        {"type": "Officer", "firstname": "PERRY", "lastname": "LEVITT"}]}))
    rs = overlap(a, b)["role_structure"]
    assert rs["shared_head_officer"] == []
    assert rs["head_officers_disjoint"] is True


def test_role_structure_shared_shareholder_is_equity_owner():
    # Shared SHAREHOLDER (equity owner) even when head officers differ — the P0390 signal.
    a = fingerprint(_entity("A", ["a1"], hpd={"a1": [
        {"type": "HeadOfficer", "firstname": "HENRY", "lastname": "YOUNG"},
        {"type": "Shareholder", "firstname": "JOSEPH", "lastname": "LEVIN"}]}))
    b = fingerprint(_entity("B", ["b1"], hpd={"b1": [
        {"type": "HeadOfficer", "firstname": "ALEN", "lastname": "GOLDMAN"},
        {"type": "Shareholder", "firstname": "JOSEPH", "lastname": "LEVIN"}]}))
    rs = overlap(a, b)["role_structure"]
    assert rs["shared_shareholder"] == ["JOSEPH LEVIN"]
    assert rs["head_officers_disjoint"] is True
    assert rs["shared_head_officer"] == []
