from .hotkeys import display

OK, WARN, ERR, INFO = "ok", "warn", "err", "info"


def readiness(p):
    items = []
    names = p.class_names()
    if not names:
        items.append((ERR, "no classes: add what you want to detect", "profile"))
    else:
        shown = ", ".join(n.lower() for n in names)
        items.append((OK, f"classes: {shown}", None))
        if p.target_info()[0] is None:
            items.append((ERR, "no target class selected", "profile"))
        else:
            items.append((OK, f"target: {p.data['target'].lower()}", None))

    c = p.counts()
    boxes = sum(c["per_class"])
    if c["done"] == 0:
        items.append((ERR, "no annotated images", "annotation"))
    elif names:
        weakest = min(zip(c["per_class"], names), default=(0, ""))
        if c["done"] < 20 or weakest[0] < 40:
            s_img = "s" if c["done"] > 1 else ""
            items.append((WARN, f"{c['done']} validated image{s_img}, {boxes} boxes (only {weakest[0]} for "
                                f"'{weakest[1].lower()}'): aim for 100+ boxes per class for a reliable model",
                          "annotation"))
        else:
            items.append((OK, f"{c['done']} validated images · {boxes} boxes", None))
    else:
        s_img = "s" if c["done"] > 1 else ""
        items.append((OK, f"{c['done']} validated image{s_img} · {boxes} boxes", None))

    m = p.active_model()
    if not m:
        items.append((ERR, "no trained model", "model"))
    else:
        meta = m["meta"]
        mname = m["name"].lower()
        ep, q = meta.get("epochs"), meta.get("map50")
        if meta.get("classes") and meta["classes"] != names:
            items.append((ERR, f"'{mname}' was trained with different classes: retrain", "model"))
        elif ep is not None and ep < 10:
            items.append((ERR, f"'{mname}': training stopped after {ep} epoch{'s' if ep > 1 else ''}, "
                               "model unusable: retrain to completion", "model"))
        elif q is not None and q < 0.4:
            items.append((WARN, f"'{mname}': low quality ({q:.0%}). add varied images or retrain", "model"))
        else:
            items.append((OK, f"model '{mname}'" + (f" · quality {q:.0%}" if q is not None else ""), None))

    t = p.data["trigger"]
    key = display(t["hotkey"])
    how_map = {
        "always": "continuous tracking: once started, aims at the center of the box nearest the crosshair",
        "hold": f"hold {key} to track the target",
        "toggle": f"press {key} to toggle tracking on or off",
        "once": f"press {key} to aim once",
    }
    items.append((INFO, how_map.get(t["mode"], how_map["always"]), None))
    zone = ("analyzing the full screen" if p.data["capture"].get("zone", "screen") == "screen"
            else f"analyzing a {p.fov()} px square around the crosshair")
    items.append((INFO, zone, None))
    return items


def blocking(items):
    return any(level == ERR for level, _, _ in items)
