import copy


def test_the_config_endpoint_tells_the_dashboard_about_the_dataset(monkeypatch):
    import api.main as m
    cfg = copy.deepcopy(m.CFG)
    cfg["bot"]["enabled"] = False
    cfg["data"]["label"] = "Real reviews"
    monkeypatch.setattr(m, "CFG", cfg)
    out = m.config()
    assert out["bot_filter_enabled"] is False and out["data_label"] == "Real reviews"
    cfg["bot"]["enabled"] = True
    cfg["data"].pop("label")
    out = m.config()
    assert out["bot_filter_enabled"] is True and out["data_label"] is None
