from hashlib import sha256

from geoalchemy2.shape import from_shape

from .validation import Invalid, confidence, geometry, number, string, timestamp


def spatial(g):
    return from_shape(g, srid=4326, extended=True)


def location(row, lat="lat", lon="lon"):
    return spatial(geometry("Point", [row.get(lon), row.get(lat)]))


def detection(r, w):
    problems = []
    for key, bound in (("latitude", 90), ("longitude", 180)):
        try:
            number(r.get(key), key, -bound, bound)
        except Invalid as exc:
            problems.append(str(exc))
    try:
        acquired = timestamp(r.get("acq_time"))
    except Invalid as exc:
        problems.append(str(exc))
    if problems:
        raise Invalid(" / ".join(problems))
    result = dict(
        detection_id=string(r.get("detection_id"), "detection_id"),
        geom=location(r, "latitude", "longitude"),
        acq_time=acquired,
    )
    try:
        result["frp_mw"] = number(r.get("frp_mw"), "frp_mw", 0)
    except Invalid as e:
        w.append(str(e))
        result["frp_mw"] = None
    try:
        a, b = confidence(r.get("confidence"))
    except Invalid as e:
        w.append(str(e))
        a = b = None
    sat = r.get("satellite")
    if not isinstance(sat, str) or sat.strip().upper() in {"", "UNKNOWN"}:
        sat = None
        w.append("satellite: missing or unknown")
    day = str(r.get("daynight", "")).strip().upper()
    if day not in ("D", "N"):
        day = None
        w.append("daynight: missing or invalid")
    return dict(
        **result,
        confidence_numeric=a,
        confidence_label=b,
        satellite=sat.strip() if sat else None,
        daynight=day,
    )


def event(r, w):
    cats = r.get("categories")
    if not isinstance(cats, list) or not cats:
        raise Invalid("categories: expected nonempty list")
    categories = []
    for c in cats:
        if not isinstance(c, dict):
            raise Invalid("invalid category")
        categories.append(
            dict(
                c,
                id=string(c.get("id"), "category id"),
                title=string(c.get("title"), "category title"),
            )
        )
    obs = []
    if not isinstance(r.get("geometry"), list):
        raise Invalid("geometry: expected array")
    for i, item in enumerate(r["geometry"]):
        try:
            if not isinstance(item, dict):
                raise Invalid("expected object")
            t = timestamp(item.get("date"))
            g = geometry(item.get("type"), item.get("coordinates"))
            key = sha256(t.isoformat().encode() + g.normalize().wkb).hexdigest()
            obs.append(dict(observed_at=t, geom=spatial(g), fingerprint=key))
        except Invalid as e:
            w.append(f"geometry[{i}]: {e}")
    if not obs:
        raise Invalid("no valid dated observations")
    return dict(
        event_id=string(r.get("id"), "id"),
        title=string(r.get("title"), "title"),
        categories=categories,
        observations=obs,
    )


def environment(r, w):
    out = dict(
        grid_id=string(r.get("grid_id"), "grid_id"),
        geom=location(r),
        timestamp=timestamp(r.get("timestamp")),
    )
    for k, hi in [
        ("wind_speed_kmh", None),
        ("wind_bearing_deg", 360),
        ("terrain_slope_deg", 90),
        ("fuel_dryness_index", 1),
    ]:
        out[k] = number(r.get(k), k, 0, hi)
    out["wind_bearing_deg"] %= 360
    return out


def zone(r, w):
    return dict(
        **{k: string(r.get(k), k) for k in ("zone_id", "name", "category", "priority")},
        geom=spatial(geometry("Polygon", [r.get("polygon")], lat_first=True)),
    )


def depot(r, w):
    out = {k: string(r.get(k), k) for k in ("depot_id", "name", "uav_model")}
    out["geom"] = location(r)
    for k in (
        "max_battery_min",
        "cruise_airspeed_kmh",
        "sensor_swath_m",
        "max_safe_wind_kmh",
        "mandatory_rtb_reserve_pct",
    ):
        out[k] = number(r.get(k), k, 0, 100 if k.endswith("_pct") else None)
        if not out[k] and k in (
            "max_battery_min",
            "cruise_airspeed_kmh",
            "sensor_swath_m",
        ):
            raise Invalid(f"{k}: must be positive")
    return out


def industrial_heat_source(r, w):
    years = r.get("active_years")
    if not isinstance(years, list) or not years:
        raise Invalid("active_years: expected nonempty array")
    active_years = []
    for year in years:
        value = number(year, "active year", 1900, 2100)
        if value != int(value):
            raise Invalid("active year: expected integer year")
        active_years.append(int(value))
    active_years = sorted(set(active_years))
    annual = r.get("annual_data")
    if not isinstance(annual, dict):
        raise Invalid("annual_data: expected object")
    annual_data = {}
    for year, reports in annual.items():
        if not str(year).isdigit() or int(year) not in active_years:
            raise Invalid("annual_data: year absent from active_years")
        if not isinstance(reports, list) or not reports:
            raise Invalid("annual_data: expected nonempty yearly report array")
        annual_data[str(year)] = []
        for report in reports:
            if not isinstance(report, dict):
                raise Invalid("annual_data: expected report object")
            row = {}
            for key in (
                "bcm",
                "mmscfd",
                "flaring_volume_million_m3",
            ):
                value = report.get(key)
                row[key] = number(value, key, 0) if value is not None else None
            for key in ("field_type", "operator", "location", "flare_level"):
                value = report.get(key)
                row[key] = str(value) if value is not None else None
            annual_data[str(year)].append(row)
    missing_years = set(map(str, active_years)) - set(annual_data)
    if missing_years:
        raise Invalid("annual_data: missing active year reports")
    return dict(
        source_id=string(r.get("source_id"), "source_id"),
        name=string(r.get("name"), "name"),
        source_type=string(r.get("source_type"), "source_type"),
        country=string(r.get("country"), "country"),
        geom=location(r, "latitude", "longitude"),
        active_years=active_years,
        annual_data=annual_data,
        source_url=string(r.get("source_url"), "source_url"),
        release=string(r.get("release"), "release"),
        attribution=string(r.get("attribution"), "attribution"),
    )


NORMALIZERS = {
    "detection": detection,
    "event": event,
    "environment": environment,
    "zone": zone,
    "depot": depot,
    "industrial_heat_source": industrial_heat_source,
}
