"""Busy-office coverage enrichment (Phase: P0390). The DB counts are faked; what's tested is the
enrichment logic — the busy flag on shared addresses, agent building counts, and the guard that marks
an address_match confirmed only at a busy office (so a management hub isn't read as a shared owner)."""
from watchline_or.records import coverage as COV


class _Cur:
    def __init__(self, row): self._row = row
    def fetchone(self): return self._row


class _Conn:
    """Returns canned counts keyed by the business address / agent name in the params."""
    def __init__(self, addr_counts, agent_counts):
        self.addr, self.agent = addr_counts, agent_counts

    def execute(self, sql, params):
        val = params[0]
        if "agent_footprint" in sql:
            return _Cur({"n_buildings": self.agent.get(val.upper(), 0)})
        nb, nh = self.addr.get(val.upper(), (0, 0))
        return _Cur({"n_buildings": nb, "n_head_officers": nh})


def test_busy_office_flag_on_shared_address_and_agent():
    conn = _Conn(addr_counts={"1330 EASTERN PARKWAY": (84, 29)}, agent_counts={"OWEN DIAZ": 16})
    ov = {"shared_addresses": [{"addr": "1330 EASTERN PARKWAY"}],
          "shared_agents": [{"name": "OWEN DIAZ"}], "shared_names": []}
    COV.enrich_overlap(conn, ov)
    a = ov["shared_addresses"][0]
    assert (a["n_buildings"], a["n_head_officers"], a["busy"]) == (84, 29, True)
    assert ov["shared_agents"][0]["n_buildings"] == 16


def test_small_office_is_not_busy():
    conn = _Conn(addr_counts={"5 MAIN ST": (3, 1)}, agent_counts={})
    ov = {"shared_addresses": [{"addr": "5 MAIN ST"}], "shared_agents": [], "shared_names": []}
    COV.enrich_overlap(conn, ov)
    assert ov["shared_addresses"][0]["busy"] is False


def test_address_match_at_busy_office_is_flagged():
    # A shared principal address-confirmed only at a busy hub -> address_match_office_busy True.
    conn = _Conn(addr_counts={"1330 EASTERN PARKWAY": (84, 29)}, agent_counts={})
    ov = {"shared_addresses": [], "shared_agents": [],
          "shared_names": [{"name": "JOSEPH LEVIN", "address_match": True,
                            "a_addrs": ["1330 EASTERN PARKWAY"], "b_addrs": ["1330 EASTERN PARKWAY"]}]}
    COV.enrich_overlap(conn, ov)
    assert ov["shared_names"][0]["address_match_office_busy"] is True


def test_address_match_at_quiet_office_not_flagged():
    conn = _Conn(addr_counts={"5 MAIN ST": (2, 1)}, agent_counts={})
    ov = {"shared_addresses": [], "shared_agents": [],
          "shared_names": [{"name": "JANE DOE", "address_match": True,
                            "a_addrs": ["5 MAIN ST"], "b_addrs": ["5 MAIN ST"]}]}
    COV.enrich_overlap(conn, ov)
    assert ov["shared_names"][0]["address_match_office_busy"] is False
